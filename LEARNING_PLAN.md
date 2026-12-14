# 21 天深度精通计划：基于 Pydantic AI 体系打造迷你 Coding Agent

> 每天 30~60 分钟，**1 天 1 个可运行小迭代 + 1 次 Commit**，完整掌握 `pydantic-ai` → `pydantic-ai-harness` → `pydantic-ai-pax`（Code Puppy 1.0 同源架构）的实战开发。

---

## Phase 1：核心引擎与模型抽象（Day 1 – Day 5）

### Day 1：项目脚手架与第一个 `pydantic-ai` Agent
- **学习目标**：理解 `Agent`、`Model`、`RunResult` 的最小闭环，跑通第一个对话命令。
- **编码任务**：实现 `mini-pup ask "你的问题"`，支持调用 `deepseek` / `openai-chat` 三方中转站。
- **验收标准**：终端成功输出模型回答及本次请求的 `usage`（input/output tokens）。

### Day 2：多模型工厂与安全密钥管理
- **学习目标**：参考 Code Puppy 1.0，掌握 `provider:model_id` 解析、自定义 `base_url` 与环境变量/凭据库解耦。
- **编码任务**：编写 `src/agent_lab/config.py` 与 `model_factory.py`，支持通过配置文件切换 DeepSeek / GPT / Claude / Kimi。
- **验收标准**：`mini-pup ask -m deepseek:deepseek-v4-flash "..."` 与 `-m anthropic:claude-sonnet-4-5` 均可切换调用。

### Day 3：流式输出与 Rich 终端渲染
- **学习目标**：掌握 `agent.run_stream()`、异步事件流（`stream_text` / `agent.iter()`）和 Markdown 实时渲染。
- **编码任务**：改造 CLI 为实时流式输出，显示思考状态、token 统计与耗时。
- **验收标准**：回答逐字流式渲染，支持 `Ctrl+C` 优雅中断。

### Day 4：强类型结构化输出与依赖注入（`RunContext`）
- **学习目标**：掌握 `pydantic-ai` 最核心的优势——`output_type=BaseModel` 与 `deps_type` 依赖注入。
- **编码任务**：设计 `WorkspaceDeps`（工作区路径、权限模式、配置对象），实现一个结构化代码意图分类器。
- **验收标准**：编写 pytest 验证结构化输出字段校验与依赖注入。

### Day 5：交互式 REPL 与斜杠命令系统
- **学习目标**：构建多轮交互循环（`message_history` 传递）与斜杠命令路由器（`/help`, `/model`, `/clear`, `/cost`, `/exit`）。
- **编码任务**：实现 `mini-pup chat` 交互模式。
- **验收标准**：可连续多轮对话并随时 `/model` 切换模型不丢上下文。

---

## Phase 2：Coding Agent 核心能力（Day 6 – Day 11）

### Day 6：只读工作区工具（`list_dir` / `read_file` / `grep_search`）
- **学习目标**：掌握 `@agent.tool` 注册、参数 Schema 自动生成、大文件截断与防路径穿越安全校验。
- **编码任务**：在 `src/agent_lab/tools/fs.py` 实现目录浏览、按行读文件、正则搜索。
- **验收标准**：Agent 能自主阅读本仓库代码并准确回答架构问题。

### Day 7：文件写入与精准 Diff 编辑工具（`write_file` / `edit_file`）
- **学习目标**：理解为什么 Coding Agent 偏爱 search/replace diff 而不是整文件覆写，以及如何展示彩色 Diff。
- **编码任务**：实现带唯一性校验的 `edit_file` 和终端 Unified Diff 预览。
- **验收标准**：让 Agent 自主给本项目添加一个小函数并通过测试。

### Day 8：Shell 工具执行与权限审批（Read-Only / Ask / Full）
- **学习目标**：实现异步子进程命令执行、超时控制、输出截断与人机确认（Human-in-the-Loop）审批流。
- **编码任务**：实现 `run_shell` 工具与三种权限模式（类似 Code Puppy 的 `read-only` / `ask` / `full`）。
- **验收标准**：危险命令会暂停弹窗确认，普通测试命令可自动运行并返回 exit code。

### Day 9：会话持久化（SQLite）与 `/resume` 恢复
- **学习目标**：掌握 `pydantic-ai` 的 `ModelMessagesTypeAdapter` 序列化/反序列化，参考 Pax `config.db` 设计会话表。
- **编码任务**：实现会话自动保存、`/sessions` 列表与 `/resume <id>` 恢复历史对话。
- **验收标准**：重启终端后恢复上次会话，上下文完整保留。

### Day 10：上下文窗口监控与自动摘要压缩（Compaction）
- **学习目标**：解决长对话撑爆上下文窗口的核心痛点，实现 token 占比状态条与历史消息压缩策略。
- **编码任务**：实现 `/compact` 命令与达到阈值（如 80%）时的自动摘要压缩。
- **验收标准**：压缩后 token 数显著下降，且保留关键工作上下文。

### Day 11：费用统计（`genai-prices`）与错误重试/降级链（`FallbackModel`）
- **学习目标**：接入 `genai-prices` 实时估算每轮成本，使用 `FallbackModel` 实现主模型失败自动切换备选模型。
- **编码任务**：实现 `/cost`、`/usage` 明细表与 `chain:` 降级配置。
- **验收标准**：模拟主模型报错时自动切到备用模型完成回答。

---

## Phase 3：主流生态协议与高级编排（Day 12 – Day 16）

### Day 12：`AGENTS.md` 项目规则自动发现与动态系统提示词
- **学习目标**：掌握 `@agent.instructions` 动态拼装系统提示词（全局规则 + 仓库 `AGENTS.md` + 环境元信息）。
- **编码任务**：实现逐级向上查找 `AGENTS.md` 与 `/system_prompt` 查看/编辑命令。
- **验收标准**：在测试目录放一份 `AGENTS.md`，Agent 自动遵守其中约定。

### Day 13：`SKILL.md` 技能系统（按需加载）
- **学习目标**：理解现代 Agent 的 Skills 机制——启动时只注入 YAML frontmatter 索引，触发时再按需读取完整 `SKILL.md` 省 token。
- **编码任务**：实现技能扫描器与 `load_skill` 工具，编写 1 个自带的 `code-review` 技能。
- **验收标准**：Agent 能根据任务自动发现并按需加载对应技能完成审查。

### Day 14：MCP（Model Context Protocol）客户端接入
- **学习目标**：使用 `pydantic-ai` 原生 MCP 支持（`MCPServerStdio` / `MCPServerStreamableHTTP`）接入外部工具生态。
- **编码任务**：支持从 `mcp_servers.json` 加载 MCP Server，实现 `/mcp` 管理命令与延迟加载（`defer_loading`）。
- **验收标准**：成功挂载一个本地或官方 MCP Server 并在对话中调用其工具。

### Day 15：Subagent 子 Agent 委派与并行探索
- **学习目标**：掌握“主 Agent 规划 + 只读 Research Subagent 并行调研”的经典多 Agent 模式，避免主上下文污染。
- **编码任务**：实现 `delegate_task` 工具，支持为子 Agent 指定独立更轻量的模型（如 `deepseek-v4-flash`）。
- **验收标准**：主 Agent 能并发派发 2 个子任务调研不同模块并汇总结论。

### Day 16：深入源码拆解 `pydantic-ai-harness` 与 `pydantic-ai-pax`
- **学习目标**：带着前 15 天的实战经验，通读 `pydantic-ai-harness` 的 Capability 抽象与 Code Puppy 1.0 的 `distribution.py` 源码。
- **编码任务**：将 `mini-pup` 的核心工具/规则重构为标准的 `Capability` 风格模块。
- **验收标准**：输出一份《从 mini-pup 看 Pax/Code Puppy 架构对比笔记》到 `docs/`。

---

## Phase 4：生产级工程化与收尾（Day 17 – Day 21）

### Day 17：自定义插件系统（Plugin Architecture）
- **学习目标**：参考 Pax 插件机制，支持从 `~/.mini_pup/plugins/` 动态发现、启用、禁用用户自定义插件（注册工具/命令/提示词）。
- **编码任务**：实现插件加载器与 `/plugins` 命令，并写一个示例 `git-helper` 插件。
- **验收标准**：无需改主程序代码，放入插件文件重启即生效。

### Day 18：安全沙箱与 Git Worktree 隔离
- **学习目标**：理解 Coding Agent 在隔离环境中改代码与跑测试的工程实践（`git worktree` + Docker/受限目录沙箱）。
- **编码任务**：实现 `mini-pup -w` 自动创建独立 Git worktree 工作区并在退出时提示合并或清理。
- **验收标准**：Agent 在 worktree 中改代码并跑通测试，主分支零污染。

### Day 19：Agent 自动化评测（Eval）与回归测试
- **学习目标**：解决“改了提示词或换了模型不知道有没有变差”的问题，用 `TestModel` 做确定性单测 + 真实任务集做 Eval 评分。
- **编码任务**：在 `tests/evals/` 建立 5 个典型编码评测用例（读代码、修 Bug、写单测、工具调用准确率）。
- **验收标准**：一键运行评测脚本输出通过率、平均耗时与 token 成本报告。

### Day 20：OpenTelemetry（OTel）可观测性与追踪
- **学习目标**：接入 OpenTelemetry / Logfire（或本地 Jaeger/控制台 Span 导出），透视每一次 LLM 调用、工具耗时与失败原因。
- **编码任务**：为 `mini-pup` 接入 `Agent.instrument_all()` 与自定义工具 Span 属性。
- **验收标准**：一次复杂多步任务执行后，能清晰查看完整 Trace 树。

### Day 21：打包发布、本地 Web UI 预览与项目复盘
- **学习目标**：将 `mini-pup` 打包为 `uv tool install` 可全局安装的 CLI，并补一个极简 FastAPI/SSE 本地 Web 对话页。
- **编码任务**：完善 CLI 打包、README、GitHub Actions CI（ruff + pytest）并打 `v1.0.0` Tag。
- **验收标准**：全球可复现安装，GitHub Pages 完整记录 21 天迭代成果。
