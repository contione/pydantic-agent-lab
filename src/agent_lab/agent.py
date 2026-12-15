"""Core pydantic-ai Agent factory and streaming/sync execution helpers."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.usage import RunUsage

DEFAULT_INSTRUCTIONS = (
    "You are mini-pup, a concise and helpful AI coding assistant built with pydantic-ai. "
    "Answer clearly and directly."
)


@dataclass(frozen=True, slots=True)
class StreamTurnResult:
    """Result and latency/usage metrics for a single streamed turn."""

    output: str
    usage: RunUsage
    elapsed_seconds: float
    ttft_seconds: float | None


def create_agent(model: Model | str) -> Agent[None, str]:
    """Create the minimal Agent with default instructions."""
    return Agent(model=model, instructions=DEFAULT_INSTRUCTIONS)


def ask_once(prompt: str, *, model: Model | str) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult."""
    agent = create_agent(model)
    return agent.run_sync(prompt)


async def ask_stream(
    prompt: str,
    *,
    model: Model | str,
    on_text: Callable[[str], None] | None = None,
    debounce_by: float | None = 0.05,
) -> StreamTurnResult:
    """Run a single streamed turn, emitting cumulative text snapshots to `on_text`."""
    agent = create_agent(model)
    start = time.perf_counter()
    ttft: float | None = None

    async with agent.run_stream(prompt) as result:
        async for text in result.stream_text(debounce_by=debounce_by):
            if ttft is None and text:
                ttft = time.perf_counter() - start
            if on_text is not None:
                on_text(text)

        final_output = await result.get_output()
        if on_text is not None and final_output:
            on_text(final_output)
        usage = result.usage

    elapsed = time.perf_counter() - start
    return StreamTurnResult(
        output=final_output,
        usage=usage,
        elapsed_seconds=elapsed,
        ttft_seconds=ttft,
    )
