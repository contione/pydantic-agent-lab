# AGENTS.md

## Project Goal
Build `mini-pup`, a clean, strongly-typed mini Coding Agent in 21 daily iterations on top of `pydantic-ai` (aligned with `pydantic-ai-harness` and `pydantic-ai-pax` / Code Puppy 1.0 architecture).

## Coding Conventions
- Python 3.11+, managed with `uv`.
- Strict type annotations everywhere; validate external inputs with Pydantic v2.
- Keep each daily iteration small, runnable, and covered by at least one pytest check.
- Never hardcode or commit plaintext API keys.

## Commands
- `uv sync` — install dependencies
- `uv run mini-pup status` — run CLI
- `uv run pytest` — run tests
- `uv run ruff check .` — lint
