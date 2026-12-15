"""Day 2 unit tests: config loading, secret handling, and multi-provider ModelFactory."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.config import (
    MissingSecretError,
    default_config,
    load_config,
    mask_secret,
    resolve_secret,
)
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel, parse_model_spec

runner = CliRunner()


def test_parse_model_spec_variants() -> None:
    cfg = default_config()

    spec_full = parse_model_spec("anthropic:claude-sonnet-4-5", cfg)
    assert spec_full.provider == "anthropic"
    assert spec_full.model_id == "claude-sonnet-4-5"
    assert spec_full.canonical == "anthropic:claude-sonnet-4-5"

    spec_alias = parse_model_spec("kimi", cfg)
    assert spec_alias.provider == "moonshotai"
    assert spec_alias.model_id == "kimi-k2.5"
    assert spec_alias.alias == "kimi"

    spec_vendor_slash = parse_model_spec("openai-chat:qwen/qwen3-coder", cfg)
    assert spec_vendor_slash.provider == "openai-chat"
    assert spec_vendor_slash.model_id == "qwen/qwen3-coder"


def test_parse_model_spec_rejects_bare_unknown_model() -> None:
    cfg = default_config()
    with pytest.raises(ValueError, match="Expected '<provider>:<model_id>'"):
        parse_model_spec("some-bare-model", cfg)


def test_load_config_respects_model_env_override(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("MINI_PUP_MODEL", "anthropic:claude-sonnet-4-5")
    cfg = load_config(cwd=tmp_path, user_config_path=tmp_path / "nonexistent.toml")
    assert cfg.default_model == "anthropic:claude-sonnet-4-5"


def test_parse_model_spec_rejects_unknown_provider() -> None:
    cfg = default_config()
    with pytest.raises(ValueError, match="Unknown provider 'unknown'"):
        parse_model_spec("unknown:some-model", cfg)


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


def test_load_config_merges_project_toml_and_custom_provider(tmp_path: Path) -> None:
    project_toml = tmp_path / "mini-pup.toml"
    project_toml.write_text(
        """
default_model = "my-relay:claude-sonnet-4-5"

[providers.moonshotai]
base_url = "https://api.moonshot.cn/v1"

[providers.my-relay]
kind = "openai-chat"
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
    assert cfg.providers["moonshotai"].kind == "moonshotai"
    assert "my-relay" in cfg.providers
    assert cfg.providers["my-relay"].api_key_env == "RELAY_API_KEY"
    assert cfg.aliases["relay"] == "my-relay:claude-sonnet-4-5"


@pytest.mark.parametrize(
    ("spec_str", "env_var", "expected_cls", "expected_provider_name"),
    [
        ("deepseek:deepseek-v4-flash", "DEEPSEEK_API_KEY", OpenAIChatModel, "deepseek"),
        ("anthropic:claude-sonnet-4-5", "ANTHROPIC_API_KEY", AnthropicModel, "anthropic"),
        ("openai:gpt-4.1-mini", "OPENAI_API_KEY", OpenAIChatModel, "openai"),
        ("moonshotai:kimi-k2.5", "MOONSHOTAI_API_KEY", OpenAIChatModel, "moonshotai"),
    ],
)
def test_model_factory_builds_all_builtin_providers(
    monkeypatch: pytest.MonkeyPatch,
    spec_str: str,
    env_var: str,
    expected_cls: type,
    expected_provider_name: str,
) -> None:
    monkeypatch.setenv(env_var, "sk-test-token-123456")
    factory = ModelFactory(default_config())
    resolved = factory.create(spec_str)

    assert isinstance(resolved.model, expected_cls)
    assert resolved.spec.provider == expected_provider_name
    assert resolved.model.model_name == spec_str.split(":", 1)[1]
    assert resolved.api_key_env == env_var


def test_model_factory_openai_chat_requires_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-token-123456")
    factory = ModelFactory(default_config())

    with pytest.raises(ValueError, match="requires a `base_url`"):
        factory.create("openai-chat:qwen/qwen3-coder")

    resolved = factory.create(
        "openai-chat:qwen/qwen3-coder",
        base_url="https://gateway.example.com/v1",
    )
    assert isinstance(resolved.model, OpenAIChatModel)
    assert resolved.base_url.rstrip("/") == "https://gateway.example.com/v1"


def test_cli_models_command_lists_providers() -> None:
    result = runner.invoke(cli.app, ["models"])
    assert result.exit_code == 0
    assert "deepseek" in result.stdout
    assert "anthropic" in result.stdout
    assert "moonshotai" in result.stdout
    assert "deepseek:deepseek-v4-flash" in result.stdout


def test_cli_ask_passes_selected_provider_model(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | None] = {}

    def fake_resolve(**kwargs: object) -> ResolvedModel:
        captured["model_spec"] = kwargs.get("model_spec")  # type: ignore[assignment]
        return ResolvedModel(
            spec=ModelSpec(provider="anthropic", model_id="claude-sonnet-4-5"),
            model=TestModel(custom_output_text="Claude mock reply"),
            base_url="https://api.anthropic.com",
            api_key_env="ANTHROPIC_API_KEY",
        )

    monkeypatch.setattr(cli, "resolve_model", fake_resolve)

    result = runner.invoke(cli.app, ["ask", "-m", "anthropic:claude-sonnet-4-5", "hello"])
    assert result.exit_code == 0
    assert captured["model_spec"] == "anthropic:claude-sonnet-4-5"
    assert "Claude mock reply" in result.stdout
    assert "model=anthropic:claude-sonnet-4-5" in result.stdout
