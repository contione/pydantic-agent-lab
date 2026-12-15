# Day 21 — `mini-pup v1.0.0` 正式发布：Web UI (SSE)、CI/CD、SWE-bench Lite Runner 与 21 天终局验收

> **分支**：`feat/day-21-v1-release`  
> **发布版本**：`v1.0.0`  
> **评测产物**：[`docs/evals/v1.0.0-eval-report.json`](../evals/v1.0.0-eval-report.json)

---

## 1. 本日目标与具体实现

Day 21 是整个 21 天 Coding Agent 实战计划的收官日，目标是把前 20 天构建的核心引擎、工具箱、生态协议与工程能力打磨成可安装、可测试、可展示、可复现评测的 **`mini-pup v1.0.0` 正式版**：

1. **Starlette + SSE 本地 Web UI (`mini-pup web`)**：复用 `.venv` 中 `pydantic-ai` 生态自带的 `starlette` 与 `uvicorn`（零新增运行时依赖），提供单页流式对话界面，实时推送 `delta`、`tool`、`done`、`error` 四类 SSE 事件。
2. **SWE-bench Lite 自动化 Patch 生成器 (`scripts/run_swebench_lite.py`)**：对接 Day 19 的 `swebench_lite` 适配器与 Day 18 的隔离 Git Worktree，自动为 SWE-bench Lite 数据集批量运行 `mini-pup` 并输出官方 `swebench.harness.run_evaluation` 所需的 `predictions.jsonl`。
3. **GitHub Actions CI (`.github/workflows/ci.yml`)**：在 `push` 与 `pull_request` 上自动执行 `uv sync --extra dev`、`uv run ruff check .` 与 `uv run pytest -v`。
4. **v1.0.0 打包与文档收官**：将版本号升级至 `1.0.0`，全面更新 `README.md`，并在 `deepseek:deepseek-v4-flash` 上执行终版活体 Eval 基准评测，保存 JSON 报告产物。

---

## 2. 新增 / 修改文件清单与核心说明

| 文件路径 | 变更 | 职责与关键代码说明 |
| :--- | :--- | :--- |
| `src/agent_lab/web.py` | 新增 | 基于 `Starlette` + `StreamingResponse` 实现 `/health`、`GET /`（内联极简暗色终端风格 HTML/JS SSE 前端）、`POST /api/chat`（将 `ask_stream()` 的文本增量与工具调用事件封装为 `data: {...}\n\n` SSE 流）。 |
| `scripts/run_swebench_lite.py` | 新增 | SWE-bench Lite 批处理脚本：读取 JSONL 数据集，检出指定 `base_commit` 到隔离工作区，调用 `mini-pup` Agent 生成修改并提取 `git diff` 写入标准 `predictions.jsonl`。 |
| `.github/workflows/ci.yml` | 新增 | GitHub Actions 持续集成工作流（Python 3.12 + `astral-sh/setup-uv` + `ruff check .` + `pytest -v`）。 |
| `pyproject.toml` & `src/agent_lab/__init__.py` | 修改 | 版本号由 `0.1.0` 升级至 `1.0.0`，支持 `uv tool install .` 全局安装。 |
| `src/agent_lab/cli.py` | 修改 | 更新 `mini-pup status` 为 `Day 21 — v1.0.0 Release Complete`，新增 `mini-pup web [--host --port -m -w -p -c]` 子命令。 |
| `tests/test_day21_web_and_release.py` | 新增 | 校验 `__version__ == "1.0.0"`，并通过 `starlette.testclient.TestClient` 验证 `/health`、`/` 与 `/api/chat` 的真实分块 SSE 流式响应与 `done` 事件。 |
| `README.md` | 修改 | 更新为 `v1.0.0` 终版文档，涵盖完整命令参考、目录结构与 SWE-bench Lite 运行指南。 |
| `docs/evals/v1.0.0-eval-report.json` | 新增 | `v1.0.0` 版本在 `deepseek:deepseek-v4-flash` 上的活体 Eval 评测报告 JSON。 |

---

## 3. 核心概念与框架 API 解析

- **Framework-first 复用 `ask_stream()` 作为多端唯一引擎**：
  - CLI (`mini-pup ask`)、REPL (`mini-pup chat`) 与 Web UI (`mini-pup web`) 共享同一套 `ask_stream()` 异步事件流回调接口（`on_delta` / `on_tool_call` / `on_tool_result`），无需为 Web 端另写 Agent 执行逻辑。
  - 在 `web.py` 中利用 `asyncio.Queue` 将 `ask_stream()` 的异步回调桥接为 Starlette `StreamingResponse(..., media_type="text/event-stream")` 的异步生成器，实现低延迟逐 token 推送。
- **ASGI 无服务端口测试 (`starlette.testclient.TestClient`)**：
  - 单测直接在内存中驱动 ASGI 应用，验证 HTTP 状态码、SSE `Content-Type: text/event-stream` 以及逐块 `delta` 拼接后的完整输出，快速且完全离线确定性。

---

## 4. 本地测试、活体 Eval 与 SWE-bench Lite 验收报告

### 4.1 离线质量门禁
- `uv run ruff check .`：**All checks passed!**（0 errors, 0 warnings）
- `uv run pytest -v`：**77 passed in 18.50s**（覆盖 Day 1 – Day 21 全部单元测试、MCP 真实 stdio 进程集成测试、Worktree 沙箱测试、OTel Span 追踪测试与 Web SSE 测试）
- `uv run mini-pup status`：正确输出 `mini-pup v1.0.0`
- `uv run python scripts/run_swebench_lite.py --help`：参数解析正常

### 4.2 `v1.0.0` 活体 Coding Agent Eval 基准评测（10 题升级版，`deepseek:deepseek-v4-flash`）

执行命令：
```powershell
uv run mini-pup eval -m deepseek:deepseek-v4-flash --out docs/evals/v1.0.0-eval-report.json
```

| Task ID | Category | Result | Latency | Total Tokens | Cost (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `read-architecture-secret` | `read_code` | **PASS** | 1.43s | 6,879 | `$0.000352` |
| `fix-divide-bug` | `fix_bug` | **PASS** | 6.21s | 18,973 | `$0.000676` |
| `write-unit-test` | `write_test` | **PASS** | 5.95s | 15,087 | `$0.000656` |
| `refactor-add-default` | `refactor` | **PASS** | 6.13s | 19,304 | `$0.000673` |
| `grep-and-count` | `tool_accuracy` | **PASS** | 1.12s | 6,887 | `$0.000350` |
| `multi-file-pricing-bug` | `multi_file_fix` | **PASS** | 11.65s | 23,391 | `$0.001354` |
| `api-signature-migration` | `multi_file_refactor` | **PASS** | 7.86s | 26,712 | `$0.001200` |
| `lru-cache-edge-cases` | `algorithm` | **PASS** | 7.58s | 21,129 | `$0.000987` |
| `error-recovery-parser` | `debug_recovery` | **PASS** | 11.41s | 27,291 | `$0.001250` |
| `security-audit-sqli` | `security_review` | **PASS** | 6.99s | 19,951 | `$0.000822` |
| **汇总 (Pass@1)** | **10 Tasks** | **10/10 (100.0%)** | **Avg 6.63s** | **185,604** | **`$0.008321`** |

### 4.3 官方 SWE-bench Lite 真题实测与 Docker Harness 说明

使用 [`scripts/run_swebench_lite.py`](../../scripts/run_swebench_lite.py) 驱动 `mini-pup`（`deepseek:deepseek-v4-flash`）独立求解 3 道官方 SWE-bench Lite 真题（无任何官方答案泄露），并用官方 `test_patch` 进行本地 `FAIL_TO_PASS` 验证（补丁记录见 [`docs/evals/swebench_lite_sample_predictions.jsonl`](../evals/swebench_lite_sample_predictions.jsonl)）：

| Instance ID | Repo | 无补丁基线 | `mini-pup` 补丁验证结果 | Diff 大小 |
| :--- | :--- | :---: | :---: | :---: |
| **`pytest-dev__pytest-11143`** | `pytest-dev/pytest` | FAIL (`rc=1`) | **PASS** (`1 passed in 0.36s`) | 557 chars |
| **`pytest-dev__pytest-11148`** | `pytest-dev/pytest` | FAIL (`rc=1`) | **PASS** (`2 passed in 0.89s`) | 1,426 chars |
| **`pytest-dev__pytest-7432`** | `pytest-dev/pytest` | 需 Py3.8 Docker | **Patch Generated**（与 gold patch 语义一致） | 1,826 chars |

- 本地可运行纯 Python 真题实测通过：**2 / 2（100.0% `FAIL → PASS`）**。
- 全量 300 题官方 Docker 评测：因本机 Windows 无 Docker / WSL2，已交付 **GitHub Actions 一键 Docker 评测工作流**（[`.github/workflows/swebench-lite.yml`](../../.github/workflows/swebench-lite.yml)），在 `ubuntu-latest` 配置 `DEEPSEEK_API_KEY` Secret 即可一键跑出官方全量 Resolved Rate。

本项目已完整交付 SWE-bench Lite 端到端适配层（`src/agent_lab/evals.py`）与自动化批处理脚本（`scripts/run_swebench_lite.py`），在任意具备 Docker 环境的 Linux/macOS/WSL2 机器上可执行以下命令完成官方 300 实例打分：

```bash
# Step 1: 使用 mini-pup 生成标准 predictions.jsonl
uv run python scripts/run_swebench_lite.py \
  --dataset path/to/swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --out docs/evals/swebench_predictions.jsonl

# Step 2: 运行官方 SWE-bench Lite Docker 评测 harness
python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Lite \
  --predictions_path docs/evals/swebench_predictions.jsonl \
  --max_workers 4 \
  --run_id mini-pup-v1.0.0
```

---

## 5. 21 天完整迭代总览

| Day | PR | 主题 | 核心架构与产出 |
| :---: | :---: | :--- | :--- |
| 01 | #1 | First Agent | `pydantic-ai` 最小 `mini-pup ask` 与 `TestModel` 离线单测 |
| 02 | #2 | Model Factory | 分层 TOML + `SecretStr` + 委托 `infer_model()` 多 Provider 工厂 |
| 03 | #3 | Streaming UI | 异步流式 + `_MarkdownBlockSplitter` 无重复原生 Markdown 渲染 |
| 04 | #4 | Structured Deps | `WorkspaceDeps`、`CodeIntent`、`@agent.output_validator` (`ModelRetry`) |
| 05 | #5 | Interactive REPL | `mini-pup chat`、`message_history`、`/model` 热切换、`/cost` (`genai-prices`) |
| 06 | #6 | Read-Only Tools | `list_dir` / `read_file` / `grep_search` + `run_stream_events()` |
| 07 | #7 | Diff Edit Tools | `write_file` / `edit_file` + 唯一性校验 + 彩色 `unified_diff` 面板 |
| 08 | #8 | Shell & HITL | 异步 `run_shell`、危险命令分类与 HITL 审批回调 |
| 09 | #9 | SQLite Sessions | `ModelMessagesTypeAdapter` 持久化、`/sessions`、`/resume`、`--resume` |
| 10 | #10 | Context Compaction | `tiktoken` + 窗口追踪、`/context`、`/compact`、80% 自动摘要压缩 |
| 11 | #11 | Fallback & Usage | `chain:` `FallbackModel` 自动降级、`/usage` 逐轮用量表 |
| 12 | #12 | `AGENTS.md` Rules | 向上递归发现 `AGENTS.md` 动态注入与 `/system_prompt` |
| 13 | #13 | Skills System | `SKILL.md` YAML frontmatter 索引与 `load_skill` 按需加载 |
| 14 | #14 | MCP Client | `pydantic-ai` v2 原生 `MCPToolset` (`StdioTransport` / `StreamableHttpTransport`) |
| 15 | #15 | Subagents | 只读 Research Subagent + `asyncio.gather` 并行委派与 `ctx.usage` 汇总 |
| 16 | #16 | Capability Architecture | 6 个原生 `AbstractCapability[WorkspaceDeps]` 组合重构 + Pax 架构对比 |
| 17 | #17 | Plugin System | 动态插件发现加载器 `PluginManager` 与内置 `git_helper` 插件 |
| 18 | #18 | Worktree Sandbox | Git Worktree 隔离沙箱（`--worktree` / `--keep-worktree`） |
| 19 | #19 | Eval & SWE-bench | 5 题本地 Coding Eval 框架 + SWE-bench Lite JSONL 适配器 |
| 20 | #20 | OTel Tracing | `opentelemetry-sdk` + `Agent.instrument_all()` + `--trace` 链路树 |
| 21 | #21 | `v1.0.0` Release | Starlette/SSE Web UI、GitHub Actions CI、SWE-bench Runner、`v1.0.0` 发布 |
