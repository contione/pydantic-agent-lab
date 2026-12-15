"""Day 11 tests: `chain:` FallbackModel degradation and `/usage` per-turn breakdown."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai import ModelHTTPError, ModelMessage, ModelResponse
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage
from rich.console import Console

from agent_lab.agent import StreamTurnResult, ask_once
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command


def test_model_factory_builds_fallback_model_from_chain_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek-test")

    cfg = AppConfig(
        aliases={"reliable": "chain:openai:gpt-4.1-mini,deepseek:deepseek-v4-flash"}
    )
    factory = ModelFactory(cfg)

    resolved = factory.create("reliable")
    assert isinstance(resolved.model, FallbackModel)
    assert resolved.spec.provider == "chain"
    assert resolved.spec.model_id == "openai:gpt-4.1-mini,deepseek:deepseek-v4-flash"
    assert len(resolved.model.models) == 2

    with pytest.raises(ValueError, match="at least 2 comma-separated models"):
        factory.create("chain:deepseek:deepseek-v4-flash")


def test_fallback_model_degrades_automatically_on_primary_http_error(tmp_path: Path) -> None:
    def failing_primary(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise ModelHTTPError(status_code=503, model_name="primary-down", body="Service unavailable")

    primary = FunctionModel(failing_primary)
    backup = TestModel(call_tools=[], custom_output_text="Served cleanly by fallback model!")
    chain_model = FallbackModel(primary, backup)

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = ask_once("Hello fallback", model=chain_model, deps=deps)
    assert result.output == "Served cleanly by fallback model!"


def test_slash_usage_renders_per_turn_breakdown_table(tmp_path: Path) -> None:
    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=TestModel(call_tools=[], custom_output_text="ok"),
        ),
        deps=deps,
        factory=ModelFactory(cfg),
    )
    session.record_turn(
        StreamTurnResult(
            output="Turn 1",
            usage=RunUsage(requests=1, input_tokens=100, output_tokens=50),
            elapsed_seconds=0.5,
            ttft_seconds=0.2,
            messages=[],
        ),
        user_prompt="First",
    )
    session.record_turn(
        StreamTurnResult(
            output="Turn 2",
            usage=RunUsage(requests=2, input_tokens=250, output_tokens=80),
            elapsed_seconds=1.1,
            ttft_seconds=0.3,
            messages=[],
        ),
        user_prompt="Second",
    )

    console = Console(record=True, width=120)
    assert handle_slash_command("/usage", session, console) is True
    out = console.export_text()
    assert "Per-Turn Usage Breakdown" in out
    assert "deepseek:deepseek-v4-flash" in out
    assert "2 turns" in out
    assert "480" in out
