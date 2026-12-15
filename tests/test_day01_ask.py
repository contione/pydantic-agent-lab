"""Day 1 unit tests using pydantic-ai's deterministic TestModel (no API key required)."""

from __future__ import annotations

import pytest
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import ask_once, build_openai_compatible_model
from agent_lab.model_factory import ModelSpec, ResolvedModel

runner = CliRunner()


def test_ask_once_returns_output_and_usage() -> None:
    model = TestModel(custom_output_text="Hello from mini-pup Day 1!")
    result = ask_once("Say hello", model=model)

    assert result.output == "Hello from mini-pup Day 1!"
    usage = result.usage
    assert usage.requests == 1
    assert usage.total_tokens > 0


def test_missing_api_key_raises_helpful_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NON_EXISTENT_TEST_KEY", raising=False)
    with pytest.raises(ValueError, match="NON_EXISTENT_TEST_KEY"):
        build_openai_compatible_model(api_key_env="NON_EXISTENT_TEST_KEY")


def test_cli_ask_command_with_mocked_model(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(custom_output_text="CLI test ok"),
        base_url="https://api.deepseek.com",
        api_key_env="DEEPSEEK_API_KEY",
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    result = runner.invoke(cli.app, ["ask", "ping"])
    assert result.exit_code == 0
    assert "CLI test ok" in result.stdout
    assert "model=deepseek:deepseek-v4-flash" in result.stdout
    assert "requests=1" in result.stdout
