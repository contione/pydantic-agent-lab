# Day 8：Shell 工具执行与权限审批（`Read-Only` / `Ask` / `Full`）

> 分支：`feat/day-08-shell-approval`  
> 目标：实现异步子进程命令执行工具 `run_shell`（带超时控制、防僵尸进程强杀、输出截断与工作目录边界校验），结合命令风险分级与 `WorkspaceDeps` 审批回调落地三种权限模式（`read-only` / `ask` / `full`）的人机确认（Human-in-the-Loop）审批流。

---

## 1. 今天具体实现了什么

1. **依赖注入审批钩子（`src/agent_lab/deps.py`）**：
   - 新增 `ApprovalHandler = Callable[[str, str], bool]` 与 `WorkspaceDeps.approval_handler`；
   - 提供 `WorkspaceDeps.request_approval(action, detail)`，在无交互审批器（如后台脚本或未配置回调）时默认安全返回 `False`（deny by default）。
2. **异步 Shell 工具与命令风险分级（`src/agent_lab/tools/shell.py`）**：
   - 实现 `classify_command(command)` 将命令划分为三档：`safe` / `normal` / `dangerous`：
     - **`dangerous`**：命中高危模式（`rm -rf`、`del /s`、`Remove-Item -Recurse`、`git reset --hard`、`git push --force`、`git clean -f`、`curl ... | sh/iex` 等）；
     - **防链式绕过**：任何包含 `&&`、`||`、`;`、`|`、`>`、`` ` ``、`$(` 的复合命令绝不判为 `safe`；
     - **`safe`**：常见只读与测试检查命令前缀（`pytest`、`uv run pytest`、`ruff`、`git status/diff/log/branch`、`python --version` 等）；
   - 实现三种权限模式矩阵：
     - `read-only`：仅放行 `safe` 命令，阻止 `normal` 与 `dangerous`；
     - `ask`（默认）：`safe` 测试/只读命令自动执行，不打扰用户；`normal` 与 `dangerous` 暂停并触发人机确认弹窗；
     - `full`：自动放行全部工作区命令；
   - 实现 `async def run_shell(ctx, command, cwd=".", timeout_seconds=30)`：
     - `resolve_workspace_path()` 校验 `cwd` 不越界；
     - `asyncio.create_subprocess_shell` 异步执行 + `asyncio.wait_for(..., timeout=...)` 超时控制（超时后 `proc.kill()` + `await proc.wait()` 避免僵尸进程）；
     - 统一返回 `exit_code`、`risk`、`stdout`、`stderr` 并按 `12,000` 字符上限截断。
3. **CLI 交互式审批弹窗（`src/agent_lab/agent.py`、`src/agent_lab/cli.py`）**：
   - `create_agent()` 挂载 `shell_toolset`（当前共 6 个核心 Coding Agent 工具）；
   - 实现 `_cli_approval_handler()`：使用 Rich `Panel`（高危红框、普通黄框）展示命令详情与工作目录，通过 `typer.confirm("Allow this action?", default=False)` 等待确认；
   - 在 `_run_streaming_ask()` 中自动在弹窗前暂停 `status` spinner、确认后再恢复，避免终端输出错乱。
4. **离线单元测试（`tests/test_day08_shell.py`）**：
   - 覆盖风险分级（含链式命令绕过防护）、三种权限模式与审批批准/拒绝、`cwd` 路径穿越、超时强杀进程以及 `FunctionModel` 端到端调用。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/deps.py` | **修改** | 新增 `ApprovalHandler` 类型与 `WorkspaceDeps.approval_handler` / `request_approval()`。 |
| `src/agent_lab/tools/shell.py` | **新增** | 实现 `classify_command()`、`run_shell()` 与 `shell_toolset`。 |
| `src/agent_lab/tools/__init__.py` | **修改** | 导出 `shell_toolset` 与 `classify_command`。 |
| `src/agent_lab/agent.py` | **修改** | `create_agent()` 挂载 `shell_toolset`。 |
| `src/agent_lab/cli.py` | **修改** | 实现 `_cli_approval_handler()`；流式执行时在审批前暂停 spinner；在 `ask` / `chat` 注入审批器并更新 `status`。 |
| `tests/test_day08_shell.py` | **新增** | Day 8 单元测试（4 个用例）：覆盖风险分级、三档权限与审批流、超时/路径拦截与端到端调用。 |
| `docs/days/day-08.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
run_shell(command, cwd, timeout)
    ├── 1. resolve_workspace_path(cwd)      ──► 拦截工作区外目录
    ├── 2. classify_command(command)        ──► safe / normal / dangerous
    ├── 3. permission_mode 检查
    │       ├── read-only + non-safe        ──► 直接拒绝
    │       ├── ask + non-safe              ──► 暂停 spinner ──► Rich Panel + typer.confirm
    │       └── safe 或 full                ──► 自动放行
    └── 4. asyncio.create_subprocess_shell  ──► asyncio.wait_for(timeout) ──► 返回 exit_code + 截断输出
```

1. **为什么把 `approval_handler` 放进 `WorkspaceDeps` 而不是在工具里直接调用 `input()`？**
   - 工具保持**UI 无关**，未来不管是 CLI、TUI、Web UI（FastAPI/SSE）还是 SWE-bench 自动化评测（`full` 模式无人工交互），只需注入不同审批器即可；
   - 单元测试可以直接注入 `approve` / `deny` 函数，100% 确定性测试审批路径，不卡死 stdin。
2. **安全细节：链式命令防绕过**：
   - 单纯做前缀匹配 `startswith("pytest")` 会被 `pytest && rm -rf /` 绕过；因此 `classify_command()` 先扫描高危正则，再拦截所有 shell 连接符/重定向符，最后才做安全白名单匹配。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**44 passed in 11.88s**（Day 1~Day 8 全量通过）

### 4.2 真实模型自主运行测试命令实测（`deepseek:deepseek-v4-flash`）

```powershell
uv run mini-pup ask -p ask -m deepseek:deepseek-v4-flash '请用 run_shell 运行 uv run pytest tests/test_cli.py -v，并只用一句话汇报退出码和测试结果。'
```

实测输出：

```text
我会运行这个命令。
🔧 run_shell({"command":"uv run pytest tests/test_cli.py -v","timeout_seconds":120})
退出码 0，tests/test_cli.py 中的 1 个测试（test_status_command）全部通过。

model=deepseek:deepseek-v4-flash | time=4.47s | ttft=0.48s | requests=2 | in=3299 | out=97 | total=3396
```

---

## 5. 明日预告（Day 9）

明天进入 **Day 9：会话持久化（SQLite）与 `/resume` 恢复**，直接对标 Code Puppy 1.0 / `pydantic-ai-pax` 的 `config.db` 架构，使用 `pydantic-ai` 原生 `ModelMessagesTypeAdapter` 将多轮对话持久化到 SQLite，并支持 `/sessions` 与 `/resume <id>` 跨终端恢复上下文。
