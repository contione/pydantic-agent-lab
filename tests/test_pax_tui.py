"""Tests for official Pydantic AI Pax TUI integration and BYOA entrypoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import Agent, ApprovalRequired, RunContext
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage
from typer.testing import CliRunner

from agent_lab import cli, pax_entry
from agent_lab.deps import WorkspaceDeps
from agent_lab.tools.shell import run_shell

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


@pytest.mark.asyncio
async def test_pax_approval_handler_defers_and_skips_when_approved(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from agent_lab.tools.edit import write_file
    from agent_lab.tools.shell import _sanitized_shell_env

    monkeypatch.setattr(pax_entry, "_pax_permission_mode", lambda _fallback="ask": "ask")
    _, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        permission="ask",
        model_override=TestModel(call_tools=[]),
    )
    assert deps.approval_handler is pax_entry.pax_approval_handler

    ctx_unapproved = RunContext(
        deps=deps,
        model=TestModel(call_tools=[]),
        usage=RunUsage(),
        tool_call_approved=False,
    )
    with pytest.raises(ApprovalRequired):
        await run_shell(ctx_unapproved, "echo hi | findstr hi")

    # Switching Pax `/permissions read-only` blocks write_file immediately
    monkeypatch.setattr(pax_entry, "_pax_permission_mode", lambda _fallback="ask": "read-only")
    ro_out = write_file(ctx_unapproved, "blocked.txt", "nope")
    assert "read-only" in ro_out
    assert not (tmp_path / "blocked.txt").exists()

    # Switching Pax `/permissions full` immediately allows execution without re-prompting
    monkeypatch.setattr(pax_entry, "_pax_permission_mode", lambda _fallback="ask": "full")
    full_out = await run_shell(ctx_unapproved, "echo full_access_ok")
    assert "exit_code=0" in full_out
    assert "full_access_ok" in full_out

    monkeypatch.setattr(pax_entry, "_pax_permission_mode", lambda _fallback="ask": "ask")
    ctx_approved = RunContext(
        deps=deps,
        model=TestModel(call_tools=[]),
        usage=RunUsage(),
        tool_call_approved=True,
    )
    out = await run_shell(ctx_approved, "echo approved_ok")
    assert "exit_code=0" in out
    assert "approved_ok" in out

    # Shell env strips LLM API keys
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret-test")
    monkeypatch.setenv("CUSTOM_SAFE_VAR", "ok")
    env = _sanitized_shell_env()
    assert "DEEPSEEK_API_KEY" not in env
    assert env["CUSTOM_SAFE_VAR"] == "ok"


def test_print_contione_banner_renders_ascii_and_narrow_fallback() -> None:
    from rich.console import Console

    wide = Console(record=True, width=120)
    pax_entry.print_contione_banner(wide)
    wide_text = wide.export_text()
    assert "██████" in wide_text

    narrow = Console(record=True, width=20)
    pax_entry.print_contione_banner(narrow)
    assert "Contione" in narrow.export_text()
