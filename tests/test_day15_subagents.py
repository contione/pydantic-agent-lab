"""Day 15 tests: read-only research subagent delegation and parallel execution."""

from __future__ import annotations

from pathlib import Path

from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_lab.agent import ask_once
from agent_lab.deps import WorkspaceDeps
from agent_lab.subagents import create_research_subagent


def test_research_subagent_exposes_only_readonly_tools(tmp_path: Path) -> None:
    seen_tools: list[str] = []

    def inspect_model(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen_tools.extend(t.name for t in info.function_tools)
        return ModelResponse(parts=[TextPart(content="Inspected.")])

    subagent = create_research_subagent(FunctionModel(inspect_model))
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    subagent.run_sync("Check tools", deps=deps)

    assert set(seen_tools) == {"list_dir", "read_file", "grep_search"}
    assert "write_file" not in seen_tools
    assert "run_shell" not in seen_tools


def test_parent_agent_delegates_parallel_tasks_and_aggregates_usage(tmp_path: Path) -> None:
    call_count = 0

    def orchestrator_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal call_count
        call_count += 1
        tool_names = {t.name for t in info.function_tools}

        # Subagents only have readonly tools (no delegate_parallel_tasks)
        if "delegate_parallel_tasks" not in tool_names:
            prompt_text = str(messages[0].parts[0].content)
            return ModelResponse(parts=[TextPart(content=f"Report for [{prompt_text}]")])

        # Parent turn 1: dispatch 2 parallel tasks
        if call_count == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="delegate_parallel_tasks",
                        args={"tasks": ["Survey module A", "Survey module B"]},
                    )
                ]
            )

        # Parent turn 2: synthesize tool return
        combined = str(messages[-1].parts[0].content)
        return ModelResponse(parts=[TextPart(content=f"Final synthesis:\n{combined}")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="full")
    result = ask_once(
        "Investigate modules A and B in parallel",
        model=FunctionModel(orchestrator_model),
        deps=deps,
    )

    assert "Report for [Survey module A]" in result.output
    assert "Report for [Survey module B]" in result.output
    # Parent (2 requests) + 2 subagents (2 requests) = 4 aggregated requests
    assert result.usage.requests == 4
