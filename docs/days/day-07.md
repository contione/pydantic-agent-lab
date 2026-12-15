# Day 7：文件写入与精准 Diff 编辑工具（`write_file` / `edit_file`）

> 分支：`feat/day-07-diff-edit-tools`  
> 目标：实现带唯一性校验的 `edit_file` 与受保护的 `write_file`，基于标准库 `difflib.unified_diff` 生成标准 Unified Diff，并通过 `FunctionToolResultEvent` + Rich `Syntax(..., "diff")` 在终端实时呈现彩色 Diff 预览。

---

## 1. 今天具体实现了什么

1. **写入与精准编辑工具集（`src/agent_lab/tools/edit.py`）**：
   - 使用 `pydantic-ai` 原生 `FunctionToolset[WorkspaceDeps](id="write-fs")` 独立承载写入/编辑工具，与只读 `readonly_fs_toolset` 职责分离；
   - **双重安全边界**：
     - 权限拦截：当 `ctx.deps.permission_mode == "read-only"` 时拒绝一切写入/编辑并返回清晰提示；
     - 路径边界：复用 `resolve_workspace_path()` 阻断 `../` 越界与外部绝对路径；
   - **`make_unified_diff()`**：基于 Python 标准库 `difflib.unified_diff` 生成标准 `--- a/<path>` / `+++ b/<path>` Unified Diff，并支持超长 Diff 自动截断与 `+added / -removed` 行数统计；
   - **`write_file(path, content, overwrite=False)`**：自动创建父目录；若目标文件已存在且 `overwrite=False`，拒绝误覆写并提示改用 `edit_file`；写入后返回 Unified Diff；
   - **`edit_file(path, old_text, new_text, replace_all=False)`**：
     - 拦截二进制文件、空 `old_text` 与无变更替换；
     - **唯一性校验**：若 `old_text` 未找到或匹配超过 1 次（且 `replace_all=False`），拒绝修改并返回可操作的重试指引（要求补充上下文行）；匹配唯一时精准替换并返回 Unified Diff。
2. **终端彩色 Unified Diff 实时预览（`src/agent_lab/agent.py`、`src/agent_lab/cli.py`）**：
   - `ask_stream()` 新增监听 `pydantic-ai` 原生 `FunctionToolResultEvent`，提供 `on_tool_result(tool_name, result_text)` 回调；
   - CLI 在检测到 `edit_file` / `write_file` 返回包含 Unified Diff 时，自动用 Rich `Panel` + `Syntax(diff_body, "diff", background_color="default")` 渲染彩色 Diff 预览框；
   - `create_agent()` 挂载 `toolsets=[readonly_fs_toolset, write_fs_toolset]`，更新 `status` 进度。
3. **离线单元测试（`tests/test_day07_diff_edit.py`）**：
   - 覆盖新文件创建与防误覆写、显式覆写 Diff、`edit_file` 未找到/多重匹配/唯一匹配替换、`read-only` 拦截与路径穿越拦截、`FunctionModel` 端到端自动编辑。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/tools/edit.py` | **新增** | 实现 `make_unified_diff()`、`write_file()`、`edit_file()` 与 `write_fs_toolset`。 |
| `src/agent_lab/tools/__init__.py` | **修改** | 导出 `write_fs_toolset` 与 `make_unified_diff`。 |
| `src/agent_lab/agent.py` | **修改** | `create_agent()` 挂载 `write_fs_toolset`；`ask_stream()` 监听 `FunctionToolResultEvent` 并透传 `on_tool_result` 回调。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 进度；新增 `_on_tool_result` 回调，在终端以彩色 `Syntax("diff")` 面板预览 `write_file` / `edit_file` 的 Unified Diff。 |
| `tests/test_day02_model_factory.py` | **修改** | 为纯文本 `TestModel` 显式加 `call_tools=[]`，避免测试调用写文件工具污染工作区。 |
| `tests/test_day05_repl.py` | **修改** | 同上，为 REPL 纯文本 `TestModel` 显式加 `call_tools=[]`。 |
| `tests/test_day07_diff_edit.py` | **新增** | Day 7 单元测试（5 个用例）：覆盖创建/覆写保护、唯一性校验、`read-only` 拦截、Unified Diff 生成与 Agent 端到端编辑。 |
| `docs/days/day-07.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

1. **为什么 Coding Agent 偏爱 search/replace `edit_file` 而不是整文件 `write_file`？**
   - **Token 成本与速度**：500 行的文件只改 3 行，`edit_file` 只需输出几行上下文而非重吐 500 行；
   - **防幻觉删代码**：整文件覆写时模型极易用 `# ... rest of file unchanged` 省略原有代码造成灾难性丢代码；
   - **确定性定位**：强制要求 `old_text` 在文件中**唯一匹配**，若不唯一直接报错让模型补充上下文重试，比按行号编辑（行号随上文改动漂移）更鲁棒。
2. **`FunctionToolResultEvent` 实时 UI 渲染**：
   - `pydantic-ai` 的 `run_stream_events()` 在工具执行完毕后会立刻发出 `FunctionToolResultEvent(part=ToolReturnPart(tool_name, content))`；
   - UI 层无需侵入工具实现（工具只返回纯文本 Unified Diff，保持完全可测试和模型可读），就能在终端实时弹出彩色 Diff 面板。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**40 passed in 7.43s**（Day 1~Day 7 全量通过）

### 4.2 真实模型自主编辑与执行验证（`deepseek:deepseek-v4-flash`）

在隔离临时目录创建初始 `calc.py`（仅含 `add()`），调用 `mini-pup ask -w <tmp> -p full` 让 Agent 自主读取并添加 `subtract()`：

```text
🔧 read_file({"path":"calc.py"})
🔧 edit_file({"path":"calc.py", ...})
┌──────────────── Edited calc.py (1 occurrence, +4/-0 lines) ─────────────────┐
│ --- a/calc.py                                                               │
│ +++ b/calc.py                                                               │
│ @@ -1,3 +1,7 @@                                                             │
│  def add(a: int, b: int) -> int:                                            │
│      return a + b                                                           │
│                                                                             │
│ +                                                                           │
│ +def subtract(a: int, b: int) -> int:                                       │
│ +    return a - b                                                           │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘

model=deepseek:deepseek-v4-flash | time=2.31s | ttft=2.19s | requests=3 | in=4421 | out=239 | total=4660
LIVE EDIT VERIFIED: 7
```

---

## 5. 明日预告（Day 8）

明天进入 **Day 8：Shell 工具执行与权限审批（`Read-Only` / `Ask` / `Full`）**，实现异步子进程 `run_shell`（带超时与输出截断）以及人机确认（Human-in-the-Loop）危险命令审批流。
