# AGENTS.md

## Project Overview
`contione` is a minimalist, strongly-typed Python Coding Agent built on `pydantic-ai` v2, `pydantic-ai-harness`, and `pydantic-ai-pax` (~3,100 LOC across `src/agent_lab/`).

- **Package / CLI**: `contione` (PyPI: `contione`, primary entrypoint: `contione`, legacy alias: `mini-pup`)
- **Python**: `>=3.11` (CI tested on 3.11, 3.12, 3.13), managed with `uv`
- **Default live model**: `deepseek:deepseek-v4-flash` (`DEEPSEEK_API_KEY`); offline unit tests use `TestModel` / `FunctionModel`

## Repository Map
- `src/agent_lab/agent.py` — Core `Agent[WorkspaceDeps, str]` factory, `ask_once`, and `ask_stream` (with native Harness `DeferredToolRequests` approval loop)
- `src/agent_lab/capabilities.py` — Official `pydantic-ai-harness` capability stack (`Coder`, `Skills`, `Permissions`, `ReportToolErrors`) backed by API-key-sanitized `LocalWorkspace` / `WindowsWorkspace`
- `src/agent_lab/pax_entry.py` — Code-Puppy-style thin `pydantic-ai-pax` TUI wrapper enabling Pax's built-in Harness plugins (`coder`, `repo_context`, `compaction`, `persistence`, `diffs`, `ask_user`, `hooks`, `mcp`, `workspace`, ...) and Contione banner
- `src/agent_lab/cli.py` — Lazy-loading Typer CLI subcommands (`contione`, `chat`, `ask`, `status`, `models`, `mcp`, `plugins`, `web`, `eval`, `classify`)
- `src/agent_lab/config.py`, `model_factory.py`, `deps.py`, `plugins/`, `mcp_client.py` — TOML config, lazy `ModelFactory` (including OpenAI Responses API & fallback chains), `WorkspaceDeps`, dynamic plugins, and lazy `MCPToolset`
- `src/agent_lab/worktree.py`, `web.py`, `telemetry.py`, `evals.py`, `ui.py`, `intent.py` — Git worktree isolation, local Starlette SSE Web UI, OpenTelemetry tracing, SWE-bench Lite eval harness, and Rich rendering helpers
- `plugins/` & `skills/` — Built-in plugins (`git_helper.py`) and skills (`code-review/SKILL.md`), bundled into wheels via Hatch `force-include` into `agent_lab/_builtin/`
- `scripts/` — SWE-bench Lite dataset exporter and batch patch runner
- `tests/` — Deterministic offline pytest suite covering Harness integration, Pax TUI, security boundaries, and CLI workflows
- `docs/` — GitHub Pages documentation (`docs/index.html`), historical 21-day roadmap (`docs/roadmap.html`), and SWE-bench Lite eval reports (`docs/evals/`)

## Engineering Principles
1. **Minimalist & Clean (No Over-Engineering)**: Keep implementations direct, readable, and small. Do not add speculative abstractions, duplicate constants, or dead compatibility shims.
2. **Framework-First**: Always prefer native `pydantic-ai` and `pydantic-ai-pax` primitives (`infer_model`, `FallbackModel`, `MCPToolset`, `AbstractCapability`, `require_tool_approval`, `Agent.instrument_all`) over hand-rolled infrastructure.
3. **Strict Typing & Validation**: Full type annotations everywhere; validate external inputs with Pydantic v2; keep zero `# type: ignore` in `src/agent_lab/`.
4. **Security & Cross-Platform Safety**:
   - Never hardcode or commit plaintext API keys; strip provider API keys from `run_shell` subprocess environments.
   - Enforce `workspace_root` boundary checks on all file/shell tools and symlink traversal.
   - Require approval before mutating file/shell actions in `ask` mode; never auto-execute untrusted workspace plugins without explicit opt-in (`CONTIONE_TRUST_WORKSPACE_PLUGINS=1`).
   - Always pass `encoding="utf-8", errors="replace"` to `subprocess.run(..., text=True)` and support Python 3.11+ on Windows, macOS, and Linux.

## Common Commands
- `uv sync --extra dev` — Install runtime and dev dependencies
- `uv run contione` — Launch interactive Pax TUI (default)
- `uv run contione status` — Check version and runtime status
- `uv run contione ask "<prompt>"` — Single-turn streaming execution (`--worktree`, `--trace`, `-m`, `-p`)
- `uv run contione chat --ui classic` — Piped classic REPL with slash commands
- `uv run contione web` — Start local Starlette + SSE Web UI
- `uv run ruff check .` — Lint codebase (must pass with 0 errors)
- `uv run pytest -q` — Run full test suite (must pass with 0 failures)
- `uv build` — Build wheel and sdist (verify `agent_lab/_builtin/` assets are included)

## Workflow & Release
1. Work on a dedicated feature/fix branch and merge via Pull Request into `main`.
2. Run `uv run ruff check .` and `uv run pytest -q` before every commit.
3. To release a new version `vX.Y.Z`:
   - Bump version in `pyproject.toml`, `src/agent_lab/__init__.py`, and `docs/index.html`, then run `uv lock`.
   - Merge the release PR into `main`, then create and push annotated tag `vX.Y.Z` to trigger `.github/workflows/publish.yml` (PyPI OIDC Trusted Publishing).
