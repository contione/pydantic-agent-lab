"""Day 4: Strongly-typed code intent classifier (`output_type=CodeIntent` + `RunContext`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult

from agent_lab.deps import WorkspaceDeps

IntentCategory = Literal[
    "explain",
    "debug",
    "implement",
    "refactor",
    "test",
    "review",
    "shell",
    "other",
]
RiskLevel = Literal["low", "medium", "high"]


class CodeIntent(BaseModel):
    """Structured classification of a user's coding request."""

    category: IntentCategory
    summary: str = Field(..., min_length=1, max_length=200)
    requires_write: bool = Field(
        ...,
        description="True if fulfilling the request requires modifying files or running mutating commands.",
    )
    risk_level: RiskLevel
    confidence: float = Field(..., ge=0.0, le=1.0)
    suggested_steps: list[str] = Field(default_factory=list, max_length=5)
    blocked_by_permission: bool = Field(
        default=False,
        description="True when permission_mode is 'read-only' and requires_write is True.",
    )


CLASSIFIER_INSTRUCTIONS = (
    "You are a coding request intent classifier for Contione. "
    "Analyze the user's request and return a strictly typed CodeIntent object. "
    "Be concise and accurate. If the workspace permission mode is 'read-only' and "
    "the task requires modifying files or executing mutating commands, set "
    "requires_write=True and blocked_by_permission=True."
)


def create_intent_classifier(model: Model | str) -> Agent[WorkspaceDeps, CodeIntent]:
    """Create a strongly-typed Agent[WorkspaceDeps, CodeIntent] with dynamic instructions & validation."""
    agent: Agent[WorkspaceDeps, CodeIntent] = Agent(
        model=model,
        deps_type=WorkspaceDeps,
        output_type=CodeIntent,
        instructions=CLASSIFIER_INSTRUCTIONS,
    )

    @agent.instructions
    def inject_workspace_context(ctx: RunContext[WorkspaceDeps]) -> str:
        return f"Current runtime environment:\n{ctx.deps.context_summary()}"

    @agent.output_validator
    def validate_permission_consistency(
        ctx: RunContext[WorkspaceDeps],
        output: CodeIntent,
    ) -> CodeIntent:
        if not ctx.deps.can_write and output.requires_write and not output.blocked_by_permission:
            raise ModelRetry(
                "Permission mode is 'read-only' and requires_write is True, "
                "so blocked_by_permission MUST be True."
            )
        if ctx.deps.can_write and output.blocked_by_permission:
            raise ModelRetry(
                f"Permission mode is '{ctx.deps.effective_permission_mode}' (writes allowed), "
                "so blocked_by_permission MUST be False."
            )
        return output

    return agent


def classify_intent(
    prompt: str,
    *,
    model: Model | str,
    deps: WorkspaceDeps,
) -> AgentRunResult[CodeIntent]:
    """Classify a coding prompt into a validated CodeIntent using injected WorkspaceDeps."""
    agent = create_intent_classifier(model)
    return agent.run_sync(prompt, deps=deps)
