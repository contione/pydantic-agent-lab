"""Official Pydantic AI Pax + Harness TUI integration (Code-Puppy-style thin wrapper).

Delegates coding tools (`Coder`), repository rules (`RepoContext`), Agent Skills (`Skills`),
sub-agents, compaction, persistence, diffs, hooks, MCP, and interactive `/permissions`
directly to Pax's built-in Harness plugins while preserving Contione's branding,
`ModelFactory`, and custom plugins.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from dotenv import load_dotenv
from pydantic_ai import Agent
from pydantic_ai_harness.report_tool_errors import ReportToolErrors

from agent_lab import __version__
from agent_lab.capabilities import (
    ContioneWorkspaceCapability,
    WorkspaceContextCapability,
    default_skill_directories,
)
from agent_lab.config import load_config
from agent_lab.deps import ApprovalHandler, PermissionMode, WorkspaceDeps
from agent_lab.model_factory import ModelFactory
from agent_lab.plugins import PluginManager

if TYPE_CHECKING:
    from pydantic_ai.models import Model
    from rich.console import Console

PAX_INSTRUCTIONS = (
    "You are Contione, a senior software engineering coding agent built on pydantic-ai "
    "and pydantic-ai-harness.\n"
    "- Ground every answer in verified workspace facts: inspect files, symbols, and call chains "
    "with tools before making claims or edits; never guess file contents.\n"
    "- Diagnose root causes thoroughly before editing, then make minimal, idiomatic changes.\n"
    "- After modifying code, run relevant tests or linters via `shell` to verify the fix "
    "before reporting completion; if a check fails, investigate and iterate until resolved.\n"
    "- Keep final responses concise, factual, and directly actionable."
)

PAX_BUILTIN_PLUGINS: tuple[str, ...] = (
    "coder",
    "repo_context",
    "ask_user",
    "compaction",
    "detect_loops",
    "persistence",
    "diffs",
    "hooks",
    "mcp",
    "terminal_status",
    "notifications",
    "workspace",
)


def build_pax_agent(
    *,
    model_spec: str | None = None,
    base_url: str | None = None,
    api_key_env: str | None = None,
    reasoning_effort: str | None = None,
    workspace: Path | None = None,
    permission: PermissionMode = "ask",
    config_path: Path | None = None,
    approval_handler: ApprovalHandler | None = None,
    model_override: Model | str | None = None,
) -> tuple[Agent[WorkspaceDeps, str], WorkspaceDeps]:
    """Build the thin Contione Agent + WorkspaceDeps for Pax TUI (Harness plugins attach in Pax)."""
    load_dotenv()
    workspace_root = (workspace or Path.cwd()).resolve()
    cfg = load_config(config_path=config_path, cwd=workspace_root)
    resolved_model: Model | str
    resolved_settings = None
    if model_override is not None:
        resolved_model = model_override
    else:
        resolved = ModelFactory(cfg).create(
            model_spec,
            base_url=base_url,
            api_key_env=api_key_env,
            reasoning_effort=reasoning_effort,
        )
        resolved_model = resolved.model
        resolved_settings = resolved.model_settings

    deps = WorkspaceDeps(
        workspace_root=workspace_root,
        permission_mode=permission,
        config=cfg,
        approval_handler=approval_handler,
    )
    plugin_caps = PluginManager(workspace_root).active_capabilities()
    agent = Agent(
        model=resolved_model,
        model_settings=resolved_settings,
        deps_type=WorkspaceDeps,
        instructions=PAX_INSTRUCTIONS,
        capabilities=[
            ContioneWorkspaceCapability(),
            WorkspaceContextCapability(),
            ReportToolErrors[WorkspaceDeps](),
            *plugin_caps,
        ],
        retries=5,
        name="contione",
    )
    return agent, deps


def build_agent() -> tuple[Agent[WorkspaceDeps, str], WorkspaceDeps]:
    """Zero-argument factory for ``pax --agent agent_lab.pax_entry:build_agent``."""
    return build_pax_agent()


def print_contione_banner(console: Console) -> None:
    """Render the Contione `ansi_shadow` gradient banner matching Pax's visual theme."""
    from pydantic_ai_pax.ui.rendering import theme
    from pyfiglet import Figlet
    from rich.text import Text

    banner = Figlet(font="ansi_shadow", width=200).renderText("Contione")
    lines = banner.splitlines()
    with theme.branded():
        if console.width < max((len(line) for line in lines), default=0):
            console.print(f"Contione v{__version__}", style=theme.LOGO)
            return
        for index, line in enumerate(lines):
            console.print(Text(line, style=theme.BANNER[min(index // 2, 2)]))
        console.print(f"[dim]contione v{__version__}[/dim]")


def _apply_contione_branding() -> None:
    """Swap Pax's startup & /clear ASCII banner to Contione."""
    from pydantic_ai_pax.ui.rendering import branding, welcome

    branding.print_banner = print_contione_banner
    welcome.print_banner = print_contione_banner


_WIN_MOUNT_PATCHED_FN: Any = None


def _patch_windows_speculative_mount() -> None:
    """Guard Pax 1.0.0's `speculative_mode._workspace_mount` against Windows drive paths.

    `pydantic-monty`'s `MountDir(virtual_path=...)` requires a POSIX-style path starting with `/`,
    which raises `TypeError` when `workspace.working_dir()` returns a Windows path (`C:\\...`).
    """
    global _WIN_MOUNT_PATCHED_FN
    if sys.platform != "win32":
        return
    from pydantic_ai_pax.runtime import speculative_mode

    current = getattr(speculative_mode, "_workspace_mount", None)
    if current is None or current is _WIN_MOUNT_PATCHED_FN:
        return

    async def _safe_workspace_mount(workspace: Any, mode: Any) -> Any:
        try:
            return await current(workspace, mode)
        except TypeError as exc:
            if "virtual path must be absolute" in str(exc):
                return None
            raise

    _WIN_MOUNT_PATCHED_FN = _safe_workspace_mount
    speculative_mode._workspace_mount = _safe_workspace_mount


def launch_pax_tui(
    agent: Agent[WorkspaceDeps, str],
    *,
    deps: WorkspaceDeps,
    resume: str | None = None,
    console: Console | None = None,
) -> None:
    """Launch the official Pydantic AI Pax streaming TUI with Harness built-in plugins."""
    from pydantic_ai_pax import DEFAULT_PLUGINS
    from pydantic_ai_pax import chat as pax_chat

    _apply_contione_branding()
    _patch_windows_speculative_mount()

    skill_folders = list(default_skill_directories())
    configured_plugins = tuple(
        plugin.model_copy(
            update={
                "settings": {
                    **plugin.settings,
                    "unrestricted_filesystem": False,
                    "skill_folders": skill_folders,
                }
            }
        )
        if plugin.id == "coder"
        else plugin
        for plugin in DEFAULT_PLUGINS
    )

    asyncio.run(
        pax_chat(
            agent,
            deps=deps,
            builtin_plugins=configured_plugins,
            load_plugins=True,
            only_plugins=PAX_BUILTIN_PLUGINS,
            resume=resume,
            console=console,
            agent_folder=deps.workspace_root,
        )
    )
