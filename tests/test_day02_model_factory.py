"""Day 2 unit tests: layered TOML config, secret handling, and thin ModelFactory."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.config import (
    AppConfig,
    MissingSecretError,
    ProviderOverride,
    load_config,
    mask_secret,
    resolve_secret,
)
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel, parse_model_spec

runner = CliRunner()


def test_parse_model_spec_variants() -> None:
    cfg = AppConfig(aliases={"kimi": "moonshotai:kimi-k2.5"})

    spec_full = parse_model_spec("anthropic:claude-sonnet-4-5", cfg)
    assert spec_full.provider == "anthropic"
    assert spec_full.model_id == "claude-sonnet-4-5"
    assert spec_full.canonical == "anthropic:claude-sonnet-4-5"

    spec_alias = parse_model_spec("kimi", cfg)
    assert spec_alias.provider == "moonshotai"
    assert spec_alias.model_id == "kimi-k2.5"
    assert spec_alias.alias == "kimi"

    spec_vendor_slash = parse_model_spec("my-relay:qwen/qwen3-coder", cfg)
    assert spec_vendor_slash.provider == "my-relay"
    assert spec_vendor_slash.model_id == "qwen/qwen3-coder"


def test_parse_model_spec_rejects_bare_string() -> None:
    with pytest.raises(ValueError, match="Expected '<provider>:<model_id>'"):
        parse_model_spec("some-bare-model", AppConfig())


def test_resolve_secret_masks_value_and_errors_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_SECRET_KEY", "sk-1234567890abcdef")
    secret = resolve_secret("TEST_SECRET_KEY", provider_name="deepseek")
    assert "sk-1234567890abcdef" not in str(secret)
    assert mask_secret(secret) == "sk-1...cdef"

    monkeypatch.delenv("TEST_SECRET_KEY", raising=False)
    with pytest.raises(MissingSecretError, match="TEST_SECRET_KEY"):
        resolve_secret("TEST_SECRET_KEY", provider_name="deepseek")


def test_load_config_merges_project_toml_and_env_override(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("MINI_PUP_MODEL", raising=False)
    project_toml = tmp_path / "mini-pup.toml"
    project_toml.write_text(
        """
default_model = "my-relay:claude-sonnet-4-5"

[providers.moonshotai]
base_url = "https://api.moonshot.cn/v1"

[providers.my-relay]
base_url = "https://relay.example.com/v1"
api_key_env = "RELAY_API_KEY"
description = "Test relay"

[aliases]
relay = "my-relay:claude-sonnet-4-5"
""".strip(),
        encoding="utf-8",
    )

    cfg = load_config(cwd=tmp_path, user_config_path=tmp_path / "nonexistent.toml")
    assert cfg.default_model == "my-relay:claude-sonnet-4-5"
    assert cfg.providers["moonshotai"].base_url == "https://api.moonshot.cn/v1"
    assert cfg.providers["my-relay"].api_key_env == "RELAY_API_KEY"
    assert cfg.aliases["relay"] == "my-relay:claude-sonnet-4-5"

    monkeypatch.setenv("MINI_PUP_MODEL", "anthropic:claude-sonnet-4-5")
    cfg_env = load_config(cwd=tmp_path, user_config_path=tmp_path / "nonexistent.toml")
    assert cfg_env.default_model == "anthropic:claude-sonnet-4-5"


@pytest.mark.parametrize(
    ("spec_str", "env_var", "expected_cls"),
    [
        ("deepseek:deepseek-v4-flash", "DEEPSEEK_API_KEY", OpenAIChatModel),
        ("anthropic:claude-sonnet-4-5", "ANTHROPIC_API_KEY", AnthropicModel),
        ("openai:gpt-4.1-mini", "OPENAI_API_KEY", OpenAIResponsesModel),
        ("openai-chat:gpt-4.1-mini", "OPENAI_API_KEY", OpenAIChatModel),
        ("moonshotai:kimi-k2.5", "MOONSHOTAI_API_KEY", OpenAIChatModel),
    ],
)
def test_model_factory_delegates_native_providers_to_infer_model(
    monkeypatch: pytest.MonkeyPatch,
    spec_str: str,
    env_var: str,
    expected_cls: type,
) -> None:
    monkeypatch.setenv(env_var, "sk-test-token-123456")
    resolved = ModelFactory().create(spec_str)

    assert isinstance(resolved.model, expected_cls)
    assert resolved.model.model_name == spec_str.split(":", 1)[1]


def test_model_factory_overrides_native_provider_base_url_and_key_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CUSTOM_MOONSHOT_KEY", "sk-custom-moonshot")
    cfg = AppConfig(
        providers={
            "moonshotai": ProviderOverride(
                base_url="https://api.moonshot.cn/v1",
                api_key_env="CUSTOM_MOONSHOT_KEY",
            )
        }
    )
    resolved = ModelFactory(cfg).create("moonshotai:kimi-k2.5")
    assert isinstance(resolved.model, OpenAIChatModel)
    assert resolved.model.base_url is not None
    assert resolved.model.base_url.rstrip("/") == "https://api.moonshot.cn/v1"


def test_model_factory_custom_gateway_requires_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RELAY_KEY", "sk-relay-token")
    factory = ModelFactory()

    with pytest.raises(ValueError, match="Unknown built-in provider 'my-relay'"):
        factory.create("my-relay:qwen/qwen3-coder")

    resolved = factory.create(
        "my-relay:qwen/qwen3-coder",
        base_url="https://gateway.example.com/v1",
        api_key_env="RELAY_KEY",
    )
    assert isinstance(resolved.model, OpenAIChatModel)
    assert resolved.model.base_url is not None
    assert resolved.model.base_url.rstrip("/") == "https://gateway.example.com/v1"


def test_cli_models_command_shows_default_and_custom_config(tmp_path: Path) -> None:
    cfg_file = tmp_path / "custom.toml"
    cfg_file.write_text(
        """
default_model = "deepseek:deepseek-v4-flash"

[providers.my-relay]
base_url = "https://relay.example.com/v1"
api_key_env = "RELAY_API_KEY"

[aliases]
claude = "anthropic:claude-sonnet-4-5"
""".strip(),
        encoding="utf-8",
    )
    result = runner.invoke(cli.app, ["models", "-c", str(cfg_file)])
    assert result.exit_code == 0
    assert "deepseek:deepseek-v4-flash" in result.stdout
    assert "my-relay" in result.stdout
    assert "claude" in result.stdout


def test_cli_ask_passes_selected_provider_model(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | None] = {}

    def fake_resolve(**kwargs: object) -> ResolvedModel:
        captured["model_spec"] = kwargs.get("model_spec")  # type: ignore[assignment]
        return ResolvedModel(
            spec=ModelSpec(provider="anthropic", model_id="claude-sonnet-4-5"),
            model=TestModel(call_tools=[], custom_output_text="Claude mock reply"),
        )

    monkeypatch.setattr(cli, "resolve_model", fake_resolve)

    result = runner.invoke(cli.app, ["ask", "-m", "anthropic:claude-sonnet-4-5", "hello"])
    assert result.exit_code == 0
    assert captured["model_spec"] == "anthropic:claude-sonnet-4-5"
    assert "Claude mock reply" in result.stdout
    assert "model=anthropic:claude-sonnet-4-5" in result.stdout
