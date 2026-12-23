"""Tests for official Pydantic AI Pax + Harness TUI integration and BYOA entrypoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli, pax_entry
from agent_lab.deps import WorkspaceDeps

runner = CliRunner()


def test_build_pax_agent_returns_thin_agent_and_workspace_deps(tmp_path: Path) -> None:
    agent, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        permission="read-only",
        model_override=TestModel(call_tools=[]),
    )
    assert isinstance(agent, Agent)
    assert isinstance(deps, WorkspaceDeps)
    assert deps.workspace_root == tmp_path.resolve()
    assert deps.permission_mode == "read-only"


@pytest.mark.asyncio
async def test_pax_agent_supplies_workspace_for_runtime_coder_plugin(tmp_path: Path) -> None:
    from pydantic_ai_harness.coder import Coder

    (tmp_path / "demo.txt").write_text("hello pax", encoding="utf-8")
    agent, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        permission="ask",
        model_override=TestModel(call_tools=["list_files"]),
    )
    result = await agent.run("list files", deps=deps, capabilities=[Coder(sub_agents=False)])
    assert "demo.txt" in result.output


def test_launch_pax_tui_enables_official_harness_plugins(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    captured: dict[str, Any] = {}

    async def fake_pax_chat(agent: Any, **kwargs: Any) -> None:
        captured["agent"] = agent
        captured.update(kwargs)

    import pydantic_ai_pax

    monkeypatch.setattr(pydantic_ai_pax, "chat", fake_pax_chat)

    agent, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        model_override=TestModel(call_tools=[]),
    )
    pax_entry.launch_pax_tui(agent, deps=deps, resume="abc-123")

    assert captured["agent"] is agent
    assert captured["deps"] is deps
    assert captured["load_plugins"] is True
    assert captured["only_plugins"] == pax_entry.PAX_BUILTIN_PLUGINS
    assert "coder" in captured["only_plugins"]
    assert "repo_context" in captured["only_plugins"]
    assert "compaction" in captured["only_plugins"]
    assert "persistence" in captured["only_plugins"]
    assert captured["resume"] == "abc-123"
    assert captured["agent_folder"] == tmp_path.resolve()

    coder_plugin = next(p for p in captured["builtin_plugins"] if p.id == "coder")
    assert coder_plugin.settings["unrestricted_filesystem"] is False
    assert isinstance(coder_plugin.settings["skill_folders"], list)


def test_cli_chat_routes_to_launch_pax_tui(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    called: dict[str, Any] = {}

    real_build_pax_agent = pax_entry.build_pax_agent

    def fake_build_pax_agent(**kwargs: Any) -> tuple[Agent[WorkspaceDeps, str], WorkspaceDeps]:
        return real_build_pax_agent(
            workspace=tmp_path,
            permission=kwargs.get("permission", "ask"),
            model_override=TestModel(call_tools=[]),
        )

    def fake_launch_pax_tui(agent: Any, **kwargs: Any) -> None:
        called["agent"] = agent
        called.update(kwargs)

    monkeypatch.setattr(pax_entry, "build_pax_agent", fake_build_pax_agent)
    monkeypatch.setattr(pax_entry, "launch_pax_tui", fake_launch_pax_tui)

    res = runner.invoke(cli.app, ["chat", "-w", str(tmp_path)])
    assert res.exit_code == 0
    assert isinstance(called["agent"], Agent)
    assert called["deps"].workspace_root == tmp_path.resolve()


def test_print_contione_banner_renders_ascii_and_narrow_fallback() -> None:
    from rich.console import Console

    wide = Console(record=True, width=120)
    pax_entry.print_contione_banner(wide)
    wide_text = wide.export_text()
    assert "██████" in wide_text

    narrow = Console(record=True, width=20)
    pax_entry.print_contione_banner(narrow)
    assert "Contione" in narrow.export_text()


def test_pax_builtin_plugins_exist_in_default_plugins() -> None:
    from pydantic_ai_pax import DEFAULT_PLUGINS

    default_ids = {plugin.id for plugin in DEFAULT_PLUGINS}
    missing = [pid for pid in pax_entry.PAX_BUILTIN_PLUGINS if pid not in default_ids]
    assert missing == [], f"Unknown Pax plugin IDs: {missing}"


@pytest.mark.asyncio
async def test_windows_speculative_mount_guard_handles_windows_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic_ai_pax.runtime import speculative_mode

    async def fake_mount(_workspace: Any, _mode: Any) -> Any:
        raise TypeError("virtual path must be absolute, got: 'C:\\demo'")

    monkeypatch.setattr(pax_entry.sys, "platform", "win32")
    monkeypatch.setattr(speculative_mode, "_workspace_mount", fake_mount)

    pax_entry._patch_windows_speculative_mount()
    # Calling twice should be idempotent.
    pax_entry._patch_windows_speculative_mount()

    result = await speculative_mode._workspace_mount(object(), "read-only")
    assert result is None
