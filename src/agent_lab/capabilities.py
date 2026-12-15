"""Day 16: Standard `pydantic-ai` `AbstractCapability` modules for mini-pup."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic_ai import RunContext
from pydantic_ai.agent import AgentInstructions
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.toolsets import AbstractToolset

from agent_lab.deps import WorkspaceDeps
from agent_lab.rules import build_dynamic_instructions
from agent_lab.skills import skills_toolset
from agent_lab.subagents import subagent_toolset
from agent_lab.tools import readonly_fs_toolset, shell_toolset, write_fs_toolset


@dataclass
class WorkspaceRulesCapability(AbstractCapability[WorkspaceDeps]):
    """Injects runtime metadata, upward `AGENTS.md` rules, and `SKILL.md` index."""

    def get_instructions(self) -> AgentInstructions[WorkspaceDeps]:
        def _instructions(ctx: RunContext[WorkspaceDeps]) -> str:
            return build_dynamic_instructions(ctx.deps)

        return _instructions


@dataclass
class ReadonlyFilesystemCapability(AbstractCapability[WorkspaceDeps]):
    """Provides safe read-only workspace tools (`list_dir`, `read_file`, `grep_search`)."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return readonly_fs_toolset


@dataclass
class WriteFilesystemCapability(AbstractCapability[WorkspaceDeps]):
    """Provides guarded file creation and exact search/replace diff editing."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return write_fs_toolset


@dataclass
class ShellCapability(AbstractCapability[WorkspaceDeps]):
    """Provides async `run_shell` with risk classification and HITL approval."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return shell_toolset


@dataclass
class SkillsCapability(AbstractCapability[WorkspaceDeps]):
    """Provides on-demand `load_skill` tool for `SKILL.md` files."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return skills_toolset


@dataclass
class SubagentsCapability(AbstractCapability[WorkspaceDeps]):
    """Provides isolated read-only research subagent delegation tools."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return subagent_toolset


def default_capabilities() -> list[AbstractCapability[WorkspaceDeps]]:
    """Return the standard composable capability stack for mini-pup."""
    return [
        WorkspaceRulesCapability(),
        ReadonlyFilesystemCapability(),
        WriteFilesystemCapability(),
        ShellCapability(),
        SkillsCapability(),
        SubagentsCapability(),
    ]
