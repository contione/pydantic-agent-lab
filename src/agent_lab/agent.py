"""Core pydantic-ai Agent factory and multi-step streaming/sync execution helpers."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    RunContext,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai.usage import RunUsage

from agent_lab.deps import WorkspaceDeps
from agent_lab.rules import build_dynamic_instructions
from agent_lab.skills import skills_toolset
from agent_lab.subagents import subagent_toolset
from agent_lab.tools import readonly_fs_toolset, shell_toolset, write_fs_toolset

DEFAULT_INSTRUCTIONS = (
    "You are mini-pup, a concise and helpful AI coding assistant built with pydantic-ai. "
    "Answer clearly and directly. When asked about files or code in the workspace, "
    "use the available workspace tools to inspect actual files instead of guessing."
)


@dataclass(frozen=True, slots=True)
class StreamTurnResult:
    """Result, latency/usage metrics, and updated message history for a streamed turn."""

    output: str
    usage: RunUsage
    elapsed_seconds: float
    ttft_seconds: float | None
    messages: list[ModelMessage] = field(default_factory=list)


def create_agent(
    model: Model | str,
    *,
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
) -> Agent[WorkspaceDeps, str]:
    """Create the main mini-pup Agent with WorkspaceDeps, core toolsets, and optional MCP toolsets."""
    all_toolsets: list[AbstractToolset[Any]] = [
        readonly_fs_toolset,
        write_fs_toolset,
        shell_toolset,
        skills_toolset,
        subagent_toolset,
        *extra_toolsets,
    ]
    agent: Agent[WorkspaceDeps, str] = Agent(
        model=model,
        deps_type=WorkspaceDeps,
        instructions=DEFAULT_INSTRUCTIONS,
        toolsets=all_toolsets,
    )

    @agent.instructions
    def workspace_context(ctx: RunContext[WorkspaceDeps]) -> str:
        return build_dynamic_instructions(ctx.deps)

    return agent


def ask_once(
    prompt: str,
    *,
    model: Model | str,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult."""
    agent = create_agent(model, extra_toolsets=extra_toolsets)
    return agent.run_sync(
        prompt,
        deps=deps or WorkspaceDeps(),
        message_history=message_history,
    )


async def ask_stream(
    prompt: str,
    *,
    model: Model | str,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
    on_delta: Callable[[str], None] | None = None,
    on_tool_call: Callable[[str, str], None] | None = None,
    on_tool_result: Callable[[str, str], None] | None = None,
) -> StreamTurnResult:
    """Run a multi-step streamed turn via `agent.run_stream_events()`.

    Unlike `agent.run_stream()`, `run_stream_events()` cleanly handles models that emit
    intermediate text alongside tool calls across multiple agent steps.
    """
    agent = create_agent(model, extra_toolsets=extra_toolsets)
    active_deps = deps or WorkspaceDeps()
    start = time.perf_counter()
    ttft: float | None = None
    final_result: AgentRunResult[str] | None = None

    def _emit_text(chunk: str) -> None:
        nonlocal ttft
        if not chunk:
            return
        if ttft is None:
            ttft = time.perf_counter() - start
        if on_delta is not None:
            on_delta(chunk)

    async with agent, agent.run_stream_events(
        prompt,
        deps=active_deps,
        message_history=message_history,
    ) as events:
        async for event in events:
            if isinstance(event, PartStartEvent):
                if isinstance(event.part, TextPart) and event.part.content:
                    _emit_text(event.part.content)
            elif isinstance(event, PartDeltaEvent):
                if isinstance(event.delta, TextPartDelta) and event.delta.content_delta:
                    _emit_text(event.delta.content_delta)
            elif isinstance(event, FunctionToolCallEvent):
                if on_tool_call is not None:
                    on_tool_call(event.part.tool_name, event.part.args_as_json_str())
            elif isinstance(event, FunctionToolResultEvent):
                if on_tool_result is not None:
                    on_tool_result(event.part.tool_name, str(event.part.content))
            elif isinstance(event, AgentRunResultEvent):
                final_result = event.result

    if final_result is None:
        raise RuntimeError("Agent stream finished without producing an AgentRunResultEvent.")

    elapsed = time.perf_counter() - start
    return StreamTurnResult(
        output=final_result.output,
        usage=final_result.usage,
        elapsed_seconds=elapsed,
        ttft_seconds=ttft,
        messages=final_result.all_messages(),
    )
