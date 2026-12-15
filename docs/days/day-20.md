# Day 20：OpenTelemetry（OTel）可观测性与追踪

> 分支：`feat/day-20-otel-tracing`  
> 目标：接入 `pydantic-ai` 原生 `Agent.instrument_all(InstrumentationSettings(...))` 与 OpenTelemetry SDK，支持本地零外部服务的完整 Trace 树可视化（`mini-pup ask --trace`），透视每一次 `invoke_agent` → `chat` → `execute_tool` 耗时。

---

## 1. 今天具体实现了什么

1. **OpenTelemetry 追踪模块（`src/agent_lab/telemetry.py`）**：
   - `configure_telemetry()`：创建 `TracerProvider`（`service.name="mini-pup"`），挂载 `InMemorySpanExporter`（以及可选 `ConsoleSpanExporter`），调用 `pydantic-ai` 原生 `Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))`；
   - `format_trace_tree(spans)`：按父子 Span 关系格式化展示清晰缩进 Trace 树、每步毫秒耗时及关键 `gen_ai.*` 属性。
2. **CLI `--trace` 开关（`src/agent_lab/cli.py`）**：
   - `mini-pup ask --trace` 运行结束后自动弹出洋红色 `OpenTelemetry Trace Tree` 面板，清晰展示整条调用链路耗时。
3. **依赖与测试（`pyproject.toml`、`tests/test_day20_otel.py`）**：
   - 新增 `opentelemetry-sdk` 依赖；编写离线测试验证多步工具调用的 OTel Span 捕获与树形渲染。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/telemetry.py` | **新增** | `TelemetryHandle`、`configure_telemetry()` 与 `format_trace_tree()`。 |
| `src/agent_lab/cli.py` | **修改** | `mini-pup ask` 新增 `--trace` 开关并渲染 Trace Tree 面板，更新 `status`。 |
| `pyproject.toml` / `uv.lock` | **修改** | 添加 `opentelemetry-sdk` 依赖。 |
| `tests/test_day20_otel.py` | **新增** | Day 20 单元测试（1 个端到端 Span 捕获用例）。 |
| `docs/days/day-20.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型追踪树实测

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**75 passed in 18.11s**
- 真实模型 `--trace` 实测（`deepseek:deepseek-v4-flash`）：
  ```text
  ┌───────────────────────── OpenTelemetry Trace Tree ──────────────────────────┐
  │ invoke_agent agent (1258.9ms)                                               │
  │   └─ chat deepseek-v4-flash (553.6ms)                                       │
  │   └─ execute_tool list_dir (3.3ms)                                          │
  │   └─ chat deepseek-v4-flash (680.0ms)                                       │
  └─────────────────────────────────────────────────────────────────────────────┘
  ```

---

## 4. 明日预告（Day 21 · 终章 `v1.0.0` 发布）

明天进入最终收官 **Day 21**：极简 FastAPI/SSE 本地 Web UI（`mini-pup web`）、GitHub Actions CI（`ruff` + `pytest`）、完善 README 与 GitHub Pages 21 天成果、SWE-bench Lite 最终验收报告与打 `v1.0.0` Tag！
