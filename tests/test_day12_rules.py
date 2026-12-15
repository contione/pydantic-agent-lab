"""Day 12 tests: upward `AGENTS.md` discovery, dynamic prompt injection, and `/system_prompt`."""

from __future__ import annotations

from pathlib import Path

from pydantic_ai import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from rich.console import Console

from agent_lab.agent import ask_once
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command
from agent_lab.rules import build_dynamic_instructions, discover_rules_files


def test_discover_rules_files_walks_upward_to_git_root(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "AGENTS.md").write_text("Root rule: use snake_case.", encoding="utf-8")

    subdir = repo / "packages" / "app"
    subdir.mkdir(parents=True)
    (subdir / "AGENTS.md").write_text("Subdir rule: always return JSON.", encoding="utf-8")

    global_file = tmp_path / "global_AGENTS.md"
    global_file.write_text("Global rule: be concise.", encoding="utf-8")

    found = discover_rules_files(subdir, global_rules_path=global_file)
    assert len(found) == 3
    assert found[0].scope == "global"
    assert found[1].path == (repo / "AGENTS.md").resolve()
    assert found[2].path == (subdir / "AGENTS.md").resolve()


def test_agent_injects_agents_md_into_dynamic_instructions(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text(
        "Always end every reply with the exact tag [PUPPY-RULE-OK].",
        encoding="utf-8",
    )
    seen_instructions: list[str] = []

    def inspecting_model(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.instructions:
            seen_instructions.append(info.instructions)
        return ModelResponse(parts=[TextPart(content="Acknowledged [PUPPY-RULE-OK]")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = ask_once("Say hi", model=FunctionModel(inspecting_model), deps=deps)

    assert "[PUPPY-RULE-OK]" in result.output
    assert seen_instructions
    assert "Always end every reply with the exact tag [PUPPY-RULE-OK]." in seen_instructions[0]


def test_slash_system_prompt_view_add_and_reset(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("Project rule: strict typing.", encoding="utf-8")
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
    console = Console(record=True, width=120)

    assert handle_slash_command("/system_prompt", session, console) is True
    assert "Project rule: strict typing." in console.export_text()

    assert handle_slash_command("/system_prompt add Reply in Haiku", session, console) is True
    assert "Reply in Haiku" in build_dynamic_instructions(session.deps)

    assert handle_slash_command("/system_prompt reset", session, console) is True
    assert session.deps.extra_instructions == ""
