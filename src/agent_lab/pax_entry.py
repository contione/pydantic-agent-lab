"""Official Pydantic AI Pax TUI integration and BYOA entrypoint for mini-pup.

Supports both:
1. Direct launch from ``mini-pup chat`` (default interactive TUI via ``pydantic_ai_pax.chat``).
2. Official Pax BYOA CLI: ``uv run pax --agent agent_lab.pax_entry:build_agent`` (and ``--web``).
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from dotenv import load_dotenv
from pydantic_ai import Agent, ApprovalRequired
from rich.console import Console

from agent_lab import __version__
from agent_lab.agent import create_agent
from agent_lab.config import load_config
from agent_lab.deps import ApprovalHandler, PermissionMode, WorkspaceDeps
from agent_lab.mcp_client import build_mcp_toolsets, load_mcp_config
from agent_lab.model_factory import ModelFactory
from agent_lab.plugins import PluginManager

if TYPE_CHECKING:
    from pydantic_ai.models import Model

PAX_UI_PLUGINS: tuple[str, ...] = (
    "ask_user",
    "compaction",
    "detect_loops",
    "persistence",
    "diffs",
    "terminal_status",
)


def _pax_permission_mode(fallback: PermissionMode = "ask") -> PermissionMode:
    """Map Pax's live `/permissions` setting (`read-only`/`auto`/`full`) to `PermissionMode`."""
    try:
        from pydantic_ai_pax.config.settings_store import SettingsStore

        raw = SettingsStore().load().permissions
    except (ImportError, OSError, RuntimeError, ValueError, sqlite3.Error):
        return fallback
    if raw == "full":
        return "full"
    if raw == "read-only":
        return "read-only"
    return "ask"


def _pax_is_full_access() -> bool:
    """Return True when Pax's active `/permissions` setting is `full`."""
    return _pax_permission_mode() == "full"


def pax_approval_handler(action: str, detail: str) -> bool:
    """Honor Pax `/permissions full`, otherwise defer to Pax's interactive approval picker."""
    if _pax_is_full_access():
        return True
    try:
        from pydantic_ai_pax.runtime.permissions import require_tool_approval

        raise require_tool_approval(f"{action}: {detail}")
    except ImportError:
        raise ApprovalRequired(metadata={"action": action, "detail": detail}) from None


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
    """Build the full Contione Agent + WorkspaceDeps tuple for Pax TUI."""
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

    initial_pax = _pax_permission_mode(permission)
    pax_overridden = False

    def _resolve_permission() -> PermissionMode:
        nonlocal pax_overridden
        live = _pax_permission_mode(permission)
        if live != initial_pax:
            pax_overridden = True
        if pax_overridden or permission == "ask":
            return live
        return permission

    deps = WorkspaceDeps(
        workspace_root=workspace_root,
        permission_mode=permission,
        config=cfg,
        approval_handler=approval_handler or pax_approval_handler,
        permission_resolver=_resolve_permission,
    )
    plugin_caps = PluginManager(workspace_root).active_capabilities()
    mcp_toolsets = build_mcp_toolsets(
        load_mcp_config(workspace_root),
        cwd=workspace_root,
        allow_project_stdio=(deps.effective_permission_mode != "read-only"),
    )
    agent = create_agent(
        model=resolved_model,
        model_settings=resolved_settings,
        extra_capabilities=plugin_caps,
        extra_toolsets=mcp_toolsets,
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


def launch_pax_tui(
    agent: Agent[WorkspaceDeps, str],
    *,
    deps: WorkspaceDeps,
    resume: str | None = None,
    console: Console | None = None,
) -> None:
    """Launch the official Pydantic AI Pax streaming terminal UI branded as Contione."""
    from pydantic_ai_pax import DEFAULT_PLUGINS
    from pydantic_ai_pax import chat as pax_chat

    _apply_contione_branding()

    asyncio.run(
        pax_chat(
            agent,
            deps=deps,
            builtin_plugins=DEFAULT_PLUGINS,
            load_plugins=True,
            only_plugins=PAX_UI_PLUGINS,
            resume=resume,
            console=console,
            agent_folder=deps.workspace_root,
        )
    )
