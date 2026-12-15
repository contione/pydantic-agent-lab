"""Day 2: Multi-provider ModelFactory with `provider:model_id` parsing."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.moonshotai import MoonshotAIProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

from agent_lab.config import AppConfig, ProviderConfig, default_config, resolve_secret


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
    base_url: str
    api_key_env: str


def _default_provider_name(config: AppConfig) -> str:
    """Infer fallback provider name from `config.default_model`."""
    if ":" in config.default_model:
        prefix, _ = config.default_model.split(":", 1)
        if prefix in config.providers:
            return prefix
    return "deepseek"


def parse_model_spec(raw: str, config: AppConfig) -> ModelSpec:
    """Parse a user model string (`provider:model_id`, alias, or bare model id).

    Examples:
    - `deepseek:deepseek-v4-flash` -> ModelSpec(provider="deepseek", model_id="deepseek-v4-flash")
    - `anthropic:claude-sonnet-4-5` -> ModelSpec(provider="anthropic", model_id="claude-sonnet-4-5")
    - `claude` (alias) -> ModelSpec(provider="anthropic", model_id="claude-sonnet-4-5", alias="claude")
    - `deepseek-v4-flash` (bare) -> ModelSpec(provider="deepseek", model_id="deepseek-v4-flash")
    """
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Model specification cannot be empty.")

    alias_used: str | None = None
    if cleaned in config.aliases:
        alias_used = cleaned
        cleaned = config.aliases[cleaned].strip()

    if ":" in cleaned:
        provider_name, model_id = cleaned.split(":", 1)
        provider_name = provider_name.strip()
        model_id = model_id.strip()
    else:
        provider_name = _default_provider_name(config)
        model_id = cleaned

    if not provider_name or not model_id:
        raise ValueError(
            f"Invalid model specification '{raw}'. Expected format '<provider>:<model_id>'."
        )

    if provider_name not in config.providers:
        available = ", ".join(sorted(config.providers))
        raise ValueError(
            f"Unknown provider '{provider_name}' in '{raw}'. "
            f"Available providers: {available}."
        )

    return ModelSpec(provider=provider_name, model_id=model_id, alias=alias_used)


class ModelFactory:
    """Factory that resolves `provider:model_id` strings into pydantic-ai `Model` instances."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or default_config()

    def parse(self, model_spec: str | None = None) -> ModelSpec:
        """Parse a model string (or default model when None) against current config."""
        target = model_spec if model_spec is not None else self.config.default_model
        return parse_model_spec(target, self.config)

    def create(
        self,
        model_spec: str | None = None,
        *,
        base_url: str | None = None,
        api_key_env: str | None = None,
    ) -> ResolvedModel:
        """Build a configured pydantic-ai `Model` wrapped in `ResolvedModel`."""
        spec = self.parse(model_spec)
        provider_cfg: ProviderConfig = self.config.providers[spec.provider]

        effective_base_url = base_url if base_url is not None else provider_cfg.base_url
        effective_api_key_env = (
            api_key_env if api_key_env is not None else provider_cfg.api_key_env
        )
        secret = resolve_secret(effective_api_key_env, provider_name=spec.provider)

        model: Model
        resolved_base_url: str

        if provider_cfg.kind == "deepseek":
            provider = DeepSeekProvider(api_key=secret, base_url=effective_base_url)
            model = OpenAIChatModel(spec.model_id, provider=provider)
            resolved_base_url = provider.base_url
        elif provider_cfg.kind == "openai":
            provider = OpenAIProvider(api_key=secret, base_url=effective_base_url)
            model = OpenAIChatModel(spec.model_id, provider=provider)
            resolved_base_url = provider.base_url
        elif provider_cfg.kind == "openai-chat":
            if not effective_base_url:
                raise ValueError(
                    f"Provider '{spec.provider}' (kind='openai-chat') requires a `base_url`. "
                    "Pass `--base-url` or configure it in `mini-pup.toml`."
                )
            provider = OpenAICompatibleProvider(
                spec.provider,
                base_url=effective_base_url,
                api_key=secret,
            )
            model = OpenAIChatModel(spec.model_id, provider=provider)
            resolved_base_url = provider.base_url
        elif provider_cfg.kind == "anthropic":
            provider = AnthropicProvider(api_key=secret, base_url=effective_base_url)
            model = AnthropicModel(spec.model_id, provider=provider)
            resolved_base_url = provider.base_url
        elif provider_cfg.kind == "moonshotai":
            provider = MoonshotAIProvider(api_key=secret, base_url=effective_base_url)
            model = OpenAIChatModel(spec.model_id, provider=provider)
            resolved_base_url = provider.base_url
        else:  # pragma: no cover - guarded by Pydantic Literal validation
            raise ValueError(f"Unsupported provider kind: {provider_cfg.kind}")

        return ResolvedModel(
            spec=spec,
            model=model,
            base_url=resolved_base_url,
            api_key_env=effective_api_key_env,
        )
