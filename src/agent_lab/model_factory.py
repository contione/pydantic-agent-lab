"""Day 2: Thin ModelFactory delegating built-ins to pydantic-ai's `infer_model()`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, SecretStr
from pydantic_ai.exceptions import UserError
from pydantic_ai.models import Model, infer_model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers import Provider, infer_provider_class
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

from agent_lab.config import AppConfig, ProviderOverride, resolve_secret


class ModelSpec(BaseModel):
    """Parsed canonical model specification (`provider:model_id`)."""

    provider: str
    model_id: str
    alias: str | None = None

    @property
    def canonical(self) -> str:
        """Return canonical `provider:model_id` string."""
        return f"{self.provider}:{self.model_id}"


@dataclass(frozen=True, slots=True)
class ResolvedModel:
    """Result of resolving a model spec into an executable pydantic-ai Model."""

    spec: ModelSpec
    model: Model


def is_builtin_provider(provider_name: str) -> bool:
    """Return True if `pydantic-ai` natively knows this provider name."""
    try:
        infer_provider_class(provider_name)
    except ValueError:
        return False
    return True


def parse_model_spec(raw: str, config: AppConfig) -> ModelSpec:
    """Parse a user model string (`provider:model_id` or configured alias)."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Model specification cannot be empty.")

    alias_used: str | None = None
    if cleaned in config.aliases:
        alias_used = cleaned
        cleaned = config.aliases[cleaned].strip()

    if ":" not in cleaned:
        hint = (
            f" or a known alias ({', '.join(sorted(config.aliases))})"
            if config.aliases
            else ""
        )
        raise ValueError(
            f"Invalid model specification '{raw}'. Expected '<provider>:<model_id>'{hint}."
        )

    provider_name, model_id = (part.strip() for part in cleaned.split(":", 1))
    if not provider_name or not model_id:
        raise ValueError(
            f"Invalid model specification '{raw}'. Expected format '<provider>:<model_id>'."
        )

    return ModelSpec(provider=provider_name, model_id=model_id, alias=alias_used)


class ModelFactory:
    """Thin model resolver layered on top of `pydantic_ai.models.infer_model`.

    - Native pydantic-ai providers (deepseek, anthropic, openai, moonshotai, google,
      openrouter, ollama, ...) are delegated directly to `infer_model()` without
      re-implementing provider dispatch.
    - Custom `base_url` / `api_key_env` overrides inject a custom `provider_factory`
      into `infer_model()`.
    - Custom gateways (unknown to pydantic-ai, or configured with `mode = "openai-compatible"`)
      are instantiated with `OpenAICompatibleProvider` + `OpenAIChatModel`.
    """

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig()

    def parse(self, model_spec: str | None = None) -> ModelSpec:
        """Parse a model string (or `config.default_model` when None)."""
        target = model_spec if model_spec is not None else self.config.default_model
        return parse_model_spec(target, self.config)

    def create(
        self,
        model_spec: str | None = None,
        *,
        base_url: str | None = None,
        api_key_env: str | None = None,
        _seen: frozenset[str] = frozenset(),
    ) -> ResolvedModel:
        """Build a configured pydantic-ai `Model` (or `FallbackModel` for `chain:` specs)."""
        spec = self.parse(model_spec)
        if spec.canonical in _seen:
            raise ValueError(f"Circular model chain/alias detected involving '{spec.canonical}'.")

        # Case 0: `chain:providerA:modelA,providerB:modelB` -> native FallbackModel
        if spec.provider == "chain":
            raw_members = [item.strip() for item in spec.model_id.split(",") if item.strip()]
            if len(raw_members) < 2:
                raise ValueError(
                    f"Invalid fallback chain '{spec.canonical}': provide at least 2 comma-separated models."
                )
            next_seen = _seen | {spec.canonical}
            resolved_members = [self.create(member, _seen=next_seen) for member in raw_members]
            fallback_model = FallbackModel(
                resolved_members[0].model,
                *(member.model for member in resolved_members[1:]),
            )
            canonical_members = ",".join(member.spec.canonical for member in resolved_members)
            return ResolvedModel(
                spec=ModelSpec(provider="chain", model_id=canonical_members, alias=spec.alias),
                model=fallback_model,
            )

        override: ProviderOverride | None = self.config.providers.get(spec.provider)

        effective_base_url = (
            base_url if base_url is not None else (override.base_url if override else None)
        )
        effective_api_key_env = (
            api_key_env
            if api_key_env is not None
            else (override.api_key_env if override else None)
        )
        force_openai_compat = override is not None and override.mode == "openai-compatible"
        native = is_builtin_provider(spec.provider)

        # Case 1: Custom gateway (not a pydantic-ai built-in, or forced openai-compatible)
        if not native or force_openai_compat:
            if not effective_base_url:
                raise ValueError(
                    f"Unknown built-in provider '{spec.provider}'. To use it as a custom "
                    "OpenAI-compatible gateway, configure `base_url` in `mini-pup.toml` "
                    "or pass `--base-url`."
                )
            secret: SecretStr | None = (
                resolve_secret(effective_api_key_env, provider_name=spec.provider)
                if effective_api_key_env
                else None
            )
            compat_provider = OpenAICompatibleProvider(
                spec.provider,
                base_url=effective_base_url,
                api_key=secret.get_secret_value() if secret is not None else None,
            )
            return ResolvedModel(
                spec=spec,
                model=OpenAIChatModel(spec.model_id, provider=compat_provider),
            )

        # Case 2: Native pydantic-ai provider without custom overrides -> pure infer_model()
        if effective_base_url is None and effective_api_key_env is None:
            try:
                model = infer_model(spec.canonical)
            except UserError as exc:
                raise ValueError(str(exc)) from None
            return ResolvedModel(spec=spec, model=model)

        # Case 3: Native pydantic-ai provider with custom base_url and/or api_key_env override
        provider_cls = infer_provider_class(spec.provider)
        kwargs: dict[str, Any] = {}
        if effective_base_url is not None:
            kwargs["base_url"] = effective_base_url
        if effective_api_key_env is not None:
            kwargs["api_key"] = resolve_secret(
                effective_api_key_env,
                provider_name=spec.provider,
            ).get_secret_value()

        def _custom_provider_factory(_name: str) -> Provider[Any]:
            return provider_cls(**kwargs)

        try:
            model = infer_model(spec.canonical, provider_factory=_custom_provider_factory)
        except (TypeError, UserError) as exc:
            raise ValueError(str(exc)) from None

        return ResolvedModel(spec=spec, model=model)
