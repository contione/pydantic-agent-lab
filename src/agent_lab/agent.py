"""Core pydantic-ai Agent factory backed by official `pydantic-ai-harness` capabilities."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    DeferredToolRequests,
    DeferredToolResults,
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
from pydantic_ai_harness.permissions import (
    PermissionDecision,
    PermissionRequest,
    ask_permissions,
)

from agent_lab.capabilities import default_capabilities
from agent_lab.deps import WorkspaceDeps

DEFAULT_INSTRUCTIONS = (
    "You are Contione, a senior software engineering coding agent built on pydantic-ai "
    "and pydantic-ai-harness.\n"
    "- Ground every answer in verified workspace facts: inspect files, symbols, and call chains "
    "with tools before making claims or edits; never guess file contents.\n"
    "- Diagnose root causes thoroughly before editing, then make minimal, idiomatic changes.\n"
    "- After modifying code, run relevant tests or linters via `shell` to verify the fix "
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
    sub_agents: bool = True,
    include_permissions: bool = True,
) -> Agent[WorkspaceDeps, str]:
    """Create the main Contione Agent composed from official `pydantic-ai-harness` capabilities."""
    base_caps = list(
        default_capabilities(sub_agents=sub_agents, include_permissions=include_permissions)
        if capabilities is None
        else capabilities
    )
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


async def _resolve_deferred_approvals(
    requests: DeferredToolRequests,
    deps: WorkspaceDeps,
) -> DeferredToolResults:
    """Bridge Harness `Permissions` deferred approvals to `WorkspaceDeps`."""

    async def _approver(req: PermissionRequest) -> PermissionDecision:
        if deps.effective_permission_mode == "read-only":
            return PermissionDecision(
                approved=False,
                reason="Blocked: workspace permission mode is read-only.",
            )
        action = f"{req.action.upper()} ({req.call.tool_name})"
        detail = f"{req.subject}\n{req.reason}" if req.reason else req.subject
        allowed = deps.request_approval(action, detail)
        if allowed:
            return PermissionDecision(approved=True)
        return PermissionDecision(approved=False, reason="Denied by user.")

    results = await ask_permissions(requests, _approver)
    return results or DeferredToolResults()


async def _ask_once_async(
    prompt: str,
    *,
    model: Model | str,
    model_settings: ModelSettings | None = None,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
    extra_capabilities: Sequence[AbstractCapability[WorkspaceDeps]] = (),
    extra_toolsets: Sequence[AbstractToolset[Any]] = (),
) -> AgentRunResult[str]:
    agent = create_agent(
        model,
        model_settings=model_settings,
        extra_capabilities=extra_capabilities,
        extra_toolsets=extra_toolsets,
    )
    active_deps = deps or WorkspaceDeps()
    history: Sequence[ModelMessage] | None = message_history
    deferred_results: DeferredToolResults | None = None
    user_prompt: str | None = prompt

    async with agent:
        while True:
            result = await agent.run(
                user_prompt,
                deps=active_deps,
                message_history=history,
                deferred_tool_results=deferred_results,
                output_type=[str, DeferredToolRequests],
            )
            if isinstance(result.output, DeferredToolRequests):
                deferred_results = await _resolve_deferred_approvals(result.output, active_deps)
                history = result.all_messages()
                user_prompt = None
                continue
            return cast(AgentRunResult[str], result)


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
    """Run a single synchronous turn (handling Harness permission approvals) and return the result."""
    return asyncio.run(
        _ask_once_async(
            prompt,
            model=model,
            model_settings=model_settings,
            deps=deps,
            message_history=message_history,
            extra_capabilities=extra_capabilities,
            extra_toolsets=extra_toolsets,
        )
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
    """Run a multi-step streamed turn via `agent.run_stream_events()` with Harness approvals."""
    agent = create_agent(
        model,
        model_settings=model_settings,
        extra_capabilities=extra_capabilities,
        extra_toolsets=extra_toolsets,
    )
    active_deps = deps or WorkspaceDeps()
    start = time.perf_counter()
    ttft: float | None = None
    total_usage = RunUsage()

    def _emit_text(chunk: str) -> None:
        nonlocal ttft
        if not chunk:
            return
        if ttft is None:
            ttft = time.perf_counter() - start
        if on_delta is not None:
            on_delta(chunk)

    history: Sequence[ModelMessage] | None = message_history
    deferred_results: DeferredToolResults | None = None
    user_prompt: str | None = prompt
    final_output = ""
    final_messages: list[ModelMessage] = []

    async with agent:
        while True:
            turn_result: AgentRunResult[str | DeferredToolRequests] | None = None
            async with agent.run_stream_events(
                user_prompt,
                deps=active_deps,
                message_history=history,
                deferred_tool_results=deferred_results,
                output_type=[str, DeferredToolRequests],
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
                        turn_result = event.result

            if turn_result is None:
                raise RuntimeError("Agent stream finished without producing an AgentRunResultEvent.")

            total_usage = total_usage + turn_result.usage
            final_messages = turn_result.all_messages()

            if isinstance(turn_result.output, DeferredToolRequests):
                deferred_results = await _resolve_deferred_approvals(
                    turn_result.output, active_deps
                )
                history = final_messages
                user_prompt = None
                continue

            final_output = turn_result.output
            break

    elapsed = time.perf_counter() - start
    return StreamTurnResult(
        output=final_output,
        usage=total_usage,
        elapsed_seconds=elapsed,
        ttft_seconds=ttft,
        messages=final_messages,
    )
