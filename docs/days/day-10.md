# Day 10：上下文窗口监控与自动摘要压缩（Compaction）

> 分支：`feat/day-10-context-compaction`  
> 目标：结合 `pydantic-ai` 原生 `infer_model_profile().get("context_window")` 与 `tiktoken` 实现上下文窗口占用监控与进度条展示，落地 `/context`、`/compact [focus]` 手动压缩与达到阈值（默认 80%）时的自动摘要压缩，压缩后保留最近轮次与关键工作上下文并自动持久化至 SQLite。

---

## 1. 今天具体实现了什么

1. **上下文窗口监控与摘要压缩模块（`src/agent_lab/compaction.py`）**：
   - **`get_context_window(model_id)`**：优先查询 `pydantic-ai` 官方 `infer_model_profile(model_id).get("context_window")`（不硬编码各厂商窗口大小表），缺失时回退 `128,000`；
   - **`estimate_messages_tokens(messages)`**：使用 `tiktoken`（`cl100k_base`）离线精确估算当前 `list[ModelMessage]` 的 token 占用（含消息帧开销）；
   - **`ContextBudget`**：计算窗口占用率 `ratio`、`should_compact`（默认阈值 `80%`）以及进度条渲染 `format_bar()`（如 `[████░░░░░░] 42.0% (53,760 / 128,000 tokens)`）；
   - **`compact_messages(messages, model, focus, keep_recent=2)`**：
     - 保留最近 `keep_recent` 条消息原样不动（防止丢掉正在处理的工作上下文）；
     - 将更早的历史对话通过无工具摘要 Agent 浓缩为高信噪比的工作记忆（保留用户目标、关键约束/暗号、已读写文件、核心结论与待办）；
     - 拼接为 `[summary_message, *recent_messages]` 并返回压缩前后消息数、token 数与节省量（`CompactionOutcome`）。
2. **REPL 上下文状态条、`/context`、`/compact` 与自动压缩（`src/agent_lab/repl.py`、`src/agent_lab/cli.py`）**：
   - 每轮对话底部自动附加实时上下文占比：`ctx=0.6% (723/128,000)`；
   - 新增 `/context`：以 Rich Table + 彩色进度条展示模型、消息数、窗口占用与自动压缩阈值；
   - 新增 `/compact [focus]`：支持可选重点提示（如 `/compact focus on architecture`）手动触发压缩，并自动同步保存到 SQLite `config.db`；
   - `/cost` 同步增加 `Context Window` 占用条；
   - 每轮结束若 `budget.should_compact` 为真（默认 >= 80%），自动触发摘要压缩并汇报压缩成果；
   - 更新 `mini-pup status` 展示 Day 10 进度。
3. **离线单元测试（`tests/test_day10_compaction.py`）**：
   - 覆盖窗口预算与进度条计算、多轮长历史压缩显著降低 token 且保留最近轮次与关键信息、`/context` 与 `/compact` 持久化到 SQLite，以及超过阈值自动触发压缩。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/compaction.py` | **新增** | 实现 `get_context_window()`、`estimate_messages_tokens()`、`ContextBudget`、`CompactionOutcome`、`compute_context_budget()` 与异步 `compact_messages()`。 |
| `src/agent_lab/repl.py` | **修改** | `ChatSession` 新增 `context_budget()` 与 `compact()`；新增 `/context`、`/compact [focus]` 斜杠命令、每轮底部 `ctx=...` 占比显示及达到阈值自动压缩。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 展示 Day 10 进度与 Day 11 预告。 |
| `tests/test_day10_compaction.py` | **新增** | Day 10 单元测试（4 个用例）：验证上下文预算、摘要压缩减 token 保留近期上下文、`/context` & `/compact` 落盘与自动压缩触发。 |
| `docs/days/day-10.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
历史消息 [M1, M2, M3, M4, M5, M6]
            │
            ├── 较早轮次 [M1, M2, M3, M4] ──► 摘要 Agent ──► [Compacted Summary]
            └── 最近轮次 [M5, M6]         ──► 原样保留
                                                │
                                                ▼
                               新历史 [Summary, M5, M6] ──► 写回 SQLite config.db
```

1. **为什么保留最近 `keep_recent` 条消息而不是全部压成一段摘要？**
   - Coding Agent 刚刚读取的代码片段、刚修改的 Diff 或上一轮的工具输出往往是下一轮立刻要用的精确信息；原样保留最近 1 轮问答、只压缩更早的历史，能在大幅降低 token 的同时避免“刚干完就失忆”。
2. **关于 `pydantic-ai` 原生 `NativeCompaction` 与通用摘要压缩的取舍**：
   - `pydantic-ai v2.81.0` 已内置 `infer_model_profile().get("context_window")`、`Agent.compact_history()` 与 `NativeCompaction`（面向支持服务端压缩的特定厂商如 Anthropic Claude 4.6+）；
   - 为了让 `deepseek-v4-flash`、OpenAI-compatible 中转站等任意模型都稳定可用，我们直接复用框架官方的 `infer_model_profile` 获取窗口上限，并在应用层实现模型无关的摘要压缩策略。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**51 passed in 25.03s**（Day 1~Day 10 全量通过）

### 4.2 真实模型 `/context` + `/compact` 实测（`deepseek:deepseek-v4-flash`）

```text
# 第 1 轮：记住暗号“北斗77”并介绍 Python 装饰器 -> ctx=0.3% (413/128,000)
# 第 2 轮：介绍 Python 生成器              -> ctx=0.6% (723/128,000)

you> /context
Model           │ deepseek:deepseek-v4-flash
Messages        │ 4
Usage           │ [░░░░░░░░░░░░░░░░░░░░]   0.6% (723 / 128,000 tokens)
Auto-Compact At │ 80%

you> /compact
Compacted history: 4 → 3 msgs | 723 → 714 tokens (saved 9)

you> 我最早让你记住的暗号是什么？只回答暗号。
北斗77
model=deepseek:deepseek-v4-flash | time=0.67s | ttft=0.65s | requests=1 | in=2017 | out=3 | total=2020 | ctx=0.6% (749/128,000)
```

---

## 5. 明日预告（Day 11 · Phase 2 收官）

明天进入 **Day 11：费用统计明细与错误重试/降级链（`FallbackModel`）**，接入 `pydantic-ai` 原生 `FallbackModel` 实现 `chain:` 主备降级配置，并完善 `/usage` 分轮明细表，完成整个 Phase 2！
