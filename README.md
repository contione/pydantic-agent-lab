# 🐶 Pydantic Agent Lab (`mini-pup` v1.0.0)

> **21 天深度精通实战成果**：基于 `pydantic-ai` v2（对齐 `pydantic-ai-harness` / `pydantic-ai-pax` / Code Puppy 1.0 架构），从 0 到 1 经 21 天迭代打造的迷你终端 Coding Agent（`mini-pup`）。

🌐 **交互式学习路线 & 打卡看板（GitHub Pages）**：https://contione.github.io/pydantic-agent-lab/

---

## 🎯 v1.0.0 核心能力清单

- **核心运行时与多模型**：分层 TOML 配置 + `SecretStr` 凭据隔离、委托 `pydantic_ai.models.infer_model()` 的多 Provider 适配、`chain:` 多模型 `FallbackModel` 自动降级、无重复块提交式流式 Markdown UI、结构化意图分类（`CodeIntent`）
- **Coding Agent 工具箱**：只读文件系统工具（`list_dir` / `read_file` / `grep_search` + 路径穿越防护）、精准 Diff 编辑（`write_file` / `edit_file` + 彩色 unified diff 面板）、异步 `run_shell` + 危险命令分类与 HITL 审批
- **会话与上下文管理**：SQLite 持久化会话（`/sessions`、`/resume`、`--resume`）、`tiktoken` + 模型窗口自动上下文摘要压缩（`/context`、`/compact`、80% 自动触发）、`/usage` 与 `/cost`（`genai-prices`）
- **主流生态协议**：向上递归发现 `AGENTS.md` 项目规则注入、`SKILL.md` 技能索引与按需加载、原生 `MCPToolset`（stdio / Streamable HTTP）、只读并行 Research Subagent 委派
- **生产级工程化**：6 个原生 `AbstractCapability[WorkspaceDeps]` 插件化组合、外部 Python 插件热发现、Git Worktree 隔离沙箱（`--worktree`）、OpenTelemetry 链路追踪（`--trace`）、Starlette + SSE 本地 Web UI（`mini-pup web`）、自动化编码评测与 SWE-bench Lite 评测适配器

---

## 🚀 快速开始

### 安装

```powershell
# 开发模式安装
uv sync --extra dev

# 或作为全局 CLI 工具安装
uv tool install .
```

### 配置 API Key

```powershell
# 默认活体模型为 deepseek:deepseek-v4-flash
$env:DEEPSEEK_API_KEY = "sk-..."
```

### 常用命令

```powershell
# 查看状态与已配置模型
uv run mini-pup status
uv run mini-pup models

# 单轮提问（支持工具调用、--worktree 沙箱、--trace OTel 链路树）
uv run mini-pup ask "列出当前仓库的目录结构"
uv run mini-pup ask "修复 auth.py 中的 bug" --worktree --trace

# 多轮交互式 TUI（默认自动拉起官方 Pydantic AI Pax / Code Puppy 同款终端 UI，带 `/` 命令补全、底部状态栏与流式 Markdown）
uv run mini-pup chat
uv run mini-pup chat --resume
uv run mini-pup chat --ui classic   # 如需回退到轻量经典 REPL

# 或直接通过官方 Pax CLI 挂载 mini-pup Agent（支持 Pax 终端 UI 与官方 --web 网页端）
uv run pax --agent agent_lab.pax_entry:build_agent
uv run pax --agent agent_lab.pax_entry:build_agent --web

# 启动本地 Starlette + SSE Web UI
uv run mini-pup web --host 127.0.0.1 --port 8000

# 结构化意图分类 / 会话管理 / MCP / 插件列表
uv run mini-pup classify "帮我重构 config.py"
uv run mini-pup sessions
uv run mini-pup mcp
uv run mini-pup plugins

# 运行 5 题本地 Coding Agent 评测集（生成 Pass@1 / 延迟 / 成本报告）
uv run mini-pup eval -m deepseek:deepseek-v4-flash --out docs/evals/v1.0.0-eval-report.json
```

---

## 🧪 SWE-bench Lite 自动化评测

本项目提供面向官方 [SWE-bench Lite](https://www.swebench.com/lite.html) 的端到端 patch 生成脚本与评测适配层：

```powershell
# 1. 使用 mini-pup 在隔离仓库中为 SWE-bench Lite 生成 predictions.jsonl
uv run python scripts/run_swebench_lite.py \
  --dataset path/to/swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --limit 10 \
  --out docs/evals/swebench_predictions.jsonl

# 2. 在已安装 Docker 的环境中运行官方 SWE-bench harness 打分
python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Lite \
  --predictions_path docs/evals/swebench_predictions.jsonl \
  --max_workers 4 \
  --run_id mini-pup-v1.0.0
```

---

## 📅 21 天迭代总览

详细每日实现笔记见 [`docs/days/`](docs/days/)（`day-01.md` 至 `day-21.md`）与架构对比文档 [`docs/architecture-pax-comparison.md`](docs/architecture-pax-comparison.md)。

| 阶段 | 天数 | 主题 | 核心产出 |
| :--- | :--- | :--- | :--- |
| **Phase 1：核心引擎** | Day 1 – Day 5 | `pydantic-ai` 基础与多模型抽象 | CLI 骨架、分层配置与 `infer_model`、块提交流式 Markdown、结构化分类与 `WorkspaceDeps`、多轮 REPL |
| **Phase 2：Coding 核心** | Day 6 – Day 11 | 文件工具、Shell、会话与上下文 | 只读文件工具、Diff 编辑工具、Shell + HITL 审批、SQLite 会话、上下文压缩、`FallbackModel` + 用量统计 |
| **Phase 3：主流生态协议** | Day 12 – Day 16 | `AGENTS.md`、Skills、MCP、Subagents | `AGENTS.md` 注入、`SKILL.md` 按需加载、原生 `MCPToolset`、并行 Subagents、`AbstractCapability` 架构重构 |
| **Phase 4：生产级进阶** | Day 17 – Day 21 | 插件、沙箱、Eval、OTel 与发布 | 插件加载器、Git Worktree 沙箱、Eval 评测与 SWE-bench 适配、OTel 追踪、Starlette/SSE Web UI + CI + `v1.0.0` |

---

## 📂 目录结构

```text
pydantic-agent-lab/
├── .github/workflows/ci.yml        # GitHub Actions (ruff + pytest)
├── docs/
│   ├── days/day-01.md .. day-21.md # 21 天完整每日开发记录
│   ├── evals/                      # 评测报告产物
│   └── architecture-pax-comparison.md
├── scripts/
│   └── run_swebench_lite.py        # SWE-bench Lite 自动化 patch 生成器
├── skills/code-review/SKILL.md     # 示例内置技能
├── src/agent_lab/
│   ├── agent.py                    # Agent 组装与流式事件引擎
│   ├── capabilities.py             # 6 个原生 AbstractCapability 能力模块
│   ├── cli.py                      # Typer CLI 入口 (mini-pup)
│   ├── compaction.py               # Token 估算与上下文摘要压缩
│   ├── config.py                   # 分层 TOML 配置与 SecretStr 管理
│   ├── deps.py                     # WorkspaceDeps 依赖注入与审批回调
│   ├── evals.py                    # Coding Agent 评测框架与 SWE-bench 适配
│   ├── intent.py                   # CodeIntent 结构化分类器
│   ├── mcp_client.py               # pydantic-ai 原生 MCPToolset 客户端
│   ├── model_factory.py            # infer_model + FallbackModel 工厂
│   ├── repl.py                     # 多轮交互式 REPL
│   ├── rules.py                    # AGENTS.md 向上发现与规则注入
│   ├── skills.py                   # SKILL.md 发现与按需加载
│   ├── storage.py                  # SQLite 会话持久化
│   ├── subagents.py                # 并行 Research Subagent
│   ├── telemetry.py                # OpenTelemetry 链路追踪与树形渲染
│   ├── ui.py                       # 块提交流式 Markdown 与 Diff 渲染
│   ├── web.py                      # Starlette + SSE 本地 Web UI
│   ├── worktree.py                 # Git Worktree 隔离沙箱
│   ├── plugins/                    # 插件加载器与内置 git_helper 插件
│   └── tools/                      # fs.py / edit.py / shell.py 工具集
├── tests/                          # 单元测试 + Eval 测试套件
└── pyproject.toml                  # v1.0.0 包配置
```
