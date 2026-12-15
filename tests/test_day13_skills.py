"""Day 13 tests: `SKILL.md` frontmatter discovery, low-token index, and `load_skill` tool."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from rich.console import Console

from agent_lab.agent import ask_once
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command
from agent_lab.rules import build_dynamic_instructions
from agent_lab.skills import discover_skills, load_skill


def test_discover_skills_finds_builtin_and_workspace_override(tmp_path: Path) -> None:
    ws_skill = tmp_path / "skills" / "custom-audit"
    ws_skill.mkdir(parents=True)
    (ws_skill / "SKILL.md").write_text(
        "---\nname: custom-audit\ndescription: Custom security audit skill.\n---\n\n# Body\nFull guide.",
        encoding="utf-8",
    )

    skills = discover_skills(tmp_path, user_skills_dir=tmp_path / "no-user-skills")
    assert "code-review" in skills
    assert "custom-audit" in skills
    assert skills["custom-audit"].source == "workspace"

    # Dynamic instructions include ONLY metadata index, not full SKILL.md body
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    prompt = build_dynamic_instructions(deps)
    assert "custom-audit" in prompt
    assert "Full guide." not in prompt


def test_load_skill_tool_reads_full_body_and_handles_missing(tmp_path: Path) -> None:
    ctx = SimpleNamespace(deps=WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only"))
    loaded = load_skill(ctx, "code-review")  # type: ignore[arg-type]
    assert "# Code Review Skill" in loaded
    assert "Verdict" in loaded

    missing = load_skill(ctx, "nonexistent-skill")  # type: ignore[arg-type]
    assert "not found" in missing


def test_agent_loads_skill_on_demand_and_slash_skills_lists_it(tmp_path: Path) -> None:
    step = 0

    def skill_calling_model(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        nonlocal step
        step += 1
        if step == 1:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="load_skill", args={"name": "code-review"})]
            )
        tool_out = str(messages[-1].parts[0].content)
        assert "Verdict" in tool_out
        return ModelResponse(parts=[TextPart(content="Loaded code-review skill successfully.")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = ask_once("Review this module", model=FunctionModel(skill_calling_model), deps=deps)
    assert "Loaded code-review skill" in result.output

    cfg = AppConfig()
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=TestModel(call_tools=[], custom_output_text="ok"),
        ),
        deps=deps,
        factory=ModelFactory(cfg),
    )
    console = Console(record=True, width=120)
    assert handle_slash_command("/skills", session, console) is True
    assert "code-review" in console.export_text()
