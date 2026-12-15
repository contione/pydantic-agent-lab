# Day 19：Agent 自动化评测（Eval）与 SWE-bench Lite 评测适配器

> 分支：`feat/day-19-eval-swebench`  
> 目标：构建包含 5 个典型编码任务（读代码、修 Bug、写单测、重构、工具调用准确率）的自动化评测 Harness 与 `mini-pup eval` 一键打分命令，并实现标准 SWE-bench Lite（JSONL）数据加载与 `predictions.jsonl` 补丁格式化适配器。

---

## 1. 今天具体实现了什么

1. **自动化评测引擎与 SWE-bench Lite 适配器（`src/agent_lab/evals.py`）**：
   - `EvalTask` / `EvalCaseResult` / `EvalReport` 强类型 Pydantic 模型；
   - `builtin_eval_tasks()` 内置 5 个隔离目录编码评测任务（`read_code`、`fix_bug`、`write_test`、`refactor`、`tool_accuracy`），每题在独立临时目录运行并用 `asyncio.create_subprocess_exec` 执行真实 `pytest` 校验；
   - `run_eval_suite()` 统计 Pass@1 (%)、平均耗时、总 Token 与 `genai-prices` 精确美元成本；
   - `SWEBenchInstance` / `SWEBenchPrediction` / `load_swebench_instances()` / `format_swebench_prediction()` 对接官方 SWE-bench Lite 评测格式。
2. **一键评测命令 `mini-pup eval`（`src/agent_lab/cli.py`）**：
   - 支持 `-m/--model`、`-c/--config` 与 `-o/--out <report.json>` 导出结构化报告。
3. **离线单元测试（`tests/evals/test_eval_harness.py`）**：
   - 覆盖 5 题套组完整性、`TestModel` 通过率与指标统计、SWE-bench Lite JSONL 加载与补丁预测序列化。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/evals.py` | **新增** | 编码评测引擎、`builtin_eval_tasks()` 与 SWE-bench Lite JSONL 适配器。 |
| `src/agent_lab/cli.py` | **修改** | 新增 `mini-pup eval` 命令并更新 `status`。 |
| `tests/evals/test_eval_harness.py` | **新增** | Day 19 单元测试（3 个用例）。 |
| `docs/days/day-19.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型评测报告

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**74 passed in 19.05s**
- **真实模型 5 题编码 Eval 报告（`deepseek:deepseek-v4-flash`）**：

| Task ID | Category | Result | Time | Tokens | Cost (USD) |
| :--- | :--- | :---: | ---: | ---: | ---: |
| `read-architecture-secret` | `read_code` | PASS | 1.08s | 6,848 | $0.000333 |
| `fix-divide-bug` | `fix_bug` | PASS | 6.82s | 20,153 | $0.000844 |
| `write-unit-test` | `write_test` | PASS | 4.23s | 14,891 | $0.000566 |
| `refactor-add-default` | `refactor` | PASS | 4.30s | 19,429 | $0.000707 |
| `grep-and-count` | `tool_accuracy` | PASS | 0.74s | 6,879 | $0.000347 |

**汇总**：**Pass@1 = 5/5 (100.0%)** | **平均耗时 = 3.43s** | **总 Token = 68,200** | **总费用 = $0.002798**

---

## 4. 明日预告（Day 20）

明天进入 **Day 20：OpenTelemetry（OTel）可观测性与追踪**，接入 `pydantic-ai` 原生 `Agent.instrument_all()` 与自定义 Span 属性，透视每一次 LLM 调用与工具执行耗时。
