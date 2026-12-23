"""Official `pydantic-ai-harness` capability stack for Contione.

Replaces hand-rolled filesystem, edit, shell, rules, skills, subagents, and compaction
modules with the maintained `pydantic-ai-harness` primitives (`Coder`, `Skills`,
`Permissions`, `ReportToolErrors`) backed by a workspace-bounded, API-key-sanitized
`LocalWorkspace` / `WindowsWorkspace`.

Heavy harness submodules are imported lazily inside `default_capabilities()` and
`ContioneWorkspaceCapability.get_workspace()` so CLI commands and Pax TUI startup stay fast.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_ai.capabilities import AbstractCapability

if TYPE_CHECKING:
    from pydantic_ai import RunContext
    from pydantic_ai.agent import AgentInstructions
    from pydantic_ai.workspaces import WorkspaceBackend, WorkspaceRef
    from pydantic_ai_harness.permissions import PermissionMode as HarnessPermissionMode

from agent_lab.deps import WorkspaceDeps

_SENSITIVE_ENV_SUFFIXES: tuple[str, ...] = (
    "_API_KEY",
    "_SECRET_KEY",
    "_ACCESS_TOKEN",
    "_AUTH_TOKEN",
    "_PRIVATE_KEY",
)
_SENSITIVE_ENV_NAMES: frozenset[str] = frozenset(
    {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
        "MOONSHOT_API_KEY",
        "LOGFIRE_TOKEN",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
    }
)


def safe_command_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of the environment with LLM/cloud API keys stripped."""
    source = os.environ if base_env is None else base_env
    cleaned: dict[str, str] = {}
    for key, value in source.items():
        upper = key.upper()
        if upper in _SENSITIVE_ENV_NAMES or upper.endswith(_SENSITIVE_ENV_SUFFIXES):
            continue
        cleaned[key] = value
    return cleaned


def _builtin_skills_dir() -> Path | None:
    """Locate bundled skills inside wheel (`agent_lab/_builtin/skills`) or repo (`skills/`)."""
    pkg_dir = Path(__file__).resolve().parent
    for candidate in (pkg_dir / "_builtin" / "skills", pkg_dir.parent.parent / "skills"):
        if candidate.is_dir():
            return candidate
    return None


def default_skill_directories() -> tuple[str, ...]:
    """Return ordered Agent Skills directories (project -> user -> bundled)."""
    dirs: list[str] = [
        ".agents/skills",
        ".claude/skills",
        "skills",
        str((Path.home() / ".contione" / "skills").expanduser()),
        str((Path.home() / ".agents" / "skills").expanduser()),
    ]
    builtin = _builtin_skills_dir()
    if builtin is not None:
        dirs.append(str(builtin))
    return tuple(dirs)


@dataclass
class ContioneWorkspaceCapability(AbstractCapability[WorkspaceDeps]):
    """Bind `ctx.deps.workspace_root` as the run's sandboxed workspace with sanitized env."""

    def get_workspace(
        self,
        ctx: RunContext[WorkspaceDeps],
        *,
        ref: WorkspaceRef | None,
    ) -> WorkspaceBackend | None:
        read_only = ctx.deps.effective_permission_mode == "read-only"
        env = safe_command_env()
        if sys.platform == "win32":
            from pydantic_ai.capabilities.windows_workspace import WindowsWorkspace

            workspace = WindowsWorkspace[WorkspaceDeps](
                ctx.deps.workspace_root,
                id=None,
                read_only=read_only,
                env=env,
            )
        else:
            from pydantic_ai.capabilities.local_workspace import LocalWorkspace

            workspace = LocalWorkspace[WorkspaceDeps](
                ctx.deps.workspace_root,
                id=None,
                read_only=read_only,
                env=env,
            )
        return workspace.get_workspace(ctx, ref=ref)


@dataclass
class WorkspaceContextCapability(AbstractCapability[WorkspaceDeps]):
    """Inject lightweight runtime metadata and optional extra instructions."""

    def get_instructions(self) -> AgentInstructions[WorkspaceDeps]:
        def _instructions(ctx: RunContext[WorkspaceDeps]) -> str:
            parts = [ctx.deps.context_summary()]
            if ctx.deps.extra_instructions.strip():
                parts.append(ctx.deps.extra_instructions.strip())
            return "\n\n".join(parts)

        return _instructions


def _resolve_harness_permission_mode(ctx: RunContext[WorkspaceDeps]) -> HarnessPermissionMode:
    """Map Contione's `PermissionMode` (`read-only`/`ask`/`full`) to Harness `Permissions`."""
    mode = ctx.deps.effective_permission_mode
    if mode == "full":
        return "full"
    return "read-only"


def default_capabilities(
    *,
    sub_agents: bool = True,
    include_permissions: bool = True,
) -> list[AbstractCapability[WorkspaceDeps]]:
    """Return the official `pydantic-ai-harness` capability stack for Contione."""
    from pydantic_ai_harness.coder import Coder
    from pydantic_ai_harness.permissions import Permissions
    from pydantic_ai_harness.report_tool_errors import ReportToolErrors
    from pydantic_ai_harness.skills import Skills

    caps: list[AbstractCapability[WorkspaceDeps]] = [
        ContioneWorkspaceCapability(),
        WorkspaceContextCapability(),
        Coder[WorkspaceDeps](
            sub_agents=sub_agents,
            repo_context=True,
            skills=False,
        ),
        Skills[WorkspaceDeps](
            directories=default_skill_directories(),
            missing_directories="skip",
            duplicate_names="keep_first",
            unknown_names="skip",
        ),
    ]
    if include_permissions:
        caps.append(Permissions[WorkspaceDeps](mode=_resolve_harness_permission_mode))
    caps.append(ReportToolErrors[WorkspaceDeps]())
    return caps
