"""Day 2: Configuration models, TOML loading, and safe secret resolution."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr

ProviderKind = Literal["deepseek", "openai", "openai-chat", "anthropic", "moonshotai"]

DEFAULT_PROVIDER = "deepseek"
USER_CONFIG_PATH = Path.home() / ".mini_pup" / "config.toml"
PROJECT_CONFIG_FILENAME = "mini-pup.toml"
CONFIG_ENV_VAR = "MINI_PUP_CONFIG"
MODEL_ENV_VAR = "MINI_PUP_MODEL"

_ALIAS_TO_PROVIDER: dict[str, str] = {
    "fast": "deepseek",
    "deepseek": "deepseek",
    "claude": "anthropic",
    "gpt": "openai",
    "kimi": "moonshotai",
}


class MissingSecretError(ValueError):
    """Raised when a required API key environment variable is missing or blank."""

    def __init__(self, env_var: str, provider_name: str | None = None) -> None:
        self.env_var = env_var
        self.provider_name = provider_name
        target = f" for provider '{provider_name}'" if provider_name else ""
        super().__init__(
            f"Missing API key{target}: environment variable '{env_var}' is not set. "
            f"Set it in your shell or a local .env file before running `mini-pup`."
        )


class ProviderConfig(BaseModel):
    """Configuration for a single model provider (no plaintext secrets stored here)."""

    kind: ProviderKind
    api_key_env: str = Field(..., min_length=1)
    base_url: str | None = None
    default_model: str | None = None
    description: str = ""


class AppConfig(BaseModel):
    """Top-level configuration for mini-pup."""

    default_model: str
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    aliases: dict[str, str] = Field(default_factory=dict)


def default_providers() -> dict[str, ProviderConfig]:
    """Single source of truth for built-in provider presets."""
    return {
        "deepseek": ProviderConfig(
            kind="deepseek",
            api_key_env="DEEPSEEK_API_KEY",
            base_url="https://api.deepseek.com",
            default_model="deepseek-v4-flash",
            description="DeepSeek official API",
        ),
        "openai": ProviderConfig(
            kind="openai",
            api_key_env="OPENAI_API_KEY",
            base_url="https://api.openai.com/v1",
            default_model="gpt-4.1-mini",
            description="OpenAI official API",
        ),
        "openai-chat": ProviderConfig(
            kind="openai-chat",
            api_key_env="OPENAI_API_KEY",
            base_url=None,
            default_model=None,
            description="Generic OpenAI-compatible gateway (requires base_url)",
        ),
        "anthropic": ProviderConfig(
            kind="anthropic",
            api_key_env="ANTHROPIC_API_KEY",
            base_url="https://api.anthropic.com",
            default_model="claude-sonnet-4-5",
            description="Anthropic Claude Messages API",
        ),
        "moonshotai": ProviderConfig(
            kind="moonshotai",
            api_key_env="MOONSHOTAI_API_KEY",
            base_url="https://api.moonshot.ai/v1",
            default_model="kimi-k2.5",
            description="MoonshotAI (Kimi) API",
        ),
    }


def _derive_aliases(providers: dict[str, ProviderConfig]) -> dict[str, str]:
    """Derive shorthand aliases from provider default models to avoid duplicating model IDs."""
    aliases: dict[str, str] = {}
    for alias, provider_name in _ALIAS_TO_PROVIDER.items():
        provider = providers.get(provider_name)
        if provider and provider.default_model:
            aliases[alias] = f"{provider_name}:{provider.default_model}"
    return aliases


def default_config() -> AppConfig:
    """Return the built-in default application configuration."""
    providers = default_providers()
    default_provider_cfg = providers[DEFAULT_PROVIDER]
    assert default_provider_cfg.default_model is not None
    return AppConfig(
        default_model=f"{DEFAULT_PROVIDER}:{default_provider_cfg.default_model}",
        providers=providers,
        aliases=_derive_aliases(providers),
    )


def _merge_config_dict(base: AppConfig, raw: dict[str, Any]) -> AppConfig:
    """Merge a parsed TOML dictionary onto an existing AppConfig."""
    providers = dict(base.providers)
    raw_providers = raw.get("providers")
    if isinstance(raw_providers, dict):
        for name, cfg in raw_providers.items():
            if not isinstance(cfg, dict):
                raise TypeError(f"Invalid provider config for '{name}': expected a TOML table.")
            if name in providers:
                merged = providers[name].model_dump()
                merged.update(cfg)
                providers[name] = ProviderConfig.model_validate(merged)
            else:
                providers[name] = ProviderConfig.model_validate(cfg)

    aliases = dict(base.aliases)
    raw_aliases = raw.get("aliases")
    if isinstance(raw_aliases, dict):
        for alias, target in raw_aliases.items():
            if not isinstance(target, str) or not target.strip():
                raise ValueError(f"Invalid alias '{alias}': target must be a non-empty string.")
            aliases[alias] = target.strip()

    default_model = base.default_model
    if "default_model" in raw:
        val = raw["default_model"]
        if not isinstance(val, str) or not val.strip():
            raise ValueError("'default_model' must be a non-empty string.")
        default_model = val.strip()

    return AppConfig(
        default_model=default_model,
        providers=providers,
        aliases=aliases,
    )


def load_toml_file(path: Path) -> dict[str, Any]:
    """Read and parse a TOML file."""
    with path.open("rb") as f:
        return tomllib.load(f)


def load_config(
    config_path: Path | None = None,
    *,
    cwd: Path | None = None,
    user_config_path: Path = USER_CONFIG_PATH,
) -> AppConfig:
    """Load AppConfig by layering built-in defaults, TOML configs, and env overrides.

    Precedence (lowest -> highest):
    1. Built-in defaults (`default_config()`)
    2. User global config (`~/.mini_pup/config.toml`)
    3. Project config (`./mini-pup.toml`) or `MINI_PUP_CONFIG` env var
    4. Explicit `config_path` argument (if provided)
    5. `MINI_PUP_MODEL` environment variable (overrides `default_model`)
    """
    config = default_config()

    candidate_paths: list[Path] = []
    if user_config_path.is_file():
        candidate_paths.append(user_config_path)

    if config_path is not None:
        if not config_path.is_file():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        candidate_paths.append(config_path)
    else:
        env_path = os.environ.get(CONFIG_ENV_VAR, "").strip()
        if env_path:
            p = Path(env_path).expanduser()
            if not p.is_file():
                raise FileNotFoundError(
                    f"Config file specified by {CONFIG_ENV_VAR} not found: {p}"
                )
            candidate_paths.append(p)
        else:
            project_file = (cwd or Path.cwd()) / PROJECT_CONFIG_FILENAME
            if project_file.is_file():
                candidate_paths.append(project_file)

    for path in candidate_paths:
        raw = load_toml_file(path)
        config = _merge_config_dict(config, raw)

    env_model = os.environ.get(MODEL_ENV_VAR, "").strip()
    if env_model:
        config = config.model_copy(update={"default_model": env_model})

    return config


def resolve_secret(env_var: str, *, provider_name: str | None = None) -> SecretStr:
    """Resolve an API key from the environment and wrap it in Pydantic's SecretStr."""
    value = os.environ.get(env_var, "").strip()
    if not value:
        raise MissingSecretError(env_var=env_var, provider_name=provider_name)
    return SecretStr(value)


def has_secret(env_var: str) -> bool:
    """Check whether an API key environment variable is set and non-empty."""
    return bool(os.environ.get(env_var, "").strip())


def mask_secret(secret: SecretStr | None) -> str:
    """Return a safe display string without exposing the full secret."""
    if secret is None:
        return "missing"
    raw = secret.get_secret_value()
    if len(raw) <= 8:
        return "****"
    return f"{raw[:4]}...{raw[-4:]}"
