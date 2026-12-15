# Day 5：交互式 REPL 与斜杠命令系统（Phase 1 收官）

> 分支：`feat/day-05-repl-chat`  
> 目标：构建多轮交互式终端对话 `mini-pup chat`，基于 `pydantic-ai` 原生 `message_history` 与 `result.all_messages()` 实现多轮上下文管理，内置 `/help`、`/model`、`/clear`、`/cost`、`/exit` 斜杠命令，并支持运行时热切换模型不丢上下文。

---

## 1. 今天具体实现了什么

1. **多轮历史支持（`src/agent_lab/agent.py`）**：
   - `StreamTurnResult` 新增 `messages: list[ModelMessage]` 字段，保存每轮执行后的 `result.all_messages()`；
   - `ask_stream()` 与 `ask_once()` 均支持传入 `message_history: Sequence[ModelMessage] | None = None`，直接对接 `pydantic-ai` 原生多轮消息传递机制。
2. **REPL 会话状态与斜杠命令路由器（`src/agent_lab/repl.py`）**：
   - 实现 `ChatSession`：维护活跃模型 `resolved`、`WorkspaceDeps`、`ModelFactory`、完整 `history`、`RunUsage`（通过原生 `usage.incr()` 累加）以及基于 `genai-prices` 的实时美元费用估算 `estimated_cost_usd`；
   - 实现 `handle_slash_command()` 路由以下斜杠命令：
     - `/help`：列出所有斜杠命令说明；
     - `/model [spec]`：查看当前模型，或热切换为任意新模型（如 `/model anthropic:claude-sonnet-4-5`）并**完整保留当前对话历史**；切换失败（如缺 Key）时保持原模型不受影响；
     - `/clear`：清空 `history` 开启新话题；
     - `/cost`：以 Rich Table 展示本会话轮数、历史消息数、累计 token 与 `genai-prices` 估算费用（USD）；
     - `/exit` / `/quit`：优雅退出会话；
   - 实现 `run_chat_repl()`：交互循环支持 `Ctrl+C` 仅中断当前轮次（不退出整个聊天会话）与 `Ctrl+D / EOF` 优雅退出。
3. **新增 `mini-pup chat` 命令（`src/agent_lab/cli.py`）**：
   - 复用 Day 3 的 `_run_streaming_ask()` 块级流式 Markdown 渲染管道，零重复代码；
   - 支持 `-m/--model`、`-p/--permission`、`-w/--workspace`、`-c/--config`、`--base-url`、`--api-key-env`；
   - 更新 `mini-pup status` 标记 **Phase 1 收官**，预告 **Day 6（Phase 2 只读工作区工具）**。
4. **离线确定性单测（`tests/test_day05_repl.py`）**：
   - 使用 `FunctionModel(stream_function=...)` 验证 Turn 1 → `/model` 热切换 → Turn 2 新模型完整收到前序 `message_history`；
   - 覆盖全部斜杠命令、切模型失败回滚保护与 `CliRunner` 端到端交互测试。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/agent.py` | **修改** | `StreamTurnResult` 新增 `messages`；`ask_stream()` 与 `ask_once()` 新增 `message_history` 参数。 |
| `src/agent_lab/repl.py` | **新增** | 核心 REPL 模块：`ChatSession`、`estimate_turn_cost_usd()`（接入 `genai-prices`）、`handle_slash_command()` 与 `run_chat_repl()`。 |
| `src/agent_lab/cli.py` | **修改** | 扩展 `_run_streaming_ask()` 支持 `deps` 与 `message_history`；更新 `status` 进度；新增 `mini-pup chat` 子命令。 |
| `AGENTS.md` | **修改** | 在 `Commands` 列表补充 `uv run mini-pup chat`。 |
| `tests/test_day05_repl.py` | **新增** | Day 5 单元测试（4 个用例）：跨模型热切换保留上下文、全部斜杠命令行为、REPL 注入循环及 `mini-pup chat` CLI 端到端测试。 |
| `docs/days/day-05.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
Turn 1 (model A) ──► agent.run_stream(prompt1, message_history=[])
                         └──► history = result.all_messages()  (2 messages)
                                       │
                         /model providerB:modelB  (hot-swap, history untouched)
                                       ▼
Turn 2 (model B) ──► agent.run_stream(prompt2, message_history=history)
                         └──► history = result.all_messages()  (4 messages)
```

1. **为什么 `pydantic-ai` 可以跨厂商无缝切换模型而不丢上下文？**
   - `pydantic-ai` 将所有对话消息统一抽象为协议无关的 `ModelMessage`（`ModelRequest` / `ModelResponse`），`result.all_messages()` 返回标准消息列表；
   - 下一轮换用另一家厂商的模型（例如从 DeepSeek 切到 Claude）时，直接传入同一份 `message_history`，框架会自动按目标 Provider 的线协议重新编码发送。
2. **`RunUsage.incr()` 与 `genai_prices.calc_price()`**：
   - `pydantic-ai` 原生提供 `RunUsage.incr(turn.usage)` 累加多轮 token，无需手动逐字段相加；
   - 官方生态 `genai-prices` 直接接收 `RunUsage` 对象计算单轮美元费用，内置各大模型最新价格表（未收录模型抛出 `LookupError` 时安全降级）。
3. **REPL 中的中断隔离**：
   - 在多轮交互里，用户按 `Ctrl+C` 通常只想打断“当前正在生成的回答”，而不是关闭整个对话并丢失上下文；因此在 `run_chat_repl()` 的单轮执行处捕获 `(KeyboardInterrupt, asyncio.CancelledError)` 并 `continue`，保留全部 `session.history`。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**30 passed in 6.34s**（Day 1~Day 5 全量用例通过）

### 4.2 真实模型多轮对话与 `/cost` 实测（`deepseek:deepseek-v4-flash`）

```powershell
"记住一个暗号：蓝鲸42。只回复收到。`n我刚才让你记住的暗号是什么？只回答暗号。`n/cost`n/exit" | uv run mini-pup chat -m deepseek:deepseek-v4-flash
```

实测输出：

```text
you> 收到。
model=deepseek:deepseek-v4-flash | time=0.45s | ttft=0.44s | requests=1 | in=109 | out=3 | total=112

you> 蓝鲸42
model=deepseek:deepseek-v4-flash | time=0.46s | ttft=0.46s | requests=1 | in=128 | out=4 | total=132

you> Session Usage & Cost
Active Model     │ deepseek:deepseek-v4-flash
Turns            │ 2
History Messages │ 4
Requests         │ 2
Input Tokens     │ 237
Output Tokens    │ 7
Total Tokens     │ 244
Estimated Cost   │ $0.000040

you> Bye! Session ended.
```

---

## 5. Phase 1 小结与明日预告（Day 6 · Phase 2 开启）

至此 **Phase 1（核心引擎与模型抽象，Day 1 – Day 5）全部收官**！`mini-pup` 已具备多模型工厂、流式 Markdown 输出、强类型结构化输出、依赖注入与多轮 REPL 对话。

明天进入 **Phase 2（Coding Agent 核心能力）—— Day 6：只读工作区工具（`list_dir` / `read_file` / `grep_search`）**，让 Agent 真正具备自主阅读代码仓库的能力！
