"""Core pydantic-ai Agent helpers (evolved from Day 1 minimal loop)."""

from __future__ import annotations

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.run import AgentRunResult

from agent_lab.config import resolve_secret

DEFAULT_MODEL = "deepseek:deepseek-v4-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_API_KEY_ENV = "DEEPSEEK_API_KEY"

DEFAULT_INSTRUCTIONS = (
    "You are mini-pup, a concise and helpful AI coding assistant built with pydantic-ai. "
    "Answer clearly and directly."
)


def build_openai_compatible_model(
    *,
    model_name: str = "deepseek-v4-flash",
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_ENV,
) -> OpenAIChatModel:
    """Build an OpenAI-compatible chat model from explicit endpoint + env API key.

    Kept for Day 1 compatibility; prefer `ModelFactory` in `agent_lab.model_factory`.
    """
    api_key = resolve_secret(api_key_env)
    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    return OpenAIChatModel(model_name, provider=provider)


def create_agent(model: Model | str) -> Agent[None, str]:
    """Create the minimal Agent with default instructions."""
    return Agent(model=model, instructions=DEFAULT_INSTRUCTIONS)


def ask_once(prompt: str, *, model: Model | str) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult (output + usage)."""
    agent = create_agent(model)
    return agent.run_sync(prompt)
