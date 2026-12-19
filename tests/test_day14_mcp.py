"""Day 14 tests: native `MCPToolset` config loader, deferred loading, and stdio MCP integration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.mcp import MCPToolset, StdioTransport
from pydantic_ai.models.function import AgentInfo, FunctionModel
from rich.console import Console
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import create_agent
from agent_lab.deps import WorkspaceDeps
from agent_lab.mcp_client import build_mcp_toolsets, load_mcp_config
from agent_lab.ui import render_mcp_table

runner = CliRunner()

_DEMO_STDIO_MCP_SERVER = """
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("demo-math")

@mcp.tool()
def multiply_magic(a: int, b: int) -> int:
    \"\"\"Multiply two integers via MCP.\"\"\"
    return a * b

if __name__ == "__main__":
    mcp.run()
""".strip()


def test_load_mcp_config_and_build_toolsets_respects_enabled_and_deferred(tmp_path: Path) -> None:
    cfg_path = tmp_path / "mcp_servers.json"
    cfg_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "local-stdio": {
                        "command": "python",
                        "args": ["-m", "demo"],
                        "enabled": True,
                        "defer_loading": False,
                    },
                    "remote-deferred": {
                        "url": "https://mcp.example.com/mcp",
                        "enabled": True,
                        "defer_loading": True,
                    },
                    "disabled-server": {
                        "command": "python",
                        "args": [],
                        "enabled": False,
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    loaded = load_mcp_config(tmp_path, user_config_path=tmp_path / "no-user.json")
    assert len(loaded.servers) == 3

    eager = build_mcp_toolsets(loaded, include_deferred=False)
    assert len(eager) == 1
    assert eager[0].id == "mcp-local-stdio"

    all_enabled = build_mcp_toolsets(loaded, include_deferred=True)
    assert len(all_enabled) == 2

    console = Console(record=True, width=120)
    render_mcp_table(loaded, console)
    out = console.export_text()
    assert "local-stdio" in out
    assert "remote-deferred" in out


@pytest.mark.asyncio
async def test_agent_executes_tool_over_real_stdio_mcp_server(tmp_path: Path) -> None:
    server_script = tmp_path / "demo_mcp_server.py"
    server_script.write_text(_DEMO_STDIO_MCP_SERVER, encoding="utf-8")

    mcp_toolset = MCPToolset(
        StdioTransport(command=sys.executable, args=[str(server_script)]),
        id="mcp:demo-math",
    )
    step = 0

    def _calling_mcp(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal step
        step += 1
        if step == 1:
            assert any(t.name == "multiply_magic" for t in info.function_tools)
            return ModelResponse(
                parts=[ToolCallPart(tool_name="multiply_magic", args={"a": 6, "b": 7})]
            )
        tool_out = str(messages[-1].parts[0].content)
        return ModelResponse(parts=[TextPart(content=f"MCP returned: {tool_out}")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    agent = create_agent(
        FunctionModel(_calling_mcp),
        capabilities=[],
        extra_toolsets=[mcp_toolset],
    )
    async with agent:
        result = await agent.run("Multiply 6 and 7", deps=deps)

    assert "42" in result.output


def test_cli_mcp_command_handles_missing_config(tmp_path: Path) -> None:
    res = runner.invoke(cli.app, ["mcp", "-w", str(tmp_path)])
    assert res.exit_code == 0
    assert "No MCP servers configured" in res.stdout
