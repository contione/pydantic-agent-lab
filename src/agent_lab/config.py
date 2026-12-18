"""Day 2: Layered TOML configuration and safe secret resolution."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator

DEFAULT_MODEL = "deepseek:deepseek-v4-flash"
USER_CONFIG_PATH = Path.home() / ".contione" / "config.toml"
LEGACY_USER_CONFIG_PATH = Path.home() / ".mini_pup" / "config.toml"
PROJECT_CONFIG_FILENAME = "contione.toml"
LEGACY_PROJECT_CONFIG_FILENAME = "mini-pup.toml"
CONFIG_ENV_VAR = "CONTIONE_CONFIG"
LEGACY_CONFIG_ENV_VAR = "MINI_PUP_CONFIG"
MODEL_ENV_VAR = "CONTIONE_MODEL"
LEGACY_MODEL_ENV_VAR = "MINI_PUP_MODEL"
REASONING_EFFORT_ENV_VAR = "CONTIONE_REASONING_EFFORT"

ProviderMode = Literal["auto", "openai-compatible", "openai-responses"]


class MissingSecretError(ValueError):
    """Raised when a required API key environment variable is missing or blank."""

    def __init__(self, env_var: str, provider_name: str | None = None) -> None:
        self.env_var = env_var
        self.provider_name = provider_name
        target = f" for provider '{provider_name}'" if provider_name else ""
        super().__init__(
            f"Missing API key{target}: environment variable '{env_var}' is not set. "
            "Set it in your shell or a local .env file before running `contione`."
        )


class ProviderOverride(BaseModel):
    """Optional override for a built-in provider or definition of a custom gateway.

    Never stores plaintext API keys — only references an env var name via `api_key_env`.
    """

    base_url: str | None = None
    api_key_env: str | None = None
    mode: ProviderMode = "auto"
    description: str = ""
    reasoning_effort: str | None = None
    context_window: int | None = None

    @field_validator("base_url", "api_key_env", "reasoning_effort", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("context_window")
    @classmethod
    def _positive_context_window(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("'context_window' must be a positive integer.")
        return value


class AppConfig(BaseModel):
    """Top-level configuration for Contione."""

    default_model: str = DEFAULT_MODEL
    reasoning_effort: str | None = None
    context_window: int | None = None
    providers: dict[str, ProviderOverride] = Field(default_factory=dict)
    aliases: dict[str, str] = Field(default_factory=dict)

    @field_validator("reasoning_effort", mode="before")
    @classmethod
    def _empty_effort_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("context_window")
    @classmethod
    def _positive_app_context_window(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("'context_window' must be a positive integer.")
        return value

    def effective_context_window(self, provider_name: str) -> int | None:
        """Return provider-specific or top-level context window override, if configured."""
        override = self.providers.get(provider_name)
        if override is not None and override.context_window is not None:
            return override.context_window
        return self.context_window


def _merge_config_dict(base: AppConfig, raw: dict[str, Any]) -> AppConfig:
    """Merge a parsed TOML dictionary onto an existing AppConfig."""
    providers = dict(base.providers)
    raw_providers = raw.get("providers")
    if raw_providers is not None:
        if not isinstance(raw_providers, dict):
            raise TypeError("'providers' must be a TOML table.")
        for name, cfg in raw_providers.items():
            if not isinstance(cfg, dict):
                raise TypeError(f"Invalid provider config for '{name}': expected a TOML table.")
            if name in providers:
                merged = providers[name].model_dump()
                merged.update(cfg)
                providers[name] = ProviderOverride.model_validate(merged)
            else:
                providers[name] = ProviderOverride.model_validate(cfg)

    aliases = dict(base.aliases)
    raw_aliases = raw.get("aliases")
    if raw_aliases is not None:
        if not isinstance(raw_aliases, dict):
            raise TypeError("'aliases' must be a TOML table.")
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

    reasoning_effort = base.reasoning_effort
    if "reasoning_effort" in raw:
        val = raw["reasoning_effort"]
        if val is not None and not isinstance(val, str):
            raise TypeError("'reasoning_effort' must be a string.")
        reasoning_effort = val.strip() if isinstance(val, str) and val.strip() else None

    context_window = base.context_window
    if "context_window" in raw:
        val = raw["context_window"]
        if val is not None and (isinstance(val, bool) or not isinstance(val, int)):
            raise TypeError("'context_window' must be an integer.")
        context_window = val

    return AppConfig(
        default_model=default_model,
        reasoning_effort=reasoning_effort,
        context_window=context_window,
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
    """Load AppConfig by layering defaults, TOML files, and env overrides.

    Precedence (lowest -> highest):
    1. `AppConfig()` defaults
    2. User global config (`~/.contione/config.toml`, fallback `~/.mini_pup/config.toml`)
    3. Project config (`./contione.toml`, fallback `./mini-pup.toml`) or `CONTIONE_CONFIG` env var
    4. Explicit `config_path` argument (if provided)
    5. `CONTIONE_MODEL` / `CONTIONE_REASONING_EFFORT` env vars
    """
    config = AppConfig()

    candidate_paths: list[Path] = []
    if user_config_path.is_file():
        candidate_paths.append(user_config_path)
    elif user_config_path == USER_CONFIG_PATH and LEGACY_USER_CONFIG_PATH.is_file():
        candidate_paths.append(LEGACY_USER_CONFIG_PATH)

    if config_path is not None:
        if not config_path.is_file():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        candidate_paths.append(config_path)
    else:
        env_path = (
            os.environ.get(CONFIG_ENV_VAR, "").strip()
            or os.environ.get(LEGACY_CONFIG_ENV_VAR, "").strip()
        )
        if env_path:
            p = Path(env_path).expanduser()
            if not p.is_file():
                raise FileNotFoundError(
                    f"Config file specified by {CONFIG_ENV_VAR} not found: {p}"
                )
            candidate_paths.append(p)
        else:
            base_dir = cwd or Path.cwd()
            project_file = base_dir / PROJECT_CONFIG_FILENAME
            legacy_project_file = base_dir / LEGACY_PROJECT_CONFIG_FILENAME
            if project_file.is_file():
                candidate_paths.append(project_file)
            elif legacy_project_file.is_file():
                candidate_paths.append(legacy_project_file)

    for path in candidate_paths:
        raw = load_toml_file(path)
        config = _merge_config_dict(config, raw)

    env_model = (
        os.environ.get(MODEL_ENV_VAR, "").strip()
        or os.environ.get(LEGACY_MODEL_ENV_VAR, "").strip()
    )
    if env_model:
        config = config.model_copy(update={"default_model": env_model})

    env_effort = os.environ.get(REASONING_EFFORT_ENV_VAR, "").strip()
    if env_effort:
        config = config.model_copy(update={"reasoning_effort": env_effort})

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
