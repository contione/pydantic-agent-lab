"""Day 15: Read-only Research Subagent delegation & parallel exploration."""

from __future__ import annotations

import asyncio

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model
from pydantic_ai.toolsets import FunctionToolset

from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory
from agent_lab.tools.fs import readonly_fs_toolset

MAX_PARALLEL_TASKS = 5

_RESEARCH_SUBAGENT_INSTRUCTIONS = (
    "You are a focused, read-only research subagent for Contione. "
    "Use `list_dir`, `read_file`, and `grep_search` to investigate the assigned codebase question "
    "and return a concise, factual summary with exact file paths and key symbols. "
    "Do not speculate; report only verified code facts."
)


def create_research_subagent(model: Model | str) -> Agent[WorkspaceDeps, str]:
    """Create a read-only subagent with isolated context and only read-only FS tools."""
    return Agent(
        model=model,
        deps_type=WorkspaceDeps,
        instructions=_RESEARCH_SUBAGENT_INSTRUCTIONS,
        toolsets=[readonly_fs_toolset],
        retries=3,
    )


def _resolve_subagent_model(ctx: RunContext[WorkspaceDeps], model_spec: str | None) -> Model:
    if model_spec and model_spec.strip():
        return ModelFactory(ctx.deps.config).create(model_spec.strip()).model
    return ctx.model


def _readonly_deps(parent: WorkspaceDeps) -> WorkspaceDeps:
    return WorkspaceDeps(
        workspace_root=parent.workspace_root,
        permission_mode="read-only",
        config=parent.config,
    )


subagent_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="subagents",
    instructions=(
        "For broad or multi-module codebase exploration, use `delegate_task` or "
        "`delegate_parallel_tasks` to offload read-only research to isolated subagents "
        "and keep the main conversation context clean."
    ),
)


@subagent_toolset.tool
async def delegate_task(
    ctx: RunContext[WorkspaceDeps],
    task: str,
    model_spec: str | None = None,
) -> str:
    """Delegate a single read-only research task to an isolated subagent.

    Args:
        task: Clear research question or module investigation brief.
        model_spec: Optional lighter model spec (e.g. 'deepseek:deepseek-v4-flash'); defaults to parent model.
    """
    cleaned = task.strip()
    if not cleaned:
        return "Error: subagent task cannot be empty."

    try:
        sub_model = _resolve_subagent_model(ctx, model_spec)
    except ValueError as exc:
        return f"Error resolving subagent model: {exc}"

    subagent = create_research_subagent(sub_model)
    try:
        result = await subagent.run(
            cleaned,
            deps=_readonly_deps(ctx.deps),
            usage=ctx.usage,
        )
    except Exception as exc:  # noqa: BLE001
        return f"Error running subagent: {exc}"
    return result.output


@subagent_toolset.tool
async def delegate_parallel_tasks(
    ctx: RunContext[WorkspaceDeps],
    tasks: list[str],
    model_spec: str | None = None,
) -> str:
    """Run multiple independent read-only research subagents in parallel and aggregate their reports.

    Args:
        tasks: List of 1 to 5 independent research briefs to execute concurrently.
        model_spec: Optional lighter model spec for all subagents; defaults to parent model.
    """
    cleaned_tasks = [t.strip() for t in tasks if t.strip()]
    if not cleaned_tasks:
        return "Error: `tasks` must contain at least one non-empty research brief."
    if len(cleaned_tasks) > MAX_PARALLEL_TASKS:
        return f"Error: at most {MAX_PARALLEL_TASKS} parallel subagent tasks are allowed per call."

    try:
        sub_model = _resolve_subagent_model(ctx, model_spec)
    except ValueError as exc:
        return f"Error resolving subagent model: {exc}"

    sub_deps = _readonly_deps(ctx.deps)

    async def _run_one(index: int, brief: str) -> str:
        subagent = create_research_subagent(sub_model)
        result = await subagent.run(
            brief,
            deps=sub_deps,
            usage=ctx.usage,
        )
        return f"### Subagent #{index} ({brief})\n{result.output}"

    raw_results = await asyncio.gather(
        *(_run_one(idx, brief) for idx, brief in enumerate(cleaned_tasks, start=1)),
        return_exceptions=True,
    )
    reports: list[str] = []
    for idx, (brief, item) in enumerate(zip(cleaned_tasks, raw_results, strict=True), start=1):
        if isinstance(item, BaseException):
            if not isinstance(item, Exception):
                raise item
            reports.append(f"### Subagent #{idx} ({brief})\nError: {item}")
        else:
            reports.append(item)
    return "\n\n".join(reports)
