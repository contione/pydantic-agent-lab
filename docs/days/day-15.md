# Day 15：Subagent 子 Agent 委派与并行探索

> 分支：`feat/day-15-subagents`  
> 目标：实现“主 Agent 规划 + 只读 Research Subagent 并发调研”的多 Agent 编排模式，避免大段源码探索污染主上下文窗口，并支持为子 Agent 指定更轻量的独立模型与原生 `usage=ctx.usage` 聚合计费。

---

## 1. 今天具体实现了什么

1. **只读 Research Subagent 与并行委派工具集（`src/agent_lab/subagents.py`）**：
   - `create_research_subagent(model)`：仅挂载 `readonly_fs_toolset`、强制 `permission_mode="read-only"`，确保子 Agent 绝对无法误改代码或执行写命令；
   - `delegate_task(task, model_spec=None)`：委派单个调研任务，可选指定轻量模型（如 `deepseek:deepseek-v4-flash`），不指定时自动复用主 Agent 的 `ctx.model`；
   - `delegate_parallel_tasks(tasks, model_spec=None)`：使用 `asyncio.gather` 并发派发最多 5 个独立只读子 Agent，统一汇总报告返回给主 Agent；
   - 传参 `usage=ctx.usage` 让 `pydantic-ai` 自动把所有子 Agent 的请求数与 token 消耗汇总到父 Agent 的 `RunUsage`。
2. **主 Agent 集成（`src/agent_lab/agent.py`、`src/agent_lab/cli.py`）**：
   - 主 Agent 挂载 `subagent_toolset`（现共 9 个工具），更新 `status` 进度。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/subagents.py` | **新增** | 实现 `create_research_subagent()`、`delegate_task()`、`delegate_parallel_tasks()` 与 `subagent_toolset`。 |
| `src/agent_lab/agent.py` | **修改** | 主 Agent 挂载 `subagent_toolset`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 进度。 |
| `tests/test_day15_subagents.py` | **新增** | Day 15 单元测试（2 个用例）：验证子 Agent 严格只读隔离 + 并发委派与 `usage` 聚合。 |
| `docs/days/day-15.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**65 passed in 15.65s**
- 真实模型验收（`deepseek:deepseek-v4-flash`）：
  自主调用 `🔧 delegate_parallel_tasks(...)` 并发派发 2 个只读子 Agent 分别深度调研 `storage.py` 和 `compaction.py`，聚合 18 次子/父请求（20.23s），精准汇总了表结构、压缩算法与模块依赖关系。

---

## 4. 明日预告（Day 16 · Phase 3 收官）

明天进入 **Day 16：深入源码拆解 `pydantic-ai` `AbstractCapability` 与 `pydantic-ai-harness` / `pax` 架构**，将 `mini-pup` 的核心工具/规则重构为标准的 `pydantic-ai` 原生 `AbstractCapability` 模块，并输出《从 mini-pup 看 Harness/Pax/Code Puppy 架构对比笔记》到 `docs/`。
