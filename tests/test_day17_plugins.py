"""Day 17 tests: dynamic plugin discovery, toggle persistence, and git-helper plugin."""

from __future__ import annotations

from pathlib import Path

from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import ask_once
from agent_lab.deps import WorkspaceDeps
from agent_lab.plugins import PluginManager

runner = CliRunner()

_DYNAMIC_PLUGIN_SRC = """
from dataclasses import dataclass
from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset
from agent_lab.deps import WorkspaceDeps

PLUGIN_NAME = "hello-ext"
PLUGIN_DESCRIPTION = "Dynamic test plugin."

_ts: FunctionToolset[WorkspaceDeps] = FunctionToolset(id="plugin-hello-ext")

@_ts.tool
def plugin_ping(ctx: RunContext[WorkspaceDeps]) -> str:
    return "PONG-FROM-DYNAMIC-PLUGIN"

@dataclass
class _Cap(AbstractCapability[WorkspaceDeps]):
    def get_toolset(self) -> AbstractToolset[WorkspaceDeps]:
        return _ts

def create_capability() -> AbstractCapability[WorkspaceDeps]:
    return _Cap()
""".strip()


def test_dynamic_plugin_discovery_enable_disable_and_execution(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "user_plugins"
    plugin_dir.mkdir()
    (plugin_dir / "hello_ext.py").write_text(_DYNAMIC_PLUGIN_SRC, encoding="utf-8")
    state_file = tmp_path / "plugins_state.json"

    manager = PluginManager(
        tmp_path,
        user_plugins_dir=plugin_dir,
        state_path=state_file,
    )
    discovered = manager.discover()
    assert "git-helper" in discovered
    assert "hello-ext" in discovered
    assert discovered["hello-ext"].enabled is True

    # Execute dynamically loaded plugin tool through the main agent
    step = 0

    def calling_plugin(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal step
        step += 1
        if step == 1:
            assert any(t.name == "plugin_ping" for t in info.function_tools)
            return ModelResponse(parts=[ToolCallPart(tool_name="plugin_ping", args={})])
        return ModelResponse(parts=[TextPart(content=str(messages[-1].parts[0].content))])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    res = ask_once(
        "Call plugin_ping",
        model=FunctionModel(calling_plugin),
        deps=deps,
        extra_capabilities=manager.active_capabilities(),
    )
    assert "PONG-FROM-DYNAMIC-PLUGIN" in res.output

    # Disable plugin and verify it is excluded from active_capabilities
    manager.set_enabled("hello-ext", enabled=False)
    assert manager.discover()["hello-ext"].enabled is False
    assert all(
        type(c).__name__ != "_Cap" for c in manager.active_capabilities()
    )


def test_cli_plugins_command_lists_builtin_git_helper() -> None:
    res = runner.invoke(cli.app, ["plugins"])
    assert res.exit_code == 0
    assert "git-helper" in res.stdout
