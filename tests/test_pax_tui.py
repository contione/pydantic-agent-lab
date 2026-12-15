"""Tests for official Pydantic AI Pax TUI integration and BYOA entrypoint."""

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


def test_build_pax_agent_returns_agent_and_workspace_deps(tmp_path: Path) -> None:
    agent, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        permission="read-only",
        model_override=TestModel(call_tools=[]),
    )
    assert isinstance(agent, Agent)
    assert isinstance(deps, WorkspaceDeps)
    assert deps.workspace_root == tmp_path.resolve()
    assert deps.permission_mode == "read-only"


def test_launch_pax_tui_delegates_to_pydantic_ai_pax_chat(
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
    assert captured["only_plugins"] == pax_entry.PAX_UI_PLUGINS
    assert captured["resume"] == "abc-123"
    assert captured["agent_folder"] == tmp_path.resolve()


def test_cli_chat_ui_pax_routes_to_launch_pax_tui(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    called: dict[str, Any] = {}

    def fake_build_pax_agent(**kwargs: Any) -> tuple[Agent[WorkspaceDeps, str], WorkspaceDeps]:
        return pax_entry.build_pax_agent(
            workspace=tmp_path,
            permission=kwargs.get("permission", "ask"),
            model_override=TestModel(call_tools=[]),
        )

    def fake_launch_pax_tui(agent: Any, **kwargs: Any) -> None:
        called["agent"] = agent
        called.update(kwargs)

    monkeypatch.setattr(cli, "build_pax_agent", fake_build_pax_agent)
    monkeypatch.setattr(cli, "launch_pax_tui", fake_launch_pax_tui)

    res = runner.invoke(cli.app, ["chat", "--ui", "pax", "-w", str(tmp_path)])
    assert res.exit_code == 0
    assert isinstance(called["agent"], Agent)
    assert called["deps"].workspace_root == tmp_path.resolve()


def test_cli_chat_rejects_invalid_ui_mode() -> None:
    res = runner.invoke(cli.app, ["chat", "--ui", "unknown"])
    assert res.exit_code == 1
    assert "Invalid UI mode" in res.stdout
