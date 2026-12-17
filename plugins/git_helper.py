"""Example mini-pup plugin: `git-helper` (provides `git_summary` capability without editing core)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset

from agent_lab.deps import WorkspaceDeps

PLUGIN_NAME = "git-helper"
PLUGIN_DESCRIPTION = "Provides a read-only `git_summary` tool showing branch, status, and recent commits."


def _run_git(cwd: str, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        check=False,
    )
    return (proc.stdout or proc.stderr).strip()


git_helper_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="plugin-git-helper",
    instructions="Use `git_summary` to quickly inspect the repository branch, status, and recent commits.",
)


@git_helper_toolset.tool
def git_summary(ctx: RunContext[WorkspaceDeps], recent_commits: int = 5) -> str:
    """Return current git branch, short status, and recent commits for the workspace.

    Args:
        recent_commits: Number of recent commits to show (1 to 20, default: 5).
    """
    cwd = str(ctx.deps.workspace_root)
    clamped = max(1, min(recent_commits, 20))
    branch = _run_git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    status = _run_git(cwd, "status", "--short") or "(clean)"
    log = _run_git(cwd, "log", f"-n{clamped}", "--oneline")
    return f"Branch: {branch}\nStatus:\n{status}\nRecent commits:\n{log}"


@dataclass
class GitHelperCapability(AbstractCapability[WorkspaceDeps]):
    """Capability provided by the `git-helper` plugin."""

    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return git_helper_toolset


def create_capability() -> AbstractCapability[WorkspaceDeps]:
    """Plugin entrypoint returning an `AbstractCapability[WorkspaceDeps]`."""
    return GitHelperCapability()
