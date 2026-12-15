# Day 3：流式输出与 Rich 终端渲染

> 分支：`feat/day-03-streaming-ui`  
> 目标：掌握 `agent.run_stream()` 与 `result.stream_text()` 异步事件流，改造 `mini-pup ask` 为 Rich `Live` 实时 Markdown 流式渲染，展示思考状态、首字延迟（TTFT）、耗时与 token 统计，并支持 `Ctrl+C` 优雅中断。

---

## 1. 今天具体实现了什么

1. **异步流式执行层（`src/agent_lab/agent.py`）**：
   - 新增不可变数据类 `StreamTurnResult`（包含 `output`、`usage`、`elapsed_seconds`、`ttft_seconds`）。
   - 新增 `async def ask_stream(...)`：基于 `async with agent.run_stream(prompt) as result:` 消费 `result.stream_text(delta=True, debounce_by=None)`，记录首字延迟（TTFT），并通过 `on_delta` 回调逐块推送增量文本；流结束后调用 `await result.get_output()` 确保完整输出与 `result.usage` 统计准确落袋。
2. **实时流式 Markdown 渲染与优雅中断（`src/agent_lab/cli.py`）**：
   - 首字到达前显示 `console.status("Thinking with ...")` 思考动画，避免 `Live` 与 `pydantic-ai` 启动 Banner 抢占光标；
   - 首字一到立刻停掉动画，启动 `Live(..., vertical_overflow="ellipsis", transient=True)` 实时渲染自定义 `_CleanMarkdown`（参考 `pydantic-ai` 官方 `SimpleCodeBlock`，去掉代码块整行背景填充，消除 Windows/IDE 终端换行导致的重复刷屏）；
   - 流式结束（或 `Ctrl+C` 中断）时，`Live(transient=True)` 自动擦除临时预览，再一次性输出完整带语法高亮的 Markdown；
   - 底部统一输出统计信息：`model=... | time=...s | ttft=...s | requests=... | in=... | out=... | total=...`；
   - 支持 `--stream / --no-stream` 开关；捕获 `(KeyboardInterrupt, asyncio.CancelledError)`，按下 `Ctrl+C` 时保留已生成的 Markdown 内容并以退出码 `130` 优雅退出。
3. **离线异步单测（`tests/test_day03_streaming.py`）**：
   - 使用 `pytest-asyncio` + `TestModel` 覆盖流式快照回调、TTFT/usage 记录、CLI 流式渲染、`--no-stream` 模式以及 `Ctrl+C` 中断返回退出码 `130`。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/agent.py` | **修改** | 新增 `StreamTurnResult` 数据类与 `ask_stream()` 异步流式函数，封装 `agent.run_stream()`、`result.stream_text()`、TTFT 计时与 `result.get_output()`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 阶段信息；抽出 `_format_usage_footer()` 与 `_run_streaming_ask()`；将 `mini-pup ask` 升级为默认 Rich `Live` 实时 Markdown 流式渲染，支持 `--stream/--no-stream` 与 `Ctrl+C` 优雅中断（exit code `130`）。 |
| `tests/test_day03_streaming.py` | **新增** | Day 3 测试（4 个用例）：验证 `ask_stream()` 异步快照与 TTFT/usage、`mini-pup ask` 流式输出、`--no-stream` 同步模式、`KeyboardInterrupt` 优雅退出。 |
| `docs/days/day-03.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
async with agent.run_stream(prompt) as result:
        │
        ├──► async for text in result.stream_text(debounce_by=0.05):
        │        ├── 首个非空 chunk ──► 记录 TTFT
        │        └── on_text(text)  ──► Rich Live.update(Markdown(text))
        │
        ├──► final = await result.get_output()
        └──► usage = result.usage   (property: requests / in / out / total)
```

1. **如何兼得“实时 Markdown 语法高亮”与“Windows/IDE 终端零重复刷屏”？**
   - 实测踩坑发现，Rich `Live` 在终端重复打印有两大元凶：① `Live` 启动太早，被 `pydantic-ai` 往 `stderr` 输出的 Banner 打乱了光标计数；② Rich 默认 `CodeBlock` 会画铺满整行宽度的背景色块，在部分 Windows/IDE 终端里触发折行错位，导致光标上移少算行。
   - 对齐 `pydantic-ai` 官方 `_cli` 源码的三步解法：
     1. 收到首个非空 delta 后才启动 `Live`（此时 Banner 已打印完毕）；
     2. 使用 `_CleanCodeBlock`（`background_color="default", word_wrap=True`）替代默认整行背景色代码块，保留完整语法高亮且不错位、易复制；
     3. `Live` 使用 `vertical_overflow="ellipsis", transient=True`，流结束时擦除临时预览并一次性输出完整 Markdown。
2. **`await result.get_output()` 与 `result.usage`**：
   - 流式迭代结束后调用 `await result.get_output()` 可确保底层流完整收尾并完成输出校验，随后访问 `result.usage` 属性拿到完整的 `input_tokens / output_tokens / total_tokens`。
3. **`Ctrl+C` 优雅中断（Exit Code `130`）**：
   - 在 `asyncio.run(...)` 外层捕获 `(KeyboardInterrupt, asyncio.CancelledError)`，`finally` 块自动停止 spinner，已流式输出的文本天然保留在屏幕上，最后通过 `typer.Exit(code=130)` 遵循 Unix SIGINT（`128 + 2`）约定退出。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**20 passed in 8.95s**（Day 1~Day 3 全量用例全部通过）

### 4.2 真实模型流式冒烟测试（`deepseek:deepseek-v4-flash`）

```powershell
uv run mini-pup ask -m deepseek:deepseek-v4-flash "用 3 个简短要点说明流式输出（Streaming）在 AI 终端工具中的价值。"
```

实测输出：

```text
 • 即时反馈：首字很快出现，用户能立刻知道工具在工作，减少长时间等待的不确定感。
 • 可中断与可引导：用户可在生成过程中按 Ctrl+C
   中止，或根据已输出的方向及时纠正提示，避免白白等待完整响应。
 • 感知进度与可控性：长任务中可看到推理/命令执行的推进节奏，便于判断是否卡住、
   估算剩余时间，并更快接管或追加约束。

model=deepseek:deepseek-v4-flash | time=1.23s | ttft=0.67s | requests=1 | in=79 | out=125 | total=204
```

---

## 5. 明日预告（Day 4）

明天我们将进入 `pydantic-ai` 最具特色的能力之一：**强类型结构化输出（`output_type=BaseModel`）与依赖注入（`deps_type` + `RunContext`）**，设计 `WorkspaceDeps` 并实现结构化代码意图分类器。
