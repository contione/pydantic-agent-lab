# 🐶 Pydantic Agent Lab (`mini-pup` v1.0.0)

> **21 天深度精通实战成果**：基于 `pydantic-ai` v2 + `pydantic-ai-pax`（Code Puppy 1.0 同源技术栈）打造的强类型迷你终端 Coding Agent（`mini-pup`）。

🌐 **交互式学习路线 & 打卡看板（GitHub Pages）**：https://contione.github.io/pydantic-agent-lab/

---

## 🎯 v1.0.0 核心能力清单

- **核心运行时与多模型**：分层 TOML 配置 + `SecretStr` 凭据隔离、委托 `pydantic_ai.models.infer_model()` 的多 Provider 适配、`chain:` 多模型 `FallbackModel` 自动降级、结构化意图分类（`CodeIntent`）
- **官方 Pax 同款终端 UI**：`mini-pup chat` 默认接入 `pydantic-ai-pax`（`/` 命令补全、`termflow-md` 流式渲染、底部状态栏、`ApprovalRequired` 交互式审批选择器），并支持 `pax --agent` 与 `--web`
- **Coding Agent 工具箱**：只读文件系统工具（`list_dir` / `read_file` / `grep_search` + 路径穿越防护）、精准 Diff 编辑（`write_file` / `edit_file` + 彩色 unified diff 面板）、异步 `run_shell` + 危险命令分类与 HITL 审批
- **会话与上下文管理**：SQLite 持久化会话（`/sessions`、`/resume`、`--resume`）、`tiktoken` + 模型窗口自动上下文摘要压缩（`/context`、`/compact`、80% 自动触发）、`/usage` 与 `/cost`（`genai-prices`）
- **主流生态协议**：向上递归发现 `AGENTS.md` 项目规则注入、`SKILL.md` 技能索引与按需加载、原生 `MCPToolset`（stdio / Streamable HTTP）、只读并行 Research Subagent 委派
- **生产级工程化**：6 个原生 `AbstractCapability[WorkspaceDeps]` 插件化组合、外部 Python 插件热发现、Git Worktree 隔离沙箱（`--worktree`）、OpenTelemetry 链路追踪（`--trace`）、Starlette + SSE 本地 Web UI（`mini-pup web`）、10 题 Coding Eval 基准评测与 SWE-bench Lite Docker 工作流

---

## 🚀 CLI 快速上手指南

### 1. 安装

```powershell
# 开发模式（克隆仓库后）
cd D:\AI\pydantic-agent-lab
uv sync --extra dev

# 或全局安装，在任意目录直接运行 mini-pup
uv tool install .
```

### 2. 配置模型 API Key

默认模型为 `deepseek:deepseek-v4-flash`，在终端设置环境变量即可（也可写入项目根目录 `.env` 或 `~/.mini_pup/config.toml`）：

```powershell
# PowerShell
$env:DEEPSEEK_API_KEY = "sk-..."

# 可选：使用其他模型时对应配置
$env:OPENAI_API_KEY = "sk-..."
$env:ANTHROPIC_API_KEY = "sk-ant-..."
```

### 3. 日常使用命令速查

| 场景 | 命令 | 说明 |
| :--- | :--- | :--- |
| **启动交互式 TUI（最常用）** | `uv run mini-pup chat` | 默认拉起官方 **Pydantic AI Pax / Code Puppy 同款终端 UI**（带 `/` 命令补全、底部状态栏、交互式审批、`Esc` 中断） |
| **恢复上次会话** | `uv run mini-pup chat --resume` | 恢复已保存的对话上下文 |
| **切换模型 / 权限启动** | `uv run mini-pup chat -m openai:gpt-4.1-mini -p full` | `-m` 指定模型；`-p` 可选 `read-only` / `ask`（默认）/ `full` |
| **回退经典轻量 REPL** | `uv run mini-pup chat --ui classic` | 管道脚本或极简环境下的纯 Rich REPL |
| **通过官方 Pax CLI 挂载** | `uv run pax --agent agent_lab.pax_entry:build_agent` | 直接用官方 `pax` 驱动 `mini-pup`，加 `--web` 可启动 Pax 网页端 |
| **单轮快速提问/改代码** | `uv run mini-pup ask "帮我解释 agent.py 的架构"` | 非交互单轮执行，支持流式 Markdown 与多步工具调用 |
| **隔离沙箱改代码 + 链路追踪** | `uv run mini-pup ask "修复 calc.py 的 bug" --worktree --trace` | `--worktree` 在临时 Git Worktree 中隔离修改；`--trace` 打印 OTel Span 树 |
| **启动本地 SSE 网页端** | `uv run mini-pup web --host 127.0.0.1 --port 8765` | 轻量 Starlette + SSE 本地 Web 对话界面 |
| **运行 10 题自动化评测** | `uv run mini-pup eval -m deepseek:deepseek-v4-flash --out docs/evals/v1.0.0-eval-report.json` | 在隔离临时目录运行 10 题 Coding Benchmark 并输出 Pass@1 / 延迟 / 成本 |
| **结构化意图分类** | `uv run mini-pup classify "帮我重构 config.py"` | 输出强类型 `CodeIntent`（加 `--json` 输出纯 JSON） |
| **查看状态与配置** | `uv run mini-pup status` / `models` / `sessions` / `mcp` / `plugins` | 查看版本、模型配置、历史会话、MCP Server 与插件列表 |

### 4. 常用全局参数

- `-m, --model <provider:model_id>`：指定模型，如 `deepseek:deepseek-v4-flash`、`anthropic:claude-sonnet-4-5`、`chain:deepseek:deepseek-v4-flash,openai-chat:gpt-4.1-mini`（自动降级链）
- `-p, --permission <mode>`：权限模式：`read-only`（只读）、`ask`（默认，危险/写/非安全命令需确认）、`full`（全自动，适合沙箱/Eval）
- `-w, --workspace <path>`：指定工作区根目录（默认当前目录）
- `-c, --config <path>`：指定自定义 TOML 配置文件

---

## 🧪 真实评测与 SWE-bench Lite 验证成绩

使用 `mini-pup`（默认模型 `deepseek:deepseek-v4-flash`）完成两层真实评测验证：

### 1. 自建 10 题 Coding Agent 基准评测
- **Pass@1**：**10 / 10（100.0%）**｜平均耗时 `6.63s`｜总成本 `$0.008321`（覆盖读码、单/跨文件 Bug 修复、跨文件 API 迁移、LRU 算法、解析器 Debug、SQL 注入安全修复）
- 报告产物：[`docs/evals/v1.0.0-eval-report.json`](docs/evals/v1.0.0-eval-report.json)

### 2. 官方 SWE-bench Lite 真题实测（无 Docker 本地验证）
使用 [`scripts/run_swebench_lite.py`](scripts/run_swebench_lite.py) 驱动 `mini-pup` 独立求解官方 [SWE-bench Lite](https://www.swebench.com/lite.html) 真题，并套用官方 `test_patch` 验收 `FAIL_TO_PASS` 测试（补丁产物：[`docs/evals/swebench_lite_sample_predictions.jsonl`](docs/evals/swebench_lite_sample_predictions.jsonl)）：

| 官方 SWE-bench Lite 题号 | 仓库 | 无补丁基线 | 应用 `mini-pup` 补丁后 | 说明 |
| :--- | :--- | :---: | :---: | :--- |
| **`pytest-dev__pytest-11143`** | `pytest-dev/pytest` | FAIL (`rc=1`) | **PASS** (`1 passed in 0.36s`) | 557 chars diff，通过官方 `FAIL_TO_PASS` 验收 |
| **`pytest-dev__pytest-11148`** | `pytest-dev/pytest` | FAIL (`rc=1`) | **PASS** (`2 passed in 0.89s`) | 1,426 chars diff，通过官方 `FAIL_TO_PASS` 验收 |
| **`pytest-dev__pytest-7432`** | `pytest-dev/pytest` | 需 Py3.8 Docker | **Patch Generated** (1,826 chars) | 已修复 `src/_pytest/skipping.py` 的 `runxfail` 逻辑（与官方 gold patch 语义一致；2020 年 pytest 5.x 测试集需 Docker 旧环境运行） |

> 本地可执行纯 Python 官方真题通过率：**2 / 2（100.0% `FAIL → PASS`）**。

### 3. 全量 300 题 SWE-bench Lite Docker 评测

> 📖 **本地（Docker / WSL2）一步步打分**：见 [`docs/swebench-lite-runbook.md`](docs/swebench-lite-runbook.md)（含数据集导出、可续跑的 `--resume`/`--timeout`、官方 harness 命令与结果字段说明）。

- **方式 A（推荐，免本地 Docker）**：在 GitHub 仓库的 **Actions → `SWE-bench Lite Eval (Docker)` → Run workflow** 中配置 `DEEPSEEK_API_KEY` Secret 即可一键在 `ubuntu-latest` Docker 环境跑出官方 SWE-bench Lite Resolved Rate 并下载产物（见 [`.github/workflows/swebench-lite.yml`](.github/workflows/swebench-lite.yml)）。
- **方式 B（本地 Linux/macOS/WSL2 Docker 环境）**：

```bash
# 1. 使用 mini-pup 在隔离仓库中生成标准 predictions.jsonl
uv run python scripts/run_swebench_lite.py \
  --dataset path/to/swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --limit 10 \
  --out docs/evals/swebench_predictions.jsonl

# 2. 运行官方 SWE-bench harness Docker 打分
python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Lite \
  --predictions_path docs/evals/swebench_predictions.jsonl \
  --max_workers 4 \
  --run_id mini-pup-v1.0.0
```

---

## 📂 目录结构

```text
pydantic-agent-lab/
├── .github/workflows/
│   ├── ci.yml                      # Python 3.11/3.12/3.13 矩阵 ruff + pytest --cov
│   └── swebench-lite.yml           # 一键触发 SWE-bench Lite Docker 评测
├── docs/
│   ├── days/day-01.md .. day-21.md # 21 天完整每日开发记录
│   ├── evals/                      # 评测报告产物
│   ├── swebench-lite-runbook.md    # SWE-bench Lite 本地（WSL2/Docker）打分手册
│   └── architecture-pax-comparison.md
├── scripts/
│   ├── export_swe_bench_lite.py    # 官方数据集 → mini-pup 消费的 JSONL 子集
│   └── run_swebench_lite.py        # SWE-bench Lite 自动化 patch 生成器（支持 --resume/--timeout）
├── skills/code-review/SKILL.md     # 示例内置技能
├── src/agent_lab/
│   ├── agent.py                    # Agent 组装与流式事件引擎
│   ├── capabilities.py             # 6 个原生 AbstractCapability 能力模块
│   ├── cli.py                      # Typer CLI 入口 (mini-pup)
│   ├── compaction.py               # Token 估算与上下文摘要压缩
│   ├── config.py                   # 分层 TOML 配置与 SecretStr 管理
│   ├── deps.py                     # WorkspaceDeps 依赖注入与审批回调
│   ├── evals.py                    # 10 题 Coding Agent 评测框架与 SWE-bench 适配
│   ├── intent.py                   # CodeIntent 结构化分类器
│   ├── mcp_client.py               # pydantic-ai 原生 MCPToolset 客户端
│   ├── model_factory.py            # infer_model + FallbackModel 工厂
│   ├── pax_entry.py                # 官方 Pydantic AI Pax TUI & BYOA 入口
│   ├── repl.py                     # 经典 REPL 会话状态与斜杠命令路由
│   ├── rules.py                    # AGENTS.md 向上发现与规则注入
│   ├── skills.py                   # SKILL.md 发现与按需加载
│   ├── storage.py                  # SQLite 会话持久化
│   ├── subagents.py                # 并行 Research Subagent
│   ├── telemetry.py                # OpenTelemetry 链路追踪与树形渲染
│   ├── ui.py                       # 共享 Rich Markdown / Diff / Table 渲染模块
│   ├── web.py                      # Starlette + SSE 本地 Web UI
│   ├── worktree.py                 # Git Worktree 隔离沙箱
│   ├── plugins/                    # 插件加载器与内置 git_helper 插件
│   └── tools/                      # fs.py / edit.py / shell.py 工具集
├── tests/                          # 单元测试 + Eval 测试套件
└── pyproject.toml                  # v1.0.0 显式依赖与包配置
```
