# Day 9：会话持久化（SQLite）与 `/resume` 恢复

> 分支：`feat/day-09-sqlite-sessions`  
> 目标：参考 Code Puppy 1.0 / `pydantic-ai-pax` 的 `config.db` 架构，使用 `pydantic-ai` 原生 `ModelMessagesTypeAdapter` 将多轮会话（含工具调用记录、Token 与费用统计）持久化至 SQLite，支持每轮自动保存、`/sessions` 列表与 `/resume <id>`（以及 `mini-pup chat --resume <id>`）跨终端恢复上下文。

---

## 1. 今天具体实现了什么

1. **SQLite 会话存储层（`src/agent_lab/storage.py`）**：
   - 默认路径 `~/.mini_pup/config.db`（支持 `MINI_PUP_DB` 环境变量或 `--db` 参数覆盖），零额外第三方依赖（Python 标准库 `sqlite3`）；
   - 使用 `pydantic-ai` 原生 **`ModelMessagesTypeAdapter.dump_json()` / `validate_json()`** 完整往返序列化 `list[ModelMessage]`（无损保留 `UserPromptPart`、`TextPart`、`ToolCallPart`、`ToolReturnPart` 等全部消息类型）；
   - 实现 `SessionStore`：
     - `save_session()`：基于 `INSERT ... ON CONFLICT(id) DO UPDATE` 的幂等自动保存；
     - `load_session(id_or_prefix)`：支持完整 8 位短 ID 或**唯一前缀匹配**（如只输前 4 位即可恢复），多条命中时给出清晰歧义提示；
     - `list_sessions(limit)`：按 `updated_at DESC` 倒序返回轻量级 `SessionSummary`；
     - `delete_session(id)`：删除指定会话。
2. **REPL 自动保存与 `/sessions` / `/resume` 命令（`src/agent_lab/repl.py`）**：
   - `ChatSession` 挂载 `SessionStore`，每轮回答结束后自动落盘，首条提问自动提炼为会话标题；
   - `/clear` 清空上下文的同时分配全新 `session_id`，避免覆盖历史会话记录；
   - 新增 `/sessions [n]`：以 Rich Table 展示历史会话，当前活跃会话标 `*`；
   - 新增 `/resume <id>`：热加载历史会话（恢复全部 `history`、轮数、Token/费用统计，并自动切回原模型）。
3. **CLI 启动恢复与快捷列表命令（`src/agent_lab/cli.py`）**：
   - `mini-pup chat` 新增 `--resume / -r <id>`（启动直接恢复历史会话）与 `--db <path>` 参数；
   - 新增独立子命令 `mini-pup sessions [-n <limit>] [--db <path>]`，无需进入 REPL 即可快速查看历史会话 ID；
   - 更新 `mini-pup status` 展示 Day 9 进度。
4. **离线单元测试（`tests/test_day09_sessions.py`）**：
   - 验证含工具调用的 `ModelMessage` 完整序列化往返、前缀匹配恢复、跨新 `ChatSession` 的 `/resume` 上下文连续性，以及 `mini-pup sessions` / `mini-pup chat --resume` 端到端流程。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/storage.py` | **新增** | SQLite `config.db` 会话持久化层：`SessionStore`、`SessionSummary`、`StoredSession`、`default_db_path()`、`new_session_id()`。 |
| `src/agent_lab/repl.py` | **修改** | `ChatSession` 集成自动保存、`load_stored()` 与新会话 ID 分配；新增 `/sessions`、`/resume <id>` 与 `render_sessions_table()`。 |
| `src/agent_lab/cli.py` | **修改** | 新增 `mini-pup sessions` 命令；`mini-pup chat` 新增 `--resume / -r` 与 `--db` 参数；更新 `status` 进度。 |
| `tests/test_day05_repl.py` | **修改** | 为 `mini-pup chat` CLI 测试传入隔离的 `--db` 临时路径，避免污染用户本机 `config.db`。 |
| `tests/test_day09_sessions.py` | **新增** | Day 9 单元测试（3 个用例）：覆盖工具消息往返序列化、前缀恢复、跨会话重启恢复及 CLI 命令端到端测试。 |
| `docs/days/day-09.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
Turn 结束 ──► ModelMessagesTypeAdapter.dump_json(history) ──► SQLite config.db
                                                                    │
重启终端 ──► mini-pup chat --resume <id> / /resume <id>             ▼
             ModelMessagesTypeAdapter.validate_json(json) ──► 完整 list[ModelMessage]
```

1. **为什么必须用 `ModelMessagesTypeAdapter` 而不是自己写 `json.dumps`？**
   - `pydantic-ai` 的 `ModelMessage` 是一个带判别联合（discriminated union）的复杂结构，包含 `ModelRequest`、`ModelResponse`、时间戳、`ToolCallPart`、`ToolReturnPart`、`ThinkingPart` 等；
   - `ModelMessagesTypeAdapter` 是框架官方提供的 Pydantic `TypeAdapter[list[ModelMessage]]`，一行代码即可完成版本兼容的 JSON 序列化与严格类型反序列化，绝不丢失任何工具调用或思考上下文。
2. **短 ID + 唯一前缀匹配体验**：
   - 使用 `uuid4().hex[:8]` 作为会话 ID（如 `faba4dd8`），`/resume faba` 即可唯一命中，大幅降低终端输入成本。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**47 passed in 13.85s**（Day 1~Day 9 全量通过）

### 4.2 真实跨进程重启恢复实测（`deepseek:deepseek-v4-flash`）

```text
# 进程 1（Session faba4dd8）
you> 记住一个暗号：赤兔99，只回复收到。
收到
you> /exit

# 进程 2（重启终端，mini-pup chat --resume faba4dd8）
Session : faba4dd8 (resumed: 1 turns, 2 messages)
you> 我上次让你记住的暗号是什么？只回答暗号。
赤兔99
model=deepseek:deepseek-v4-flash | time=0.48s | ttft=0.46s | requests=1 | in=1498 | out=4 | total=1502
```

---

## 5. 明日预告（Day 10）

明天进入 **Day 10：上下文窗口监控与自动摘要压缩（Compaction）**，解决长对话撑爆上下文窗口的核心痛点，实现 token 占比监控、`/compact` 命令以及达到阈值时的自动摘要压缩。
