"""Day 9 tests: SQLite session persistence (`config.db`), `/sessions`, and `/resume`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic_ai import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage
from rich.console import Console
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import ask_stream
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command
from agent_lab.storage import SessionStore

runner = CliRunner()


def test_session_store_roundtrips_messages_including_tool_parts(tmp_path: Path) -> None:
    store = SessionStore(db_path=tmp_path / "config.db")
    messages: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart(content="List files")]),
        ModelResponse(parts=[ToolCallPart(tool_name="list_dir", args={"path": "."})]),
        ModelRequest(
            parts=[ToolReturnPart(tool_name="list_dir", content="src/", tool_call_id="call_1")]
        ),
        ModelResponse(parts=[TextPart(content="Found src/")]),
    ]

    store.save_session(
        session_id="abcd1234",
        title="List files",
        model_spec="deepseek:deepseek-v4-flash",
        workspace_root=tmp_path,
        messages=messages,
        turn_count=1,
        usage=RunUsage(requests=2, input_tokens=100, output_tokens=20),
        estimated_cost_usd=Decimal("0.000123"),
    )

    # Exact and prefix load both work
    loaded = store.load_session("abcd")
    assert loaded is not None
    assert loaded.id == "abcd1234"
    assert loaded.turn_count == 1
    assert loaded.usage.total_tokens == 120
    assert loaded.estimated_cost_usd == Decimal("0.000123")
    assert len(loaded.messages) == 4

    listed = store.list_sessions()
    assert len(listed) == 1
    assert listed[0].id == "abcd1234"

    assert store.delete_session("abcd1234") is True
    assert store.load_session("abcd1234") is None


@pytest.mark.asyncio
async def test_repl_auto_saves_and_resumes_across_fresh_session(tmp_path: Path) -> None:
    store = SessionStore(db_path=tmp_path / "config.db")
    seen_history_lengths: list[int] = []

    async def _stream_reply(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        seen_history_lengths.append(len(messages))
        yield f"Seen {len(messages)} messages"

    model = FunctionModel(stream_function=_stream_reply)
    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=model,
    )

    # Session 1: run a turn -> auto-saved to SQLite
    session1 = ChatSession(
        resolved=resolved,
        deps=deps,
        factory=ModelFactory(cfg),
        session_id="sess0001",
        store=store,
    )
    turn1 = await ask_stream(
        "Remember secret red-hare-99",
        model=model,
        deps=deps,
        message_history=session1.history,
    )
    session1.record_turn(turn1, user_prompt="Remember secret red-hare-99")
    assert seen_history_lengths == [1]

    # Simulate terminal restart: brand-new Session 2 with empty history
    session2 = ChatSession(
        resolved=resolved,
        deps=deps,
        factory=ModelFactory(cfg),
        session_id="sess0002",
        store=store,
    )
    console = Console(record=True)
    assert handle_slash_command("/sessions", session2, console) is True
    assert "sess0001" in console.export_text()

    assert handle_slash_command("/resume sess0001", session2, console) is True
    assert session2.session_id == "sess0001"
    assert len(session2.history) == 2

    # Turn 2 in resumed session sees full prior history
    turn2 = await ask_stream(
        "What was the secret?",
        model=model,
        deps=deps,
        message_history=session2.history,
    )
    session2.record_turn(turn2, user_prompt="What was the secret?")
    assert seen_history_lengths == [1, 3]
    assert session2.turn_count == 2


def test_cli_sessions_and_chat_resume_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "config.db"
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(call_tools=[], custom_output_text="Saved reply"),
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    # 1. Run chat to create & persist a session
    r1 = runner.invoke(cli.app, ["chat", "--db", str(db_file)], input="First topic\n/exit\n")
    assert r1.exit_code == 0

    # 2. List persisted sessions via `mini-pup sessions`
    r2 = runner.invoke(cli.app, ["sessions", "--db", str(db_file)])
    assert r2.exit_code == 0
    assert "First topic" in r2.stdout

    # 3. Resume via `--resume <id>`
    store = SessionStore(db_path=db_file)
    saved_id = store.list_sessions()[0].id
    r3 = runner.invoke(
        cli.app,
        ["chat", "--db", str(db_file), "--resume", saved_id],
        input="/cost\n/exit\n",
    )
    assert r3.exit_code == 0
    assert saved_id in r3.stdout
    assert "resumed: 1 turns" in r3.stdout
