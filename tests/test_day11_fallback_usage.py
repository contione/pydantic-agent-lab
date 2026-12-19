"""Day 11 tests: `chain:` FallbackModel degradation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai import ModelHTTPError, ModelMessage, ModelResponse
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from agent_lab.agent import ask_once
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory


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

    async def failing_stream(_messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        raise ModelHTTPError(status_code=503, model_name="primary-down", body="Service unavailable")
        yield ""  # pragma: no cover

    primary = FunctionModel(failing_primary, stream_function=failing_stream)
    backup = TestModel(call_tools=[], custom_output_text="Served cleanly by fallback model!")
    chain_model = FallbackModel(primary, backup)

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = ask_once("Hello fallback", model=chain_model, deps=deps)
    assert result.output == "Served cleanly by fallback model!"
