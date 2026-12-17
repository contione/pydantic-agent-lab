"""Day 5 tests: multi-turn message_history, hot model switching, and REPL slash commands."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from rich.console import Console
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import ask_stream
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ModelSpec, ResolvedModel
from agent_lab.repl import ChatSession, handle_slash_command, run_chat_repl

runner = CliRunner()


def _make_text_function_model(reply: str, seen_histories: list[int]) -> FunctionModel:
    async def _stream_respond(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        seen_histories.append(len(messages))
        yield reply

    return FunctionModel(stream_function=_stream_respond)


@pytest.mark.asyncio
async def test_multi_turn_history_persists_across_model_switch(tmp_path: Path) -> None:
    seen_histories: list[int] = []
    model_a = _make_text_function_model("Remembered code word: blue-whale-42", seen_histories)
    model_b = _make_text_function_model("Your code word is blue-whale-42", seen_histories)

    class _FakeFactory(ModelFactory):
        def create(
            self,
            model_spec: str | None = None,
            *,
            base_url: str | None = None,
            api_key_env: str | None = None,
        ) -> ResolvedModel:
            assert model_spec == "anthropic:claude-sonnet-4-5"
            return ResolvedModel(
                spec=ModelSpec(provider="anthropic", model_id="claude-sonnet-4-5"),
                model=model_b,
            )

    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=model_a,
        ),
        deps=deps,
        factory=_FakeFactory(cfg),
    )

    # Turn 1 with model A
    turn1 = await ask_stream(
        "Remember the code word blue-whale-42",
        model=session.resolved.model,
        deps=session.deps,
        message_history=session.history,
    )
    session.record_turn(turn1)
    assert len(session.history) == 2  # request + response
    assert seen_histories == [1]

    # Hot-swap to model B via /model without losing history
    console = Console(record=True)
    keep_going = handle_slash_command("/model anthropic:claude-sonnet-4-5", session, console)
    assert keep_going is True
    assert session.resolved.spec.canonical == "anthropic:claude-sonnet-4-5"
    assert len(session.history) == 2

    # Turn 2 with model B sees full prior history
    turn2 = await ask_stream(
        "What was the code word?",
        model=session.resolved.model,
        deps=session.deps,
        message_history=session.history,
    )
    session.record_turn(turn2)
    assert seen_histories == [1, 3]  # turn1 request + turn1 response + turn2 request
    assert session.turn_count == 2
    assert session.usage.requests == 2
    assert len(session.history) == 4


def test_slash_commands_help_clear_cost_exit_and_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    cfg = AppConfig(aliases={"fast": "deepseek:deepseek-v4-flash"})
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=TestModel(custom_output_text="ok"),
        ),
        deps=deps,
        factory=ModelFactory(cfg),
    )
    console = Console(record=True)

    assert handle_slash_command("/help", session, console) is True
    assert "/model" in console.export_text()

    assert handle_slash_command("/model", session, console) is True
    assert "deepseek:deepseek-v4-flash" in console.export_text()

    # Switching to an unconfigured provider fails gracefully without changing active model
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert handle_slash_command("/model anthropic:claude-sonnet-4-5", session, console) is True
    assert "Model switch failed" in console.export_text()
    assert session.resolved.spec.canonical == "deepseek:deepseek-v4-flash"

    assert handle_slash_command("/cost", session, console) is True
    assert "Estimated Cost" in console.export_text()

    assert handle_slash_command("/clear", session, console) is True
    assert session.history == []

    assert handle_slash_command("/unknown", session, console) is True
    assert "Unknown command" in console.export_text()

    assert handle_slash_command("/exit", session, console) is False


def test_run_chat_repl_loop_with_injected_inputs(tmp_path: Path) -> None:
    cfg = AppConfig()
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", config=cfg)
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=TestModel(call_tools=[], custom_output_text="Hello from REPL!"),
        ),
        deps=deps,
        factory=ModelFactory(cfg),
    )
    console = Console(record=True)
    inputs = iter(["hi there", "/cost", "/clear", "/exit"])

    async def _fake_turn(
        prompt: str,
        resolved: ResolvedModel,
        active_deps: WorkspaceDeps,
        history: list[ModelMessage],
    ) -> cli.StreamTurnResult:
        return await ask_stream(
            prompt,
            model=resolved.model,
            deps=active_deps,
            message_history=history,
        )

    run_chat_repl(
        session=session,
        console=console,
        run_turn=_fake_turn,
        format_footer=lambda m, e, u, t: f"model={m} | requests={u.requests}",
        input_fn=lambda _prompt: next(inputs),
    )

    out = console.export_text()
    assert session.turn_count == 0  # reset cleanly by /clear
    assert session.history == []  # cleared before /exit
    assert "Contione v" in out
    assert "Session Usage & Cost" in out
    assert "Bye! Session ended." in out


def test_cli_chat_command_exits_cleanly_on_slash_exit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(call_tools=[], custom_output_text="Chat CLI ok"),
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    db_file = tmp_path / "test_config.db"
    result = runner.invoke(cli.app, ["chat", "--db", str(db_file)], input="hello\n/cost\n/exit\n")
    assert result.exit_code == 0
    assert "Chat CLI ok" in result.stdout
    assert "Session Usage & Cost" in result.stdout
    assert "Bye! Session ended." in result.stdout
