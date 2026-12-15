"""Day 4 tests: Pydantic structured output (`CodeIntent`) and `RunContext[WorkspaceDeps]`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_ai import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.deps import WorkspaceDeps
from agent_lab.intent import CodeIntent, classify_intent
from agent_lab.model_factory import ModelSpec, ResolvedModel

runner = CliRunner()


def test_code_intent_schema_validation() -> None:
    valid = CodeIntent(
        category="refactor",
        summary="Simplify CLI streaming loop",
        requires_write=True,
        risk_level="medium",
        confidence=0.92,
        suggested_steps=["Inspect cli.py", "Refactor helper", "Run pytest"],
        blocked_by_permission=False,
    )
    assert valid.category == "refactor"

    with pytest.raises(ValidationError):
        CodeIntent(
            category="invalid-category",  # type: ignore[arg-type]
            summary="Bad category",
            requires_write=False,
            risk_level="low",
            confidence=0.5,
        )

    with pytest.raises(ValidationError):
        CodeIntent(
            category="explain",
            summary="Out of bounds confidence",
            requires_write=False,
            risk_level="low",
            confidence=1.5,
        )


def test_workspace_deps_injected_into_instructions(tmp_path: Path) -> None:
    captured_instructions: list[str] = []

    def fake_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.instructions:
            captured_instructions.append(info.instructions)
        tool_name = info.output_tools[0].name
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=tool_name,
                    args={
                        "category": "explain",
                        "summary": "Explain repository layout",
                        "requires_write": False,
                        "risk_level": "low",
                        "confidence": 0.95,
                        "suggested_steps": ["Read README.md"],
                        "blocked_by_permission": False,
                    },
                )
            ]
        )

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = classify_intent("Explain the project", model=FunctionModel(fake_model), deps=deps)

    assert isinstance(result.output, CodeIntent)
    assert result.output.category == "explain"
    assert captured_instructions
    assert str(tmp_path.resolve()) in captured_instructions[0]
    assert "read-only" in captured_instructions[0]


def test_output_validator_triggers_model_retry_on_permission_mismatch(tmp_path: Path) -> None:
    attempts = 0

    def retrying_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal attempts
        attempts += 1
        tool_name = info.output_tools[0].name
        # First attempt forgets to set blocked_by_permission=True in read-only mode
        blocked = attempts >= 2
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=tool_name,
                    args={
                        "category": "refactor",
                        "summary": "Refactor cli.py",
                        "requires_write": True,
                        "risk_level": "medium",
                        "confidence": 0.9,
                        "suggested_steps": ["Edit cli.py"],
                        "blocked_by_permission": blocked,
                    },
                )
            ]
        )

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = classify_intent("Refactor cli.py", model=FunctionModel(retrying_model), deps=deps)

    assert attempts == 2
    assert result.usage.requests == 2
    assert result.output.requires_write is True
    assert result.output.blocked_by_permission is True


def test_classify_intent_with_test_model(tmp_path: Path) -> None:
    model = TestModel(
        custom_output_args={
            "category": "test",
            "summary": "Add unit tests for config loader",
            "requires_write": True,
            "risk_level": "low",
            "confidence": 0.88,
            "suggested_steps": ["Create test file", "Run pytest"],
            "blocked_by_permission": False,
        }
    )
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="full")
    result = classify_intent("Write tests for config", model=model, deps=deps)

    assert isinstance(result.output, CodeIntent)
    assert result.output.category == "test"
    assert result.output.blocked_by_permission is False


def test_cli_classify_command_rich_and_json(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = TestModel(
        custom_output_args={
            "category": "debug",
            "summary": "Fix streaming redraw bug",
            "requires_write": True,
            "risk_level": "medium",
            "confidence": 0.91,
            "suggested_steps": ["Reproduce issue", "Patch cli.py"],
            "blocked_by_permission": True,
        }
    )
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=fake_model,
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    rich_res = runner.invoke(cli.app, ["classify", "-p", "read-only", "Fix bug"])
    assert rich_res.exit_code == 0
    assert "debug" in rich_res.stdout
    assert "Fix streaming redraw bug" in rich_res.stdout
    assert "yes (read-only)" in rich_res.stdout

    json_res = runner.invoke(cli.app, ["classify", "-p", "read-only", "--json", "Fix bug"])
    assert json_res.exit_code == 0
    payload = json.loads(json_res.stdout)
    assert payload["category"] == "debug"
    assert payload["blocked_by_permission"] is True
