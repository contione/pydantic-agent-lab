# 🐶 Pydantic Agent Lab

> **21 天深度精通实战计划**：基于 Code Puppy 1.0 同源技术栈（`pydantic-ai` / `pydantic-ai-harness` / `pydantic-ai-pax`），从 0 到 1 每天迭代写代码，打造一个支持 **多模型对话、文件编辑、Shell、MCP、Skills、Subagents、插件、沙箱、评测（Eval）与 OpenTelemetry 监控** 的迷你终端 Coding Agent（`mini-pup`）。

🌐 **交互式学习路线 & 打卡看板（GitHub Pages）**：https://contione.github.io/pydantic-agent-lab/

---

## 🎯 最终成品能力清单

- **核心运行时**：多 Provider 模型适配（OpenAI Compatible / DeepSeek / Anthropic / Moonshot）、流式输出、结构化输出、依赖注入（`RunContext`）
- **Coding Agent 工具箱**：目录树、文件读取、精准 Diff 编辑、全文搜索、Shell 命令执行与权限审批
- **上下文与记忆**：多轮会话持久化（SQLite）、自动摘要压缩、`AGENTS.md` 项目规则自动注入
- **主流生态协议**：`MCP` 客户端接入（stdio / HTTP）、`SKILL.md` 技能动态加载、Subagent 子任务委派
- **生产级工程化**：自定义插件机制、安全沙箱隔离、自动化评测（Eval）与回归测试、OpenTelemetry 可观测性追踪、本地 Web/TUI 入口

---

## 📅 21 天迭代总览

详细每日任务、验收标准与核心 API 见 [LEARNING_PLAN.md](LEARNING_PLAN.md) 或直接访问 [GitHub Pages 交互看板](https://contione.github.io/pydantic-agent-lab/)。

| 阶段 | 天数 | 主题 | 核心产出 |
| :--- | :--- | :--- | :--- |
| **Phase 1：核心引擎** | Day 1 – Day 5 | `pydantic-ai` 基础与多模型抽象 | CLI 骨架、流式对话、结构化输出、自定义 Provider 配置 |
| **Phase 2：Coding 核心** | Day 6 – Day 11 | 文件工具、Shell、会话与上下文 | 读写/编辑/搜索工具、权限确认、SQLite 会话、上下文压缩 |
| **Phase 3：主流生态协议** | Day 12 – Day 16 | `AGENTS.md`、Skills、MCP、Subagents | 规则注入、技能发现、MCP 接入、子 Agent 编排 |
| **Phase 4：生产级进阶** | Day 17 – Day 21 | Harness/Pax 插件、沙箱、Eval、OTel | 插件体系、沙箱执行、自动化评测集、OTel 监控与发布 |

---

## 🚀 快速开始

```powershell
# 1. 进入目录并安装依赖
cd D:\AI\pydantic-agent-lab
uv sync

# 2. 查看 CLI 版本与学习进度
uv run mini-pup --help
uv run mini-pup status
```

---

## 📂 目录结构

```text
pydantic-agent-lab/
├── docs/                  # GitHub Pages 静态站点（交互式 21 天学习看板）
├── src/agent_lab/         # mini-pup 核心源码（随每天迭代演进）
│   ├── cli.py             # 命令行入口
│   ├── config.py          # 模型与配置加载
│   ├── tools/             # Day 6+ 文件/搜索/Shell 工具
│   ├── mcp/               # Day 14+ MCP 接入层
│   └── plugins/           # Day 17+ 插件扩展层
├── tests/                 # 单元测试与 Day 19 Eval 评测集
├── LEARNING_PLAN.md       # 21 天详细学习与编码计划
└── pyproject.toml
```
