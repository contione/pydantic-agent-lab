# Day 11：费用统计明细（`/usage`）与错误重试/降级链（`FallbackModel`）（Phase 2 收官）

> 分支：`feat/day-11-fallback-usage`  
> 目标：接入 `pydantic-ai` 原生 `FallbackModel` 实现 `chain:` 主备降级配置，完善基于 `genai-prices` 的 `/usage` 逐轮费用与耗时明细表，完成整个 Phase 2。

---

## 1. 今天具体实现了什么

1. **原生 `FallbackModel` 降级链（`src/agent_lab/model_factory.py`）**：
   - 在 `ModelFactory.create()` 中原生支持 `chain:<spec1>,<spec2>[,...]` 语法（可直接在 `-m`、`/model` 或 `mini-pup.toml` 别名中配置，例如 `reliable = "chain:anthropic:claude-sonnet-4-5,deepseek:deepseek-v4-flash"`）；
   - 递归解析每个子模型后，直接装配为 `pydantic_ai.models.fallback.FallbackModel(primary, *backups)`；主模型触发 `ModelAPIError`（如 429 限流、503 宕机、模型不可用）时自动降级到备选模型。
2. **逐轮明细表 `/usage`（`src/agent_lab/repl.py`）**：
   - 新增 `TurnUsageRecord` 数据类记录每一轮的轮号、模型、请求数、输入/输出/总 Token、耗时、TTFT 与 `genai-prices` 估算美元费用；
   - 新增 `/usage` 斜杠命令，以 Rich Table 展示逐轮明细及底部 `Total` 汇总行。
3. **示例配置与状态更新（`mini-pup.example.toml`、`src/agent_lab/cli.py`）**：
   - 补充 `reliable = "chain:..."` 别名示例，更新 `mini-pup status` 标记 **Phase 2 完成**。
4. **离线单测（`tests/test_day11_fallback_usage.py`）**：
   - 验证 `chain:` 工厂解析（含别名嵌套与少于 2 个模型报错）、主模型抛 `ModelHTTPError(503)` 时自动降级成功、`/usage` 逐轮明细表渲染。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/model_factory.py` | **修改** | 支持 `chain:` 语法，递归解析并组装 `pydantic_ai.models.fallback.FallbackModel`。 |
| `src/agent_lab/repl.py` | **修改** | 新增 `TurnUsageRecord`、`_render_usage()` 与 `/usage` 斜杠命令。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 标记 Phase 2 收官与 Day 12 预告。 |
| `mini-pup.example.toml` | **修改** | 新增 `reliable` 降级链别名示例。 |
| `tests/test_day11_fallback_usage.py` | **新增** | Day 11 单元测试（3 个用例）。 |
| `docs/days/day-11.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

- **`FallbackModel(default_model, *fallback_models, fallback_on=(ModelAPIError,))`**：`pydantic-ai` 原生降级模型，兼容 `run()`、`run_sync()`、`run_stream()` 与 `run_stream_events()`，且保留完整 `usage` 和失败尝试记录，无需手写 `try/except` 轮询循环。

---

## 4. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**54 passed in 12.39s**
- 真实降级冒烟测试：
  ```powershell
  uv run mini-pup ask -m 'chain:deepseek:nonexistent-model-xyz,deepseek:deepseek-v4-flash' '只回复：降级成功'
  ```
  主模型报错后自动降级至 `deepseek:deepseek-v4-flash`，0.47s 返回 `降级成功`（`in=1471 | out=4 | total=1475`）。

---

## 5. Phase 2 小结与明日预告（Day 12 · Phase 3 开启）

Phase 2（Coding Agent 核心能力：读写编辑 Diff、Shell 审批、SQLite 持久化、上下文压缩、降级链与成本明细）全部收官！明天开启 **Phase 3 · Day 12：`AGENTS.md` 项目规则自动发现与动态系统提示词**。
