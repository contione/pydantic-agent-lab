"""Core pydantic-ai Agent factory composed via native `AbstractCapability` modules."""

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
    TextPart,
    TextPartDelta,
)
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.settings import ModelSettings
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai.usage import RunUsage

from agent_lab.capabilities import default_capabilities
from agent_lab.deps import WorkspaceDeps

DEFAULT_INSTRUCTIONS = (
    "You are Contione, a senior software engineering coding agent built on pydantic-ai.\n"
    "- Ground every answer in verified workspace facts: inspect files, symbols, and call chains "
    "with tools before making claims or edits; never guess file contents.\n"
    "- Batch independent read-only inspections (`list_dir`, `read_file`, `grep_search`) in parallel.\n"
    "- Diagnose root causes thoroughly before editing, then make minimal, idiomatic changes with "
    "`edit_file` (preferring targeted edits over full rewrites).\n"
    "- After modifying code, run relevant tests or linters via `run_shell` to verify the fix "
    "before reporting completion; if a check fails, investigate and iterate until resolved.\n"
    "- Keep final responses concise, factual, and directly actionable."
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
    model_settings: ModelSettings | None = None,
    capabilities: Sequence[AbstractCapability[WorkspaceDeps]] | None = None,
    extra_capabilities: Sequence[AbstractCapability[WorkspaceDeps]] = (),
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
) -> Agent[WorkspaceDeps, str]:
    """Create the main Contione Agent composed from `AbstractCapability` modules."""
    base_caps = list(default_capabilities() if capabilities is None else capabilities)
    base_caps.extend(extra_capabilities)
    return Agent(
        model=model,
        model_settings=model_settings,
        deps_type=WorkspaceDeps,
        instructions=DEFAULT_INSTRUCTIONS,
        capabilities=base_caps,
        toolsets=list(extra_toolsets),
        retries=5,
    )


def ask_once(
    prompt: str,
    *,
    model: Model | str,
    model_settings: ModelSettings | None = None,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
    extra_capabilities: Sequence[AbstractCapability[WorkspaceDeps]] = (),
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult."""
    agent = create_agent(
        model,
        model_settings=model_settings,
        extra_capabilities=extra_capabilities,
        extra_toolsets=extra_toolsets,
    )
    return agent.run_sync(
        prompt,
        deps=deps or WorkspaceDeps(),
        message_history=message_history,
    )


async def ask_stream(
    prompt: str,
    *,
    model: Model | str,
    model_settings: ModelSettings | None = None,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
    extra_capabilities: Sequence[AbstractCapability[WorkspaceDeps]] = (),
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
    on_delta: Callable[[str], None] | None = None,
    on_tool_call: Callable[[str, str], None] | None = None,
    on_tool_result: Callable[[str, str], None] | None = None,
) -> StreamTurnResult:
    """Run a multi-step streamed turn via `agent.run_stream_events()`."""
    agent = create_agent(
        model,
        model_settings=model_settings,
        extra_capabilities=extra_capabilities,
        extra_toolsets=extra_toolsets,
    )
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
