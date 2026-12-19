"""Day 16 tests: composable `AbstractCapability` architecture powered by `pydantic-ai-harness`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

from pydantic_ai import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness.coder import Coder
from pydantic_ai_harness.file_system import FileSystem
from pydantic_ai_harness.repo_context import RepoContext

from agent_lab.agent import create_agent
from agent_lab.capabilities import (
    ContioneWorkspaceCapability,
    WorkspaceContextCapability,
    default_capabilities,
)
from agent_lab.deps import WorkspaceDeps


def test_default_capabilities_stack_uses_harness_primitives() -> None:
    caps = default_capabilities()
    names = {type(c).__name__ for c in caps}
    assert {
        "ContioneWorkspaceCapability",
        "WorkspaceContextCapability",
        "Coder",
        "Skills",
        "Permissions",
        "ReportToolErrors",
    }.issubset(names)
    assert any(isinstance(c, Coder) for c in caps)


def test_create_agent_supports_minimal_readonly_capability_subset(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("Capability test rule.", encoding="utf-8")
    seen_tools: list[str] = []
    seen_instructions: list[str] = []

    async def inspect_stream(_messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        seen_tools.extend(t.name for t in info.function_tools)
        if info.instructions:
            seen_instructions.append(info.instructions)
        yield "Capability subset ok"

    agent = create_agent(
        FunctionModel(stream_function=inspect_stream),
        capabilities=[
            ContioneWorkspaceCapability(),
            WorkspaceContextCapability(),
            RepoContext[WorkspaceDeps](walk_up="repo_root"),
            FileSystem[WorkspaceDeps](tools=("list_files", "read_file", "grep")),
        ],
    )
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    res = agent.run_sync("Check capabilities", deps=deps)

    assert res.output == "Capability subset ok"
    assert set(seen_tools) == {"list_files", "read_file", "grep"}
    assert "Capability test rule." in "\n".join(seen_instructions)
