# Day 4：强类型结构化输出与依赖注入（`RunContext`）

> 分支：`feat/day-04-structured-deps`  
> 目标：掌握 `pydantic-ai` 最核心的两大优势——`output_type=BaseModel`（强类型结构化输出与自动校验重试）和 `deps_type` + `RunContext[DepsT]`（运行时依赖注入），设计 `WorkspaceDeps` 并实现结构化代码意图分类器。

---

## 1. 今天具体实现了什么

1. **统一运行时依赖注入对象 `WorkspaceDeps`（`src/agent_lab/deps.py`）**：
   - 定义 `PermissionMode = Literal["read-only", "ask", "full"]` 与不可变数据类 `WorkspaceDeps`（包含规范化后的 `workspace_root: Path`、`permission_mode`、`config: AppConfig`）。
   - 提供 `can_write` 属性与 `context_summary()`，统一为后续文件工具、Shell 权限审批（Day 6~Day 8）和动态系统指令提供上下文。
2. **强类型代码意图分类器（`src/agent_lab/intent.py`）**：
   - 定义 Pydantic v2 输出模型 `CodeIntent`（`category`、`summary`、`requires_write`、`risk_level`、`confidence`、`suggested_steps`、`blocked_by_permission`），带字段长度与数值范围约束。
   - 使用 `Agent[WorkspaceDeps, CodeIntent](output_type=CodeIntent, deps_type=WorkspaceDeps)` 构造强类型分类器：
     - 通过 `@agent.instructions` 注入 `RunContext[WorkspaceDeps]`，让模型实时感知当前工作区路径与权限模式；
     - 通过 `@agent.output_validator` 实现业务级一致性校验：如果 `permission_mode == "read-only"` 且 `requires_write=True` 但模型漏标 `blocked_by_permission=True`（或反之），抛出 `ModelRetry(...)` 触发 `pydantic-ai` 自动把错误原因反馈给模型并重试修正。
3. **持续重构主 Agent 与新增 CLI 命令（`src/agent_lab/agent.py`、`src/agent_lab/cli.py`）**：
   - 将主 `create_agent()` 同步升级为 `Agent[WorkspaceDeps, str]`，统一依赖注入体系；
   - 新增 `mini-pup classify "<prompt>"` 命令，支持 `-p/--permission`（`read-only`/`ask`/`full`）、`-w/--workspace`、`-m/--model`、`-c/--config` 与 `--json` 原始 JSON 输出。
4. **确定性单元测试（`tests/test_day04_structured_deps.py`）**：
   - 覆盖 Pydantic Schema 字段校验、`FunctionModel` 验证 `RunContext[WorkspaceDeps]` 动态指令注入、`@agent.output_validator` 触发 `ModelRetry` 自动二次重试、`TestModel(custom_output_args=...)` 以及 `mini-pup classify`（Rich 表格与 `--json`）。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/deps.py` | **新增** | 定义 `PermissionMode` 与 `WorkspaceDeps`（工作区路径、权限模式、配置对象），作为全项目统一的依赖注入容器。 |
| `src/agent_lab/intent.py` | **新增** | 定义强类型输出模型 `CodeIntent`、`create_intent_classifier()`（含 `@agent.instructions` 与 `@agent.output_validator`）和 `classify_intent()`。 |
| `src/agent_lab/agent.py` | **重构** | 将主 Agent 升级为 `Agent[WorkspaceDeps, str]`，在 `ask_once()` / `ask_stream()` 中支持传入 `WorkspaceDeps`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 阶段信息；新增 `mini-pup classify` 子命令，支持 Rich 表格渲染和 `--json` 输出。 |
| `tests/test_day04_structured_deps.py` | **新增** | Day 4 单元测试（5 个用例）：验证 Schema 校验、`RunContext` 注入、`ModelRetry` 重试机制、`TestModel` 结构化输出和 CLI 命令。 |
| `docs/days/day-04.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
WorkspaceDeps(workspace_root, permission_mode, config)
                     │  deps=deps
                     ▼
     Agent[WorkspaceDeps, CodeIntent]
        ├── @agent.instructions(ctx: RunContext[WorkspaceDeps])
        │       └── 动态注入工作区与权限上下文到请求指令
        ├── output_type=CodeIntent
        │       └── 自动生成 JSON Schema 并用 Pydantic v2 校验返回
        └── @agent.output_validator(ctx, output)
                └── 业务规则不满足时 raise ModelRetry(...) 自动反馈重试
                     │
                     ▼
        AgentRunResult[CodeIntent]  ──► .output (严格类型为 CodeIntent)
```

1. **为什么 `Agent[DepsT, OutputT]` 是 `pydantic-ai` 的灵魂？**
   - 传统写法靠 prompt 祈祷模型“请只返回合法 JSON”，再手写 `json.loads()` + `try/except`；
   - `pydantic-ai` 直接将 `BaseModel` 作为 `output_type`：自动把 Pydantic Schema 传给模型、自动反序列化校验，校验失败时自动把错误详情作为反馈发回模型重试，调用方拿到的 `result.output` 在静态类型检查和运行时都 100% 是 `CodeIntent`。
2. **`RunContext[WorkspaceDeps]` 依赖注入**：
   - 把“运行时环境状态”（当前目录、权限模式、配置、未来的数据库连接/审批器）和“Agent 定义”解耦；
   - 同一个 `Agent` 实例可以在不同请求中传入不同的 `WorkspaceDeps`（例如单测里传入 `tmp_path` + `read-only`），天然可测、无全局可变状态污染。
3. **`@agent.output_validator` + `ModelRetry`**：
   - Pydantic 模型字段校验只能检查静态约束（如 `0 <= confidence <= 1`），而 `@agent.output_validator` 能拿到 `ctx.deps`，从而做**依赖运行时上下文的动态业务校验**（例如 `read-only` 模式下写操作必须标记 `blocked_by_permission=True`）。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**26 passed in 6.26s**（Day 1~Day 4 全量用例通过，含 `ModelRetry` 二次重试确定性测试）

### 4.2 真实模型冒烟测试（`deepseek:deepseek-v4-flash`）

```powershell
uv run mini-pup classify -m deepseek:deepseek-v4-flash -p read-only "帮我重构 src/agent_lab/cli.py 并删除冗余代码"
```

实测输出：

```text
Category        │ refactor
Summary         │ 用户要求重构 src/agent_lab/cli.py 并删除冗余代码，需要修改文件内容。
Requires Write  │ yes
Risk Level      │ medium
Confidence      │ 96%
Permission Mode │ read-only
Blocked         │ yes (read-only)
Suggested Steps │ 1. 读取 src/agent_lab/cli.py 及相关调用方，梳理职责与重复逻辑
                │ 2. 识别冗余代码（未使用的导入、函数、重复分支）并列出重构方案
                │ 3. 在获得写入权限后重写 cli.py，保持公开接口与行为不变
                │ 4. 运行现有测试/静态检查验证无回归

model=deepseek:deepseek-v4-flash | time=1.40s | requests=1 | in=623 | out=284 | total=907
```

---

## 5. 明日预告（Day 5）

明天我们将构建 **交互式 REPL 与斜杠命令系统（`mini-pup chat`）**，通过 `message_history` 保持多轮上下文，并支持 `/help`、`/model`、`/clear`、`/cost`、`/exit` 等斜杠命令。
