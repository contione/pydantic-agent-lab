"""Day 1: Minimal pydantic-ai Agent loop (Model -> Agent -> RunResult)."""

from __future__ import annotations

import os

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.run import AgentRunResult

DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_API_KEY_ENV = "DEEPSEEK_API_KEY"

DEFAULT_INSTRUCTIONS = (
    "You are mini-pup, a concise and helpful AI coding assistant built with pydantic-ai. "
    "Answer clearly and directly."
)


def build_openai_compatible_model(
    *,
    model_name: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    api_key_env: str = DEFAULT_API_KEY_ENV,
) -> OpenAIChatModel:
    """Build an OpenAI-compatible chat model from explicit endpoint + env API key."""
    api_key = os.environ.get(api_key_env, "").strip()
    if not api_key:
        raise ValueError(
            f"Missing API key: environment variable '{api_key_env}' is not set. "
            f"Set it in your shell or a local .env file before running `mini-pup ask`."
        )
    provider = OpenAIProvider(base_url=base_url, api_key=api_key)
    return OpenAIChatModel(model_name, provider=provider)


def create_agent(model: Model | str) -> Agent[None, str]:
    """Create the Day 1 minimal Agent."""
    return Agent(model=model, instructions=DEFAULT_INSTRUCTIONS)


def ask_once(prompt: str, *, model: Model | str) -> AgentRunResult[str]:
    """Run a single synchronous turn and return the full AgentRunResult (output + usage)."""
    agent = create_agent(model)
    return agent.run_sync(prompt)
