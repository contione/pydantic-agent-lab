# Day 6：只读工作区工具（`list_dir` / `read_file` / `grep_search`）

> 分支：`feat/day-06-readonly-tools`  
> 目标：基于 `pydantic-ai` 原生 `FunctionToolset[WorkspaceDeps]` 实现只读工作区工具箱（目录浏览、按行读文件、正则搜索），加上防路径穿越校验与大文件/多结果截断保护，并将流式引擎升级为 `agent.run_stream_events()` 以完整支持多步工具调用。

---

## 1. 今天具体实现了什么

1. **只读工作区工具箱（`src/agent_lab/tools/fs.py`、`src/agent_lab/tools/__init__.py`）**：
   - 使用 `pydantic-ai` 原生 `FunctionToolset[WorkspaceDeps](id="readonly-fs", instructions=...)` 组织工具，天然对齐后续 `Capability` 模块化架构；
   - **安全边界（`resolve_workspace_path`）**：统一 `.resolve()` + `is_relative_to(root)` 校验，严格阻断 `../` 相对穿越、外部绝对路径及指向工作区外的符号链接；
   - **`list_dir(path, max_depth, max_entries)`**：递归展示工作区目录树与文件大小，自动跳过 `.git` / `.venv` / `__pycache__` / `node_modules` 等噪音目录，超出 `max_entries` 自动截断提示；
   - **`read_file(path, start_line, end_line, max_lines)`**：按 1-based 行号切片读取并附行号前缀（`  12 | ...`），内置二进制文件拦截（`\x00` 探测）以及行数（200 行）+ 字符数（16,000 字符）双重截断与翻页提示；
   - **`grep_search(pattern, path, file_glob, case_sensitive, max_matches)`**：正则搜索，支持 `file_glob` 过滤和忽略大小写，自动跳过噪音目录、二进制文件和超大文件，非法正则返回友好错误信息。
2. **多步工具调用流式引擎升级（`src/agent_lab/agent.py`、`src/agent_lab/cli.py`）**：
   - 实测发现：`agent.run_stream()` 在模型输出过渡文本（如 `"I'll browse the directory..."`）并同时发出工具调用时会提前结束；
   - 将 `ask_stream()` 升级为 `pydantic-ai` 原生 **`agent.run_stream_events()`**，完整处理 `PartStartEvent` / `PartDeltaEvent` / `FunctionToolCallEvent` / `AgentRunResultEvent` 多步循环；
   - CLI 新增 `on_tool_call` 回调，在终端实时展示 `🔧 list_dir(...)` / `🔧 read_file(...)` 工具调用轨迹；
   - `mini-pup ask` 补充 `-w/--workspace` 和 `-p/--permission` 参数并透传 `WorkspaceDeps`。
3. **离线单元测试（`tests/test_day06_readonly_tools.py`）**：
   - 覆盖路径穿越拦截、噪音目录忽略与深度/条目截断、行号切片/二进制保护、正则与 glob 过滤、`FunctionModel` 端到端多步工具调用。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/tools/__init__.py` | **新增** | 导出 `readonly_fs_toolset` 与 `resolve_workspace_path`。 |
| `src/agent_lab/tools/fs.py` | **新增** | 实现 `resolve_workspace_path()` 路径安全校验与 `list_dir` / `read_file` / `grep_search` 三个只读工具，注册到 `readonly_fs_toolset`。 |
| `src/agent_lab/agent.py` | **重构** | `create_agent()` 挂载 `toolsets=[readonly_fs_toolset]`；`ask_stream()` 升级为 `agent.run_stream_events()`，新增 `on_tool_call` 回调支持多步工具调用流式输出。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 进度；`ask` 命令支持 `-w/--workspace` 与 `-p/--permission`；流式渲染新增 `🔧 tool(args)` 实时工具调用轨迹显示。 |
| `tests/test_day01_ask.py` | **修改** | 为纯文本 `TestModel` 单测显式设置 `call_tools=[]`（避免 `TestModel` 默认 `call_tools='all'` 触发工具调用）。 |
| `tests/test_day03_streaming.py` | **修改** | 同上，为纯流式单测显式设置 `TestModel(call_tools=[], ...)`。 |
| `tests/test_day06_readonly_tools.py` | **新增** | Day 6 单元测试（5 个用例）：覆盖安全边界、3 个只读工具全部核心分支及 Agent 多步工具调用闭环。 |
| `docs/days/day-06.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
async with agent.run_stream_events(prompt, deps=workspace_deps) as events:
    ├── PartStartEvent / PartDeltaEvent  ──► 增量文本 ──► 块级 Markdown 渲染
    ├── FunctionToolCallEvent            ──► 终端展示 🔧 list_dir / read_file / grep_search
    │        └── pydantic-ai 自动执行 toolset 工具并回传 ToolReturnPart 进入下一轮
    └── AgentRunResultEvent              ──► 最终 .output / .usage / .all_messages()
```

1. **为什么用 `FunctionToolset[WorkspaceDeps]` 而不是把 `@agent.tool` 全堆在 `agent.py`？**
   - `FunctionToolset` 是 `pydantic-ai` 原生的工具集合抽象，自带 `id` 与工具集专属 `instructions`；
   - 工具按领域拆分为 `tools/fs.py`（后续还有写/编辑、Shell 等），可按权限或场景灵活组合传给 `Agent(..., toolsets=[...])`。
2. **踩坑记录：`agent.run_stream()` vs `agent.run_stream_events()`**：
   - 当模型一边说“我来帮你看一下目录”一边发出 `tool_call` 时，`agent.run_stream()` 会把第一段过渡文本误判为最终输出并提前结束（`requests=1`）；
   - `agent.run_stream_events()` 会跑完整个多步工具调用状态机，直到产出 `AgentRunResultEvent` 才结束，是 Coding Agent 流式交互的正确官方姿势。
3. **`TestModel(call_tools=...)` 的行为**：
   - `TestModel` 默认 `call_tools='all'`，一旦 Agent 注册了工具，它会按自动生成的 JSON Schema 依次调用所有工具（2 次请求）；在只测纯文本回答的单测中需要显式传 `call_tools=[]`。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**35 passed in 6.38s**（Day 1~Day 6 全量通过）

### 4.2 真实仓库代码自主阅读实测（`deepseek:deepseek-v4-flash`）

```powershell
uv run mini-pup ask -m deepseek:deepseek-v4-flash -p read-only "请用工具浏览 src/agent_lab/ 目录，找出有哪些 Python 模块，并查阅 model_factory.py 说明它如何避免重复造轮子（用 3~5 行简明回答）。"
```

实测输出：

```text
I'll inspect the directory and the file.
🔧 list_dir({"path":"src/agent_lab","max_depth":3})
🔧 grep_search({"pattern":"def |class |import |from ","path":"src/agent_lab/model_factory.py","max_matches":80})
🔧 read_file({"path":"src/agent_lab/model_factory.py","start_line":1,"end_line":180})

Python 模块（src/agent_lab/）
 • __init__.py、agent.py、cli.py、config.py、deps.py、intent.py、model_factory.py、repl.py
 • tools/__init__.py、tools/fs.py

model_factory.py 如何避免重复造轮子（3~5 行）
 • 定位为薄封装，内置 provider 直接交给 infer_model(spec.canonical) 处理，并用 infer_provider_class() 识别内置厂商。
 • 自定义 base_url/api_key_env 时通过 infer_model(..., provider_factory=...) 注入 kwargs，不重复实现分发。
 • 仅在未知网关或 mode="openai-compatible" 时回退到 OpenAICompatibleProvider + OpenAIChatModel。

model=deepseek:deepseek-v4-flash | time=3.66s | ttft=0.45s | requests=3 | in=6727 | out=573 | total=7300
```

---

## 5. 明日预告（Day 7）

明天进入 **Day 7：文件写入与精准 Diff 编辑工具（`write_file` / `edit_file`）**，实现带唯一性校验的 search/replace 精准编辑、彩色 Unified Diff 终端预览以及 `read-only` 权限拦截。
