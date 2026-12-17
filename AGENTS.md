# AGENTS.md

## Project Overview
`contione` is a minimalist, strongly-typed Python Coding Agent built on `pydantic-ai` v2 and `pydantic-ai-pax` (~5,550 LOC across `src/agent_lab/`).

- **Package / CLI**: `contione` (PyPI: `contione`, primary entrypoint: `contione`, legacy alias: `mini-pup`)
- **Python**: `>=3.11` (CI tested on 3.11, 3.12, 3.13), managed with `uv`
- **Default live model**: `deepseek:deepseek-v4-flash` (`DEEPSEEK_API_KEY`); offline unit tests use `TestModel` / `FunctionModel`

## Repository Map
- `src/agent_lab/agent.py` — Core `Agent[WorkspaceDeps, str]` factory, `ask_once`, and `ask_stream`
- `src/agent_lab/pax_entry.py` — Official `pydantic-ai-pax` TUI integration, `Contione` banner, and native `require_tool_approval` bridge
- `src/agent_lab/cli.py` & `src/agent_lab/repl.py` — Typer CLI subcommands and classic piped REPL
- `src/agent_lab/tools/` — Workspace-bounded tools: `fs.py` (read-only), `edit.py` (`write_file` / `edit_file` with unified diff & LF/CRLF/BOM preservation), `shell.py` (async `run_shell` with risk classification & process-tree cleanup)
- `src/agent_lab/capabilities.py`, `rules.py`, `skills.py`, `plugins/`, `mcp_client.py` — Modular capabilities, `AGENTS.md` discovery, on-demand `SKILL.md`, dynamic plugins, and native `MCPToolset`
- `src/agent_lab/compaction.py`, `storage.py`, `subagents.py`, `worktree.py`, `web.py`, `telemetry.py`, `evals.py` — Context compaction, SQLite session persistence, parallel read-only subagents, Git worktree isolation, local Starlette SSE Web UI, OpenTelemetry tracing, and SWE-bench Lite eval harness
- `plugins/` & `skills/` — Built-in plugins (`git_helper.py`) and skills (`code-review/SKILL.md`), bundled into wheels via Hatch `force-include` into `agent_lab/_builtin/`
- `scripts/` — SWE-bench Lite dataset exporter and batch patch runner
- `tests/` — Deterministic offline pytest suite (`100+` tests)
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
