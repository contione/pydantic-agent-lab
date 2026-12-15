"""Day 16 tests: composable `AbstractCapability` architecture."""

from __future__ import annotations

from pathlib import Path

from pydantic_ai import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_lab.agent import create_agent
from agent_lab.capabilities import (
    ReadonlyFilesystemCapability,
    WorkspaceRulesCapability,
    default_capabilities,
)
from agent_lab.deps import WorkspaceDeps


def test_default_capabilities_stack_has_six_composable_units() -> None:
    caps = default_capabilities()
    assert len(caps) == 6
    names = {type(c).__name__ for c in caps}
    assert names == {
        "WorkspaceRulesCapability",
        "ReadonlyFilesystemCapability",
        "WriteFilesystemCapability",
        "ShellCapability",
        "SkillsCapability",
        "SubagentsCapability",
    }


def test_create_agent_supports_minimal_readonly_capability_subset(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("Capability test rule.", encoding="utf-8")
    seen_tools: list[str] = []
    seen_instructions: list[str] = []

    def inspect_model(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen_tools.extend(t.name for t in info.function_tools)
        if info.instructions:
            seen_instructions.append(info.instructions)
        return ModelResponse(parts=[TextPart(content="Capability subset ok")])

    agent = create_agent(
        FunctionModel(inspect_model),
        capabilities=[WorkspaceRulesCapability(), ReadonlyFilesystemCapability()],
    )
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    res = agent.run_sync("Check capabilities", deps=deps)

    assert res.output == "Capability subset ok"
    assert set(seen_tools) == {"list_dir", "read_file", "grep_search"}
    assert "Capability test rule." in seen_instructions[0]
