"""Day 10 tests: context window monitoring, manual `/compact`, and automatic compaction."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models.test import TestModel
from rich.console import Console

from agent_lab.agent import StreamTurnResult, ask_stream
from agent_lab.compaction import (
    compact_messages,
    compute_context_budget,
    estimate_messages_tokens,
    get_context_window,
)
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command, run_chat_repl
from agent_lab.storage import SessionStore


def _build_long_history(turns: int = 4) -> list[ModelMessage]:
    msgs: list[ModelMessage] = []
    for i in range(1, turns + 1):
        msgs.append(
            ModelRequest(
                parts=[
                    UserPromptPart(
                        content=f"Turn {i}: Please inspect module_{i}.py and explain design details. "
                        + ("context padding words " * 25)
                    )
                ]
            )
        )
        msgs.append(
            ModelResponse(
                parts=[
                    TextPart(
                        content=f"Turn {i} answer: module_{i}.py implements feature {i}. "
                        + ("detailed explanation text " * 25)
                    )
                ]
            )
        )
    return msgs


def test_context_budget_and_progress_bar() -> None:
    window = get_context_window("deepseek-v4-flash")
    assert window >= 32_000

    history = _build_long_history(3)
    tokens = estimate_messages_tokens(history)
    assert tokens > 200

    budget = compute_context_budget(
        history,
        model_id="deepseek-v4-flash",
        threshold=0.80,
        context_window_override=tokens,  # 100% full
    )
    assert budget.should_compact is True
    bar = budget.format_bar(width=10)
    assert "100.0%" in bar
    assert "██████████" in bar


@pytest.mark.asyncio
async def test_compact_messages_shrinks_tokens_and_preserves_recent_turns() -> None:
    history = _build_long_history(4)  # 8 messages
    model = TestModel(
        call_tools=[],
        custom_output_text="- Inspected modules 1..3.\n- Secret: Keep strict types.",
    )

    outcome = await compact_messages(history, model=model, keep_recent=2)
    assert outcome.before_messages == 8
    assert outcome.after_messages == 3  # 1 summary + 2 most recent messages
    assert outcome.after_tokens < outcome.before_tokens
    assert outcome.saved_tokens > 0
    assert "Keep strict types" in str(outcome.messages[0].parts[0].content)
    # Most recent turn preserved verbatim
    assert "Turn 4 answer" in str(outcome.messages[-1].parts[0].content)


def test_slash_context_and_compact_commands_persist_compacted_history(tmp_path: Path) -> None:
    store = SessionStore(db_path=tmp_path / "config.db")
    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    model = TestModel(call_tools=[], custom_output_text="- Compacted working summary.")
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=model,
        ),
        deps=deps,
        factory=ModelFactory(cfg),
        session_id="cmp00001",
        store=store,
        history=_build_long_history(4),
        turn_count=4,
    )
    console = Console(record=True)

    assert handle_slash_command("/context", session, console) is True
    assert "Context Window Monitor" in console.export_text()

    before_len = len(session.history)
    assert handle_slash_command("/compact focus on architecture", session, console) is True
    assert len(session.history) == 3
    assert len(session.history) < before_len
    assert "Compacted history:" in console.export_text()

    # Persisted to SQLite
    reloaded = store.load_session("cmp00001")
    assert reloaded is not None
    assert len(reloaded.messages) == 3


def test_repl_auto_compacts_when_threshold_exceeded(tmp_path: Path) -> None:
    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    model = TestModel(call_tools=[], custom_output_text="Compact summary of earlier work.")
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=model,
        ),
        deps=deps,
        factory=ModelFactory(cfg),
        history=_build_long_history(3),
        compact_threshold=0.50,
        context_window_override=300,  # Force threshold trigger after next turn
    )
    console = Console(record=True)
    inputs = iter(["Next question", "/exit"])

    async def _turn(
        prompt: str,
        resolved: ResolvedModel,
        active_deps: WorkspaceDeps,
        history: list[ModelMessage],
    ) -> StreamTurnResult:
        return await ask_stream(
            prompt,
            model=resolved.model,
            deps=active_deps,
            message_history=history,
        )

    run_chat_repl(
        session=session,
        console=console,
        run_turn=_turn,
        format_footer=lambda m, e, u, t: f"model={m}",
        input_fn=lambda _p: next(inputs),
    )

    out = console.export_text()
    assert "running auto-compaction..." in out
    assert "Auto-compacted history:" in out
    assert len(session.history) == 3
