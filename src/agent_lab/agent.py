"""Core pydantic-ai Agent factory and streaming/sync execution helpers."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.usage import RunUsage

from agent_lab.deps import WorkspaceDeps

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


def create_agent(model: Model | str) -> Agent[WorkspaceDeps, str]:
    """Create the main mini-pup Agent with WorkspaceDeps dependency injection."""
    agent: Agent[WorkspaceDeps, str] = Agent(
        model=model,
        deps_type=WorkspaceDeps,
        instructions=DEFAULT_INSTRUCTIONS,
    )

    @agent.instructions
    def workspace_context(ctx: RunContext[WorkspaceDeps]) -> str:
        return f"Current workspace context:\n{ctx.deps.context_summary()}"

    return agent


def ask_once(
    prompt: str,
    *,
    model: Model | str,
    deps: WorkspaceDeps | None = None,
) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult."""
    agent = create_agent(model)
    return agent.run_sync(prompt, deps=deps or WorkspaceDeps())


async def ask_stream(
    prompt: str,
    *,
    model: Model | str,
    deps: WorkspaceDeps | None = None,
    on_delta: Callable[[str], None] | None = None,
) -> StreamTurnResult:
    """Run a single streamed turn, emitting incremental text chunks to `on_delta`."""
    agent = create_agent(model)
    active_deps = deps or WorkspaceDeps()
    start = time.perf_counter()
    ttft: float | None = None

    async with agent.run_stream(prompt, deps=active_deps) as result:
        async for chunk in result.stream_text(delta=True, debounce_by=None):
            if not chunk:
                continue
            if ttft is None:
                ttft = time.perf_counter() - start
            if on_delta is not None:
                on_delta(chunk)

        final_output = await result.get_output()
        usage = result.usage

    elapsed = time.perf_counter() - start
    return StreamTurnResult(
        output=final_output,
        usage=usage,
        elapsed_seconds=elapsed,
        ttft_seconds=ttft,
    )
