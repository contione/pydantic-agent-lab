"""Day 2: Thin ModelFactory delegating built-ins to pydantic-ai's `infer_model()`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, SecretStr

from agent_lab.config import AppConfig, ProviderOverride, resolve_secret

if TYPE_CHECKING:
    from pydantic_ai.models import Model
    from pydantic_ai.providers import Provider
    from pydantic_ai.settings import ModelSettings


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
    model_settings: ModelSettings | None = None


def _build_reasoning_profile(model_id: str, reasoning_effort: str | None) -> dict[str, Any] | None:
    """Ensure unknown/new reasoning models (e.g. `gpt-6.3-*`) keep encrypted reasoning enabled."""
    if not reasoning_effort or not reasoning_effort.strip():
        return None
    from pydantic_ai.profiles.openai import openai_model_profile

    base = openai_model_profile(model_id)
    if base.get("openai_supports_encrypted_reasoning_content", False):
        return None
    return {
        **base,
        "supports_thinking": True,
        "openai_supports_reasoning": True,
        "openai_supports_encrypted_reasoning_content": True,
    }


def _build_model_settings(
    provider_name: str,
    mode: str,
    reasoning_effort: str | None,
) -> ModelSettings | None:
    """Build native pydantic-ai `ModelSettings` for reasoning effort / thinking."""
    if not reasoning_effort or not reasoning_effort.strip():
        return None
    effort = reasoning_effort.strip().lower()
    if mode in ("openai-responses", "openai-compatible") or provider_name.startswith("openai"):
        return cast("ModelSettings", {"openai_reasoning_effort": effort})
    return cast("ModelSettings", {"thinking": effort})


def is_builtin_provider(provider_name: str) -> bool:
    """Return True if `pydantic-ai` natively knows this provider name."""
    from pydantic_ai.providers import infer_provider_class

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
        reasoning_effort: str | None = None,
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
            resolved_members = [
                self.create(member, reasoning_effort=reasoning_effort, _seen=next_seen)
                for member in raw_members
            ]
            from pydantic_ai.models.fallback import FallbackModel

            fallback_model = FallbackModel(
                resolved_members[0].model,
                *(member.model for member in resolved_members[1:]),
            )
            canonical_members = ",".join(member.spec.canonical for member in resolved_members)
            return ResolvedModel(
                spec=ModelSpec(provider="chain", model_id=canonical_members, alias=spec.alias),
                model=fallback_model,
                model_settings=resolved_members[0].model_settings,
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
        effective_mode = override.mode if override is not None else "auto"
        effective_effort = (
            reasoning_effort
            if reasoning_effort is not None
            else (override.reasoning_effort if override and override.reasoning_effort else self.config.reasoning_effort)
        )
        model_settings = _build_model_settings(spec.provider, effective_mode, effective_effort)
        native = is_builtin_provider(spec.provider)

        # Case 1a: OpenAI Responses API (`mode = "openai-responses"` or `openai-responses:` prefix)
        if effective_mode == "openai-responses" or spec.provider == "openai-responses":
            from pydantic_ai.models.openai import OpenAIResponsesModel
            from pydantic_ai.providers.openai import OpenAIProvider

            secret_resp: SecretStr | None = (
                resolve_secret(effective_api_key_env, provider_name=spec.provider)
                if effective_api_key_env
                else None
            )
            resp_provider = OpenAIProvider(
                base_url=effective_base_url,
                api_key=secret_resp.get_secret_value() if secret_resp is not None else None,
            )
            return ResolvedModel(
                spec=spec,
                model=OpenAIResponsesModel(
                    spec.model_id,
                    provider=resp_provider,
                    profile=_build_reasoning_profile(spec.model_id, effective_effort),
                    settings=model_settings,
                ),
                model_settings=model_settings,
            )

        # Case 1b: Custom gateway (not a pydantic-ai built-in, or forced openai-compatible)
        if not native or effective_mode == "openai-compatible":
            if not effective_base_url:
                raise ValueError(
                    f"Unknown built-in provider '{spec.provider}'. To use it as a custom "
                    "OpenAI-compatible gateway, configure `base_url` in `contione.toml` "
                    "or pass `--base-url`."
                )
            secret: SecretStr | None = (
                resolve_secret(effective_api_key_env, provider_name=spec.provider)
                if effective_api_key_env
                else None
            )
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

            compat_provider = OpenAICompatibleProvider(
                spec.provider,
                base_url=effective_base_url,
                api_key=secret.get_secret_value() if secret is not None else None,
            )
            return ResolvedModel(
                spec=spec,
                model=OpenAIChatModel(
                    spec.model_id,
                    provider=compat_provider,
                    settings=model_settings,
                ),
                model_settings=model_settings,
            )

        # Case 2: Native pydantic-ai provider without custom overrides -> pure infer_model()
        from pydantic_ai.exceptions import UserError
        from pydantic_ai.models import infer_model
        from pydantic_ai.providers import infer_provider_class

        if effective_base_url is None and effective_api_key_env is None:
            try:
                model = infer_model(spec.canonical)
            except UserError as exc:
                raise ValueError(str(exc)) from None
            return ResolvedModel(spec=spec, model=model, model_settings=model_settings)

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

        return ResolvedModel(spec=spec, model=model, model_settings=model_settings)
