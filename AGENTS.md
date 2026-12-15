# AGENTS.md

## Project Goal
Build `mini-pup`, a clean, strongly-typed mini Coding Agent in 21 daily iterations on top of `pydantic-ai` (aligned with `pydantic-ai-harness` and `pydantic-ai-pax` / Code Puppy 1.0 architecture).

## Daily Iteration Workflow (Mandatory)
1. **Branch per day**: Create a dedicated feature branch `feat/day-XX-<topic>` for each day's work.
2. **Detailed daily doc**: Every day MUST include a detailed markdown note at `docs/days/day-XX.md` covering:
   - 本日目标与具体实现了什么
   - 新增/修改了哪些文件，以及每个文件的职责和关键代码说明
   - 核心概念与框架 API 解析
   - 本地测试与真实模型验证结果
3. **Default live-test model**: Use `deepseek-v4-flash` (`https://api.deepseek.com`, `DEEPSEEK_API_KEY`) for live integration smoke tests, plus `TestModel` for deterministic offline unit tests.
4. **Quality gate**: Run `uv run ruff check .` and `uv run pytest -v` with zero warnings/errors before committing.

## Coding Conventions
- Python 3.11+, managed with `uv`.
- Strict type annotations everywhere; validate external inputs with Pydantic v2.
- Never hardcode or commit plaintext API keys.
- **Framework-first (Don't reinvent the wheel)**: Before implementing any feature, ALWAYS inspect what `pydantic-ai`, `pydantic-ai-harness`, and `pydantic-ai-pax` already provide natively (e.g., `infer_model`, `agent.to_cli()`, `FallbackModel`, `compact`, MCP servers, `capabilities=[...]`, `Agent.instrument_all()`). Use or wrap official APIs directly instead of hand-rolling duplicate infrastructure. Only write custom code for genuine app-specific behavior (or explicitly scoped learning demos).
- **Continuous refactoring (no legacy baggage)**: Refactor existing code as part of every daily iteration to keep a clean architecture and Single Source of Truth. Do NOT keep obsolete compatibility wrappers or duplicate constants from earlier days.

## Commands
- `uv sync --extra dev` — install dependencies
- `uv run mini-pup status` — show CLI status
- `uv run mini-pup ask "..."` — run single-turn prompt (default: `deepseek-v4-flash`)
- `uv run mini-pup chat` — start interactive multi-turn REPL with slash commands
- `uv run mini-pup classify "..."` — classify coding intent into typed `CodeIntent`
- `uv run pytest -v` — run tests
- `uv run ruff check .` — lint

## Final Acceptance Benchmark (Mandatory)
- **SWE-bench Lite Scoring**: For final release acceptance (Day 19 Eval & Day 21 v1.0.0 release), `mini-pup` MUST be benchmarked and scored against **SWE-bench Lite** (https://www.swebench.com/lite.html) using an automated AI Agent evaluation harness in isolated sandboxes/Docker containers.
- Report the official **Resolved Rate (Pass@1 %)**, instance breakdown, average latency, and token/cost summary in the final release report (`docs/days/day-21.md` and eval artifacts).
