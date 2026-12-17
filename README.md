<p align="center">
  <h1 align="center">contione</h1>
  <p align="center">
    <em>A strongly-typed, capability-driven Python coding agent in ~5,000 lines — built on <code>pydantic-ai</code> &amp; <code>pydantic-ai-pax</code>.</em>
  </p>
  <p align="center">
    <a href="https://pypi.org/project/contione/">
      <img src="https://img.shields.io/pypi/v/contione?style=for-the-badge&color=0ea5e9" alt="PyPI" />
    </a>
    <a href="https://github.com/contione/pydantic-agent-lab/actions/workflows/ci.yml">
      <img src="https://img.shields.io/badge/Python-3.11%20|%203.12%20|%203.13-22c55e?style=for-the-badge" alt="Python" />
    </a>
    <a href="https://github.com/contione/pydantic-agent-lab/actions/runs/49846563664">
      <img src="https://img.shields.io/badge/SWE--bench_Lite-95%2F100_(95%25)-8b5cf6?style=for-the-badge" alt="SWE-bench Lite 95/100" />
    </a>
    <img src="https://img.shields.io/badge/License-MIT-eab308?style=for-the-badge" alt="License: MIT" />
  </p>
</p>

---

## Quick Start

```bash
export DEEPSEEK_API_KEY="sk-..."   # default model: deepseek:deepseek-v4-flash

# Run immediately with uvx (no install required)
uvx contione

# Or install globally and run `contione` anywhere
uv tool install contione
contione
```

---

## Key Results

Evaluated with `contione` (`deepseek:deepseek-v4-flash`, 27 modules / ~5,038 LOC, zero test leakage):

| Benchmark | Scope | Submitted | Resolved | Pass@1 | Evidence |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **SWE-bench Lite (Official Docker — 100)** | First 100 official instances (`astropy` ×6, `django` ×94) | 100 | **95** | **95.0%** | [Actions #49846563664](https://github.com/contione/pydantic-agent-lab/actions/runs/49846563664) · [Report](docs/evals/swebench_lite_docker_100_report.json) · [Patches](docs/evals/swebench_lite_100_predictions.jsonl) |
| **SWE-bench Lite (Official Docker — 10)** | First 10 official instances (`astropy` ×6, `django` ×4) | 10 | **9** | **90.0%** | [Actions #49823349622](https://github.com/contione/pydantic-agent-lab/actions/runs/49823349622) · [Report](docs/evals/swebench_lite_docker_10_report.json) |
| **SWE-bench Lite (Local Pure-Python)** | 5 modern Python 3.11+ instances (`flask` ×3, `pytest` ×2) | 5 | **4** | **80.0%** | [Predictions](docs/evals/swebench_lite_sample_predictions.jsonl) |
| **Built-in Coding Eval** (`contione eval`) | 10 multi-category tasks (multi-file fix, migration, LRU, parser, SQLi) | 10 | **10** | **100.0%** | [Eval JSON](docs/evals/v1.0.0-eval-report.json) (6.63s avg / `$0.0083`) |

<details>
<summary>Official SWE-bench Lite 100-instance Docker breakdown (95 / 100 resolved, 0 errors)</summary>

- **Astropy**: **5 / 6 (83.3%)** resolved
- **Django**: **90 / 94 (95.7%)** resolved
- **Unresolved (5)**: `astropy__astropy-7746`, `django__django-12308`, `django__django-13321`, `django__django-13401`, `django__django-15202`
- **Errors / Empty patches**: **0**
- Full 100-instance JSON report: [`docs/evals/swebench_lite_docker_100_report.json`](docs/evals/swebench_lite_docker_100_report.json)

</details>

---

## Architecture

`contione` composes 6 native `pydantic-ai` `AbstractCapability[WorkspaceDeps]` modules into a single typed `Agent[WorkspaceDeps, str]`, shared across the **Pax TUI**, **single-turn CLI**, **SSE Web UI**, and **Eval harness**:

| Capability | Responsibility |
| :--- | :--- |
| `WorkspaceRulesCapability` | Upward `AGENTS.md` rule discovery, workspace metadata, and `SKILL.md` index injection |
| `ReadonlyFilesystemCapability` | `list_dir`, `read_file`, `grep_search` with path-traversal guards |
| `WriteFilesystemCapability` | `write_file`, `edit_file` with exact-match validation and unified diff output |
| `ShellCapability` | Async `run_shell` with risk classification, timeouts, and native `ApprovalRequired` HITL |
| `SkillsCapability` | On-demand `load_skill` for progressive disclosure of `SKILL.md` guides |
| `SubagentsCapability` | Parallel isolated read-only research subagents (`delegate_task`, `delegate_parallel_tasks`) |

Extensions: native `MCPToolset` (stdio / Streamable HTTP), dynamic Python plugins, Git worktree sandboxing (`--worktree`), SQLite session persistence, auto-compaction, `FallbackModel` chains, and OpenTelemetry tracing (`--trace`).

---

## Providers & Model Routing

Delegates directly to `pydantic_ai.models.infer_model()`. Pass `-m <provider>:<model_id>` or configure `~/.mini_pup/config.toml`:

| Provider | Example `-m` Spec | Env Var |
| :--- | :--- | :--- |
| **DeepSeek** *(default)* | `deepseek:deepseek-v4-flash` | `DEEPSEEK_API_KEY` |
| **OpenAI** | `openai:gpt-4.1-mini` / `openai-chat:gpt-4.1-mini` | `OPENAI_API_KEY` |
| **Anthropic** | `anthropic:claude-sonnet-4-5` | `ANTHROPIC_API_KEY` |
| **Moonshot** | `moonshotai:kimi-k2.5` | `MOONSHOTAI_API_KEY` |
| **Fallback Chain** | `chain:deepseek:deepseek-v4-flash,openai-chat:gpt-4.1-mini` | Both keys |

---

## CLI Reference

| Command | Description |
| :--- | :--- |
| `contione` | Launch interactive Pydantic AI Pax TUI (default) |
| `contione chat --resume <id>` | Resume a saved session (`--ui classic` for piped REPL) |
| `contione ask "<prompt>"` | Single-turn streaming execution (`--worktree`, `--trace`, `-m`, `-p`) |
| `contione web` | Start minimal local Starlette + SSE web UI |
| `contione eval -m <spec>` | Run 10-task coding benchmark and emit Pass@1 / cost JSON |
| `contione classify "<prompt>"` | Classify coding intent into typed `CodeIntent` (`--json`) |
| `contione status \| models \| sessions \| mcp \| plugins` | Inspect runtime status, models, sessions, MCP servers, and plugins |
| `pax --agent agent_lab.pax_entry:build_agent --web` | Mount `contione` directly inside official Pax CLI / Web UI |

---

## SWE-bench Lite Evaluation

- **GitHub Actions (One-Click Docker)**: Trigger **Actions → `SWE-bench Lite Eval (Docker)`** with `DEEPSEEK_API_KEY` configured in repo secrets ([`.github/workflows/swebench-lite.yml`](.github/workflows/swebench-lite.yml)).
- **Local Docker / WSL2** (full runbook in [`docs/swebench-lite-runbook.md`](docs/swebench-lite-runbook.md)):

```bash
uv run python scripts/export_swe_bench_lite.py --out swe_bench_lite.jsonl
uv run python scripts/run_swebench_lite.py \
  --dataset swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --limit 10 --timeout 180 \
  --out predictions.jsonl
python -m swebench.harness.run_evaluation \
  --dataset_name SWE-bench/SWE-bench_Lite \
  --predictions_path predictions.jsonl \
  --max_workers 4 --run_id contione-eval
```

---

## Development

```bash
git clone https://github.com/contione/pydantic-agent-lab.git
cd pydantic-agent-lab
uv sync --extra dev
uv run ruff check .
uv run pytest -v --cov=agent_lab
```

Daily engineering notes & architecture docs live in [`docs/`](docs/).
