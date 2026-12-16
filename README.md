<p align="center">
  <h1 align="center">🐶 contione (mini-pup)</h1>
  <p align="center">
    <em>A strongly-typed, capability-driven Python coding agent in ~5,000 lines on top of <code>pydantic-ai</code> &amp; <code>pydantic-ai-pax</code>.</em>
  </p>
  <p align="center">
    <a href="https://contione.github.io/pydantic-agent-lab/">
      <img src="https://img.shields.io/badge/%F0%9F%8C%90-21--Day_Dashboard-0ea5e9?style=for-the-badge" alt="Dashboard" />
    </a>
    <a href="https://github.com/contione/pydantic-agent-lab/actions/workflows/ci.yml">
      <img src="https://img.shields.io/badge/CI-Python_3.11%20|%203.12%20|%203.13-22c55e?style=for-the-badge" alt="CI" />
    </a>
    <a href="https://github.com/contione/pydantic-agent-lab/releases/tag/v1.0.0">
      <img src="https://img.shields.io/badge/Release-v1.0.0-8b5cf6?style=for-the-badge" alt="Release v1.0.0" />
    </a>
    <img src="https://img.shields.io/badge/Pydantic_AI-v2_+_Pax-e92063?style=for-the-badge" alt="Pydantic AI v2 + Pax" />
  </p>
</p>

---

## Table of Contents

- [What is this?](#what-is-this)
- [Quick Start](#quick-start)
- [Key Results](#key-results)
- [Roadmap](#roadmap)
- [Architecture & Capabilities](#architecture--capabilities)
- [Repository Structure](#repository-structure)
- [API Providers & Model Routing](#api-providers--model-routing)
- [CLI Usage Reference](#cli-usage-reference)
- [SWE-bench Lite Evaluation](#swe-bench-lite-evaluation)

---

## What is this?

**`contione`** (`mini-pup`) is a clean, readable, production-minded Python Coding Agent built over a 21-day iterative roadmap on top of the **Pydantic AI** stack (`pydantic-ai` v2 + `pydantic-ai-pax`):

- **Framework-first (~5,038 lines across 27 modules)** — Delegates provider inference (`infer_model`), model fallback (`FallbackModel`), MCP (`MCPToolset`), composable capabilities (`AbstractCapability`), OpenTelemetry (`Agent.instrument_all`), and streaming terminal UI (`pydantic-ai-pax`) directly to official primitives instead of reinventing infrastructure.
- **Full Coding Agent Loop** — Read/search workspace files, exact search/replace unified-diff editing, guarded async shell execution with `ApprovalRequired` HITL confirmation, SQLite session persistence, auto-compaction, `AGENTS.md` rule injection, `SKILL.md` on-demand skills, parallel read-only subagents, Git worktree sandboxing, and local SSE Web UI.
- **Reproducible Evaluation** — Ships with an automated 10-task coding eval suite (`mini-pup eval`) and a resumable SWE-bench Lite patch generator + GitHub Actions Docker workflow.

---

## Quick Start

Run directly with `uvx` (zero clone) or install globally:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."     # default model: deepseek:deepseek-v4-flash

# Option 1: PyPI (once published)
uvx contione                         # ephemeral launch -> Pax TUI
uv tool install contione             # global install -> run `contione` anywhere

# Option 2: Direct from GitHub (works immediately)
uvx --from git+https://github.com/contione/pydantic-agent-lab.git contione
uv tool install git+https://github.com/contione/pydantic-agent-lab.git
contione
```

Or develop locally:

```powershell
git clone https://github.com/contione/pydantic-agent-lab.git
cd pydantic-agent-lab
uv sync --extra dev
uv run contione
```

---

## Key Results

All live evaluations below were run with **`mini-pup v1.0.0`** using **`deepseek:deepseek-v4-flash`** (no ground-truth test leakage):

### 1. Summary Scorecard

| Benchmark | Scope | Core Size | Submitted | Resolved | Pass@1 Rate | Evidence |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Official SWE-bench Lite (Docker Harness)** | First 10 official instances (`astropy` ×6, `django` ×4) in isolated Linux Docker containers | 27 modules (~5,038 LOC) | 10 | **9** | **90.0%** | [Actions Run #49823349622](https://github.com/contione/pydantic-agent-lab/actions/runs/49823349622) · [JSON Report](docs/evals/swebench_lite_docker_10_report.json) |
| **SWE-bench Lite (Local Pure-Python Sample)** | 5 modern Python 3.11+ instances (`flask` ×3, `pytest` ×2) verified via official `test_patch` | 27 modules (~5,038 LOC) | 5 | **4** | **80.0%** | [Sample Predictions](docs/evals/swebench_lite_sample_predictions.jsonl) |
| **Built-in Coding Eval** (`contione eval`) | 10 multi-category tasks (multi-file fix, API migration, LRU, parser debug, SQLi audit) | 27 modules (~5,038 LOC) | 10 | **10** | **100.0%** | [v1.0.0 Eval JSON](docs/evals/v1.0.0-eval-report.json) (6.63s avg / `$0.0083` total) |

### 2. Official SWE-bench Lite Docker Harness Breakdown (9 / 10 = 90.0%)

Executed end-to-end on GitHub Actions (`ubuntu-latest` Docker) via [`swebench.harness.run_evaluation`](https://github.com/contione/pydantic-agent-lab/actions/runs/49823349622) with **0 empty patches, 0 infra failures, 0 errors** ([full JSON report](docs/evals/swebench_lite_docker_10_report.json)):

| Instance ID | Repository | Docker Harness Result |
| :--- | :--- | :---: |
| `astropy__astropy-12907` | `astropy/astropy` | **RESOLVED** ✅ |
| `astropy__astropy-14182` | `astropy/astropy` | **RESOLVED** ✅ |
| `astropy__astropy-14365` | `astropy/astropy` | **RESOLVED** ✅ |
| `astropy__astropy-14995` | `astropy/astropy` | **RESOLVED** ✅ |
| `astropy__astropy-6938` | `astropy/astropy` | **RESOLVED** ✅ |
| `astropy__astropy-7746` | `astropy/astropy` | UNRESOLVED ❌ |
| `django__django-10914` | `django/django` | **RESOLVED** ✅ |
| `django__django-10924` | `django/django` | **RESOLVED** ✅ |
| `django__django-11001` | `django/django` | **RESOLVED** ✅ |
| `django__django-11019` | `django/django` | **RESOLVED** ✅ |

---

## Roadmap

- [x] **Phase 1 (Days 1–5)** — `pydantic-ai` core, layered TOML config + `infer_model`, block-committed streaming Markdown, typed `CodeIntent` + `WorkspaceDeps`, interactive REPL
- [x] **Phase 2 (Days 6–11)** — Read-only FS tools, exact search/replace unified-diff editing, guarded async `run_shell` + HITL approval, SQLite session persistence, auto-compaction, `FallbackModel` + `/usage`
- [x] **Phase 3 (Days 12–16)** — Upward `AGENTS.md` rule injection, `SKILL.md` on-demand skills, native `MCPToolset` (stdio/HTTP), parallel read-only subagents, 6 composable `AbstractCapability` modules
- [x] **Phase 4 (Days 17–21)** — Dynamic plugin loader, Git worktree sandbox (`--worktree`), 10-task Eval harness, OpenTelemetry tracing (`--trace`), Starlette/SSE Web UI, `v1.0.0` release
- [x] **TUI & Harness Upgrade** — Official `pydantic-ai-pax` TUI integration (`mini-pup chat` + `pax --agent`), `ApprovalRequired` native picker, 84% test coverage across 83 unit tests, 4/5 (80%) local SWE-bench Lite verification
- [ ] **Full SWE-bench Lite (300 instances)** — Triggerable via [`.github/workflows/swebench-lite.yml`](.github/workflows/swebench-lite.yml) on Docker-enabled Linux runners

---

## Architecture & Capabilities

`mini-pup` composes 6 native `pydantic-ai` `AbstractCapability[WorkspaceDeps]` modules (plus dynamic plugins & MCP toolsets) into a single strongly-typed `Agent[WorkspaceDeps, str]` shared across CLI, Pax TUI, Web UI, and Eval:

| Capability | Tools / Behavior |
| :--- | :--- |
| `WorkspaceRulesCapability` | Upward `AGENTS.md` discovery + workspace metadata + `SKILL.md` index injection |
| `ReadonlyFilesystemCapability` | `list_dir`, `read_file`, `grep_search` (with workspace path-traversal guard) |
| `WriteFilesystemCapability` | `write_file`, `edit_file` (unique-match guard + unified diff output) |
| `ShellCapability` | Async `run_shell` (command risk classifier, timeout reap, `ApprovalRequired` HITL) |
| `SkillsCapability` | On-demand `load_skill` for progressive disclosure of `SKILL.md` guides |
| `SubagentsCapability` | `delegate_task`, `delegate_parallel_tasks` (isolated read-only research subagents) |

Detailed comparison with `pydantic-ai-pax` / `pydantic-ai-harness`: [`docs/architecture-pax-comparison.md`](docs/architecture-pax-comparison.md).

---

## Repository Structure

```text
pydantic-agent-lab/
├── .github/workflows/
│   ├── ci.yml                      # Python 3.11 / 3.12 / 3.13 matrix: ruff + pytest --cov
│   └── swebench-lite.yml           # One-click SWE-bench Lite Docker evaluation workflow
├── docs/
│   ├── days/day-01.md .. day-22.md # Complete daily engineering logs
│   ├── evals/                      # v1.0.0 Eval JSON + SWE-bench Lite predictions JSONL
│   ├── architecture-pax-comparison.md
│   └── swebench-lite-runbook.md    # Step-by-step local Docker / WSL2 SWE-bench guide
├── scripts/
│   ├── export_swe_bench_lite.py    # Export princeton-nlp/SWE-bench_Lite to JSONL
│   └── run_swebench_lite.py        # Resumable mini-pup patch generator (--timeout / --limit)
├── skills/code-review/SKILL.md     # Built-in example skill
├── src/agent_lab/                  # 27 modules (~5,038 LOC, 84% test coverage, 0 type: ignore)
│   ├── agent.py                    # Core Agent factory & run_stream_events() loop
│   ├── capabilities.py             # 6 native AbstractCapability[WorkspaceDeps] modules
│   ├── cli.py                      # Typer CLI entrypoint (mini-pup)
│   ├── compaction.py               # tiktoken window budget & auto-compaction
│   ├── config.py                   # Layered TOML config & SecretStr masking
│   ├── deps.py                     # WorkspaceDeps DI container & permission modes
│   ├── evals.py                    # 10-task Eval harness & SWE-bench Lite adapter
│   ├── intent.py                   # Typed CodeIntent classifier + output_validator
│   ├── mcp_client.py               # Native MCPToolset (Stdio / StreamableHTTP)
│   ├── model_factory.py            # infer_model() + chain: FallbackModel factory
│   ├── pax_entry.py                # Official Pydantic AI Pax TUI & BYOA entrypoint
│   ├── repl.py                     # Classic scriptable REPL & slash-command router
│   ├── rules.py                    # Upward AGENTS.md discovery
│   ├── skills.py                   # SKILL.md YAML frontmatter index & loader
│   ├── storage.py                  # SQLite session store (ModelMessagesTypeAdapter)
│   ├── subagents.py                # Parallel read-only research subagent
│   ├── telemetry.py                # OpenTelemetry tracing & span tree renderer
│   ├── ui.py                       # Shared Rich Markdown / diff / table helpers
│   ├── web.py                      # Starlette + SSE local Web UI
│   ├── worktree.py                 # Isolated Git worktree sandbox
│   ├── plugins/                    # Dynamic plugin loader + built-in git_helper
│   └── tools/                      # fs.py / edit.py / shell.py
└── tests/                          # 83 unit, integration, MCP, OTel & eval tests
```

---

## API Providers & Model Routing

Built-in providers delegate directly to `pydantic_ai.models.infer_model()`. Pass `-m <provider>:<model_id>` or configure defaults in `~/.mini_pup/config.toml`:

| Provider | Example `-m` Spec | Required Env Var |
| :--- | :--- | :--- |
| **DeepSeek (Default)** | `deepseek:deepseek-v4-flash` | `DEEPSEEK_API_KEY` |
| **OpenAI** | `openai:gpt-4.1-mini` / `openai-chat:gpt-4.1-mini` | `OPENAI_API_KEY` |
| **Anthropic** | `anthropic:claude-sonnet-4-5` | `ANTHROPIC_API_KEY` |
| **Moonshot** | `moonshotai:kimi-k2.5` | `MOONSHOTAI_API_KEY` |
| **Fallback Chain** | `chain:deepseek:deepseek-v4-flash,openai-chat:gpt-4.1-mini` | Both provider keys |

---

## CLI Usage Reference

| Task | Command | Notes |
| :--- | :--- | :--- |
| **Interactive Pax TUI (Recommended)** | `uv run mini-pup chat` | Official `pydantic-ai-pax` TUI with `/` completion, bottom toolbar, `ApprovalRequired` picker |
| **Resume Session** | `uv run mini-pup chat --resume` | Restores saved conversation history |
| **Switch Model / Permission** | `uv run mini-pup chat -m anthropic:claude-sonnet-4-5 -p full` | `-p`: `read-only`, `ask` (default), `full` |
| **Classic Scriptable REPL** | `uv run mini-pup chat --ui classic` | Lightweight Rich REPL for pipes / non-TTY |
| **Official Pax CLI (BYOA + Web)** | `uv run pax --agent agent_lab.pax_entry:build_agent --web` | Mounts `mini-pup` directly into Pax CLI / Web UI |
| **Single-Turn Prompt** | `uv run mini-pup ask "Explain agent.py architecture"` | Streams Markdown + multi-step tool calls |
| **Isolated Worktree + OTel Trace** | `uv run mini-pup ask "Fix bug in calc.py" --worktree --trace` | Edits in a temporary Git worktree & prints span tree |
| **Local SSE Web UI** | `uv run mini-pup web --host 127.0.0.1 --port 8765` | Minimal Starlette + SSE browser chat |
| **Run 10-Task Eval Suite** | `uv run mini-pup eval -m deepseek:deepseek-v4-flash --out report.json` | Computes Pass@1, avg latency, tokens & cost |
| **Typed Intent Classification** | `uv run mini-pup classify "Refactor config.py" --json` | Returns structured `CodeIntent` |
| **Inspect Status / Config** | `uv run mini-pup status` / `models` / `sessions` / `mcp` / `plugins` | Lists runtime metadata and extensions |

---

## SWE-bench Lite Evaluation

- **Option A — One-Click GitHub Actions (No Local Docker Needed)**:
  Open **Actions → `SWE-bench Lite Eval (Docker)` → Run workflow** with `DEEPSEEK_API_KEY` configured in repo secrets ([`.github/workflows/swebench-lite.yml`](.github/workflows/swebench-lite.yml)).
- **Option B — Local Linux / macOS / WSL2 with Docker** (full step-by-step guide in [`docs/swebench-lite-runbook.md`](docs/swebench-lite-runbook.md)):

```bash
# 1. Export official SWE-bench Lite dataset
uv run python scripts/export_swe_bench_lite.py --out swe_bench_lite.jsonl

# 2. Generate patches with mini-pup (resumable, per-instance timeout)
uv run python scripts/run_swebench_lite.py \
  --dataset swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --limit 10 \
  --timeout 180 \
  --out docs/evals/swebench_lite_sample_predictions.jsonl

# 3. Score with official SWE-bench Docker harness
python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Lite \
  --predictions_path docs/evals/swebench_lite_sample_predictions.jsonl \
  --max_workers 4 \
  --run_id mini-pup-v1.0.0
```
