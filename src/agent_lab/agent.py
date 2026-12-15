"""Core pydantic-ai Agent factory and execution helpers."""

from __future__ import annotations

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult

DEFAULT_INSTRUCTIONS = (
    "You are mini-pup, a concise and helpful AI coding assistant built with pydantic-ai. "
    "Answer clearly and directly."
)


def create_agent(model: Model | str) -> Agent[None, str]:
    """Create the minimal Agent with default instructions."""
    return Agent(model=model, instructions=DEFAULT_INSTRUCTIONS)


def ask_once(prompt: str, *, model: Model | str) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult (output + usage)."""
    agent = create_agent(model)
    return agent.run_sync(prompt)
