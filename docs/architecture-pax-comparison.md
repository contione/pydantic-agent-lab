# 从 `mini-pup` 看 `pydantic-ai` / `pydantic-ai-harness` / `pydantic-ai-pax`（Code Puppy 1.0）架构对比笔记

> 经过 Day 1 – Day 15 的手写实战与 Day 16 的 `AbstractCapability` 重构，我们对整个 Pydantic AI 三层生态的边界与设计哲学有了透彻的一手理解。

---

## 1. 三层生态全景图

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ Layer 3: Distribution / UI  —  pydantic-ai-pax / Code Puppy 1.0         │
│   终端 TUI、插件市场 (/plugins)、会话管理 (/resume, /fork)、distribution │
├─────────────────────────────────────────────────────────────────────────┤
│ Layer 2: Capability SDK     —  pydantic-ai-harness                      │
│   100+ 可组合能力单元 (Coder / Researcher / LocalWorkspace / Sandboxes) │
├─────────────────────────────────────────────────────────────────────────┤
│ Layer 1: Agent Runtime      —  pydantic-ai (核心引擎)                    │
│   Agent / infer_model / FallbackModel / FunctionToolset / MCPToolset /  │
│   AbstractCapability / RunContext / ModelMessagesTypeAdapter / OTel     │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. `mini-pup` 与官方生态逐模块对照

| 能力维度 | `mini-pup` 实现（Day 1 – Day 16） | 官方 `pydantic-ai` / `harness` / `pax` 对应原语 |
| :--- | :--- | :--- |
| **模型路由与降级** | `ModelFactory` 薄封装委托 `infer_model()` + `chain:` → `FallbackModel` | `pydantic_ai.models.infer_model`、`FallbackModel`、`ModelFallback` Capability |
| **依赖注入与权限** | `WorkspaceDeps(workspace_root, permission_mode, approval_handler)` | `RunContext[DepsT]`、`LocalWorkspace` / `WindowsWorkspace`、`HandleDeferredToolCalls` |
| **流式事件与工具轨迹** | `agent.run_stream_events()` + `_MarkdownBlockSplitter` | `agent.run_stream_events()` / `agent.iter()` + Pax TUI 渲染引擎 |
| **工作区与 Shell 工具** | `ReadonlyFilesystemCapability`、`WriteFilesystemCapability`、`ShellCapability` | `pydantic-ai-harness` 内置 `Coder` Capability 集合 |
| **持久化与恢复** | SQLite `~/.mini_pup/config.db` + `ModelMessagesTypeAdapter` | Pax `config.db` + `ModelMessagesTypeAdapter` |
| **上下文压缩** | `infer_model_profile().get("context_window")` + `tiktoken` + 摘要压缩 | `NativeCompaction`、`CompactionThreshold`、`Agent.compact_history()` |
| **规则与技能** | `WorkspaceRulesCapability`（向上发现 `AGENTS.md`）+ `SkillsCapability`（按需 `load_skill`） | Harness `Instructions` + Skills 索引按需加载 |
| **MCP 生态** | `MCPToolset(StdioTransport / StreamableHttpTransport)` | `pydantic_ai.mcp.MCPToolset` + `load_mcp_toolsets()` |
| **子 Agent 编排** | `SubagentsCapability`（`delegate_task` / `delegate_parallel_tasks` + `usage=ctx.usage`） | Harness Subagents Capability |

---

## 3. 核心架构启示

1. **为什么 `AbstractCapability` 比裸 `toolsets=[...]` 更高级？**
   - 一个真实能力往往同时包含 **工具（`get_toolset`）+ 动态提示词（`get_instructions`）+ 生命周期钩子（`before_model_request` / `after_tool_execute` / `compact_history`）**；
   - 将它们打包为 `AbstractCapability` 后，主 Agent 组装退化为声明式列表组合（`capabilities=[...]`），增删能力与开发第三方插件（Day 17）变得极其自然。
2. **薄封装原则（Framework-first）**：
   - Day 2 删掉手写厂商分发改用 `infer_model()`、Day 11 直接复用 `FallbackModel`、Day 14 直接复用 `MCPToolset`，每次“删代码、用框架”都让扩展性翻倍、维护成本减半。
3. **从学习到生产的演进路径**：
   - 理解原理后，日常工程项目可以直接 `uv add pydantic-ai-harness` 复用官方 `Coder` 能力，或通过 `pax --agent agent_lab.agent:create_agent` 直接挂载到 Pax TUI 中运行。
