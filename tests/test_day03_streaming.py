"""Day 3 tests: async streaming, Rich Live rendering, and Ctrl+C graceful interruption."""

from __future__ import annotations

import pytest
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from agent_lab import cli
from agent_lab.agent import ask_stream
from agent_lab.model_factory import ModelSpec, ResolvedModel

runner = CliRunner()


@pytest.mark.asyncio
async def test_ask_stream_emits_deltas_and_records_metrics() -> None:
    model = TestModel(call_tools=[], custom_output_text="Streaming works great with pydantic-ai!")
    chunks: list[str] = []

    turn = await ask_stream(
        "Tell me about streaming",
        model=model,
        on_delta=chunks.append,
    )

    assert turn.output == "Streaming works great with pydantic-ai!"
    assert len(chunks) >= 1
    assert "".join(chunks) == turn.output
    assert turn.usage.requests == 1
    assert turn.usage.total_tokens > 0
    assert turn.elapsed_seconds >= 0
    assert turn.ttft_seconds is not None
    assert turn.ttft_seconds <= turn.elapsed_seconds


def test_cli_ask_streams_output_and_prints_ttft(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(call_tools=[], custom_output_text="# Hello\n\nStreamed **Markdown**!"),
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    result = runner.invoke(cli.app, ["ask", "stream test"])
    assert result.exit_code == 0
    assert "Streamed" in result.stdout
    assert "Markdown" in result.stdout
    assert "ttft=" in result.stdout
    assert "requests=1" in result.stdout


def test_cli_ask_no_stream_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(call_tools=[], custom_output_text="Sync fallback reply"),
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    result = runner.invoke(cli.app, ["ask", "--no-stream", "sync test"])
    assert result.exit_code == 0
    assert "Sync fallback reply" in result.stdout
    assert "ttft=" not in result.stdout
    assert "requests=1" in result.stdout


def test_cli_ask_handles_keyboard_interrupt_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_resolved = ResolvedModel(
        spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
        model=TestModel(custom_output_text="Never finishes"),
    )
    monkeypatch.setattr(cli, "resolve_model", lambda **_: fake_resolved)

    async def _interrupted_stream(*_args: object, **_kwargs: object) -> object:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_run_streaming_ask", _interrupted_stream)

    result = runner.invoke(cli.app, ["ask", "interrupt me"])
    assert result.exit_code == 130
    assert "Interrupted by user." in result.stdout


def test_markdown_block_splitter_emits_each_block_exactly_once() -> None:
    sample = (
        "# 冒泡排序 C# 实现\n\n"
        "```csharp\n"
        "using System;\n"
        "class Program {\n"
        "    static void Main() {}\n"
        "}\n"
        "```\n\n"
        "时间复杂度为 O(n^2)。"
    )
    from agent_lab.ui import MarkdownBlockSplitter

    splitter = MarkdownBlockSplitter()
    emitted: list[str] = []
    # Feed small chunks to simulate streaming tokens
    for i in range(0, len(sample), 7):
        emitted.extend(splitter.feed(sample[i : i + 7]))
    if tail := splitter.flush():
        emitted.append(tail)

    assert len(emitted) == 3
    assert emitted[0] == "# 冒泡排序 C# 实现"
    assert emitted[1].startswith("```csharp") and emitted[1].endswith("```")
    assert emitted[2] == "时间复杂度为 O(n^2)。"
    combined = "\n".join(emitted)
    assert combined.count("冒泡排序 C# 实现") == 1
    assert combined.count("using System;") == 1
