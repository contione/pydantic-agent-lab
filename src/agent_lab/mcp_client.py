"""Day 14: Native `pydantic-ai` MCP client loader (`MCPToolset` + `mcp_servers.json`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from pydantic_ai.toolsets import AbstractToolset

USER_MCP_CONFIG_PATH = Path.home() / ".contione" / "mcp_servers.json"
PROJECT_MCP_FILENAME = "mcp_servers.json"


class MCPServerEntry(BaseModel):
    """Schema for a single MCP server entry in `mcp_servers.json`."""

    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] | None = None
    url: str | None = None
    headers: dict[str, str] | None = None
    enabled: bool = True
    defer_loading: bool = False
    description: str = ""

    @property
    def transport_kind(self) -> str:
        if self.url:
            return "http"
        if self.command:
            return "stdio"
        return "invalid"


@dataclass(frozen=True, slots=True)
class LoadedMCPConfig:
    """Discovered MCP configuration file and parsed server entries."""

    source_path: Path | None
    servers: dict[str, MCPServerEntry]


def discover_mcp_config_path(
    workspace_root: Path,
    *,
    user_config_path: Path | None = None,
) -> Path | None:
    """Locate project `mcp_servers.json` first, falling back to `~/.contione/mcp_servers.json`."""
    project_cfg = workspace_root.expanduser().resolve() / PROJECT_MCP_FILENAME
    if project_cfg.is_file():
        return project_cfg
    resolved_user = USER_MCP_CONFIG_PATH if user_config_path is None else user_config_path
    if resolved_user.is_file():
        return resolved_user
    return None


def load_mcp_config(
    workspace_root: Path,
    *,
    config_path: Path | None = None,
    user_config_path: Path | None = None,
) -> LoadedMCPConfig:
    """Read and validate `mcp_servers.json` (standard `mcpServers` JSON format)."""
    target = config_path or discover_mcp_config_path(
        workspace_root, user_config_path=user_config_path
    )
    if target is None or not target.is_file():
        return LoadedMCPConfig(source_path=None, servers={})

    raw = json.loads(target.read_text(encoding="utf-8"))
    raw_servers = raw.get("mcpServers", raw) if isinstance(raw, dict) else {}
    if not isinstance(raw_servers, dict):
        raise TypeError(f"Invalid MCP config format in '{target}': expected an object.")

    servers: dict[str, MCPServerEntry] = {}
    for name, entry in raw_servers.items():
        if not isinstance(entry, dict):
            raise TypeError(f"Invalid MCP server '{name}' in '{target}': expected a JSON object.")
        servers[name] = MCPServerEntry.model_validate(entry)

    return LoadedMCPConfig(source_path=target, servers=servers)


def build_mcp_toolsets(
    config: LoadedMCPConfig,
    *,
    include_deferred: bool = False,
    cwd: Path | None = None,
    allow_project_stdio: bool = True,
) -> list[AbstractToolset[Any]]:
    """Instantiate native `pydantic_ai.mcp.MCPToolset` objects for enabled servers."""
    is_project_cfg = (
        config.source_path is not None
        and config.source_path.resolve() != USER_MCP_CONFIG_PATH.resolve()
    )
    active_entries: list[tuple[str, MCPServerEntry]] = []
    for name, entry in config.servers.items():
        if not entry.enabled:
            continue
        if entry.defer_loading and not include_deferred:
            continue
        if entry.command and not entry.url and is_project_cfg and not allow_project_stdio:
            continue
        active_entries.append((name, entry))

    if not active_entries:
        return []

    from pydantic_ai.mcp import MCPToolset, StdioTransport, StreamableHttpTransport

    toolsets: list[AbstractToolset[Any]] = []
    for name, entry in active_entries:
        if entry.url:
            transport = StreamableHttpTransport(url=entry.url, headers=entry.headers)
            toolsets.append(MCPToolset(transport, id=f"mcp-{name}"))
        elif entry.command:
            transport = StdioTransport(
                command=entry.command,
                args=entry.args,
                env=entry.env,
                cwd=str(cwd) if cwd is not None else None,
            )
            toolsets.append(MCPToolset(transport, id=f"mcp-{name}"))
        else:
            raise ValueError(
                f"MCP server '{name}' must specify either `command` (stdio) or `url` (HTTP)."
            )
    return toolsets
