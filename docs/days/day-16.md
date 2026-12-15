# Day 16：重构为原生 `AbstractCapability` 架构与 Harness/Pax 对比笔记（Phase 3 收官）

> 分支：`feat/day-16-capability-architecture`  
> 目标：将 `mini-pup` 的核心规则与工具模块重构为标准 `pydantic-ai` `AbstractCapability[WorkspaceDeps]` 可组合能力单元，并输出《从 mini-pup 看 Harness/Pax/Code Puppy 架构对比笔记》。

---

## 1. 今天具体实现了什么

1. **标准 `AbstractCapability` 能力层（`src/agent_lab/capabilities.py`）**：
   - 将前 15 天积累的 6 大核心能力封装为独立可组合的 `AbstractCapability[WorkspaceDeps]`：
     - `WorkspaceRulesCapability`（`get_instructions` 动态注入环境 + `AGENTS.md` + `SKILL.md` 索引）
     - `ReadonlyFilesystemCapability`、`WriteFilesystemCapability`、`ShellCapability`、`SkillsCapability`、`SubagentsCapability`（`get_toolset`）
   - 提供 `default_capabilities()` 标准能力栈。
2. **主 Agent 声明式装配（`src/agent_lab/agent.py`）**：
   - `create_agent()` 直接通过 `Agent(..., capabilities=[...], toolsets=[...])` 组装，支持传入自定义子集（如仅只读能力）或 `extra_capabilities`（为 Day 17 动态插件系统铺路！）。
3. **架构对比文档（`docs/architecture-pax-comparison.md`）**：
   - 系统梳理 `pydantic-ai` → `pydantic-ai-harness` → `pydantic-ai-pax`（Code Puppy 1.0）三层架构与 `mini-pup` 的一一对应关系。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/capabilities.py` | **新增** | 定义 6 个 `AbstractCapability[WorkspaceDeps]` 子类与 `default_capabilities()`。 |
| `src/agent_lab/agent.py` | **重构** | 使用 `capabilities=[...]` 声明式装配 Agent，支持 `capabilities` / `extra_capabilities`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 标记 Phase 3 收官。 |
| `docs/architecture-pax-comparison.md` | **新增** | 《从 mini-pup 看 Harness/Pax/Code Puppy 架构对比笔记》。 |
| `tests/test_day16_capabilities.py` | **新增** | Day 16 单元测试（2 个用例）。 |
| `docs/days/day-16.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**67 passed in 15.79s**
- 真实模型验收（`deepseek:deepseek-v4-flash`）：
  Banner 显示 `tools: 9 • capabilities: 6`，0.94s 正常完成对话。

---

## 4. Phase 3 小结与明日预告（Day 17 · Phase 4 开启）

Phase 3（`AGENTS.md`、Skills、MCP、Subagents、Capability 架构）全部收官！明天进入 **Phase 4（生产级工程化）—— Day 17：自定义插件系统（Plugin Architecture）**。
