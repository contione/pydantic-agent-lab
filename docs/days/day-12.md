# Day 12：`AGENTS.md` 项目规则自动发现与动态系统提示词

> 分支：`feat/day-12-agents-md-rules`  
> 目标：实现向上逐级查找 `AGENTS.md` 与全局 `~/.mini_pup/AGENTS.md`、通过 `@agent.instructions` 动态拼装系统提示词（环境元信息 + 全局/项目规则 + 会话自定义指令），并在 REPL 中提供 `/system_prompt` 查看与编辑能力。

---

## 1. 今天具体实现了什么

1. **逐级规则发现与动态提示词组装（`src/agent_lab/rules.py`）**：
   - `discover_rules_files()` 先读取全局 `~/.mini_pup/AGENTS.md`，再从 `workspace_root` 向上回溯至 Git 仓库根目录（外层到内层排序，子目录规则优先级最高），自动去重并做单文件字符上限保护；
   - `build_dynamic_instructions()` 动态拼装运行环境元信息（工作区、权限模式、默认模型、OS、Python 版本）、发现的所有 `AGENTS.md` 规则以及会话临时追加指令（`deps.extra_instructions`）。
2. **动态指令接入与 REPL 命令（`src/agent_lab/agent.py`、`src/agent_lab/deps.py`、`src/agent_lab/repl.py`）**：
   - 主 Agent 的 `@agent.instructions` 钩子直接调用 `build_dynamic_instructions(ctx.deps)`；
   - REPL 新增 `/system_prompt`（查看完整拼装后的系统提示词与命中规则来源）、`/system_prompt add <text>`（运行时追加会话指令）、`/system_prompt reset`（清空追加指令）。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/rules.py` | **新增** | 实现 `discover_rules_files()` 与 `build_dynamic_instructions()`。 |
| `src/agent_lab/deps.py` | **修改** | `WorkspaceDeps` 新增 `extra_instructions: str = ""`。 |
| `src/agent_lab/agent.py` | **修改** | `@agent.instructions` 接入 `build_dynamic_instructions(ctx.deps)`。 |
| `src/agent_lab/repl.py` | **修改** | 新增 `/system_prompt [add <text>|reset]` 斜杠命令。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 进度。 |
| `tests/test_day12_rules.py` | **新增** | Day 12 单元测试（3 个用例）。 |
| `docs/days/day-12.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

- **`@agent.instructions(ctx: RunContext[WorkspaceDeps])`**：每次运行都会重新求值，因此用户在 REPL 中修改 `/system_prompt add ...` 或编辑仓库的 `AGENTS.md` 后，下一轮无需重启 Agent 即可即时生效。

---

## 4. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**57 passed in 17.44s**
- 真实模型验收（在临时目录放入含 `[DAY12-RULES-VERIFIED]` 约定的 `AGENTS.md`）：
  `deepseek:deepseek-v4-flash` 自动发现规则并在 0.90s 返回 `2+2=4。 [DAY12-RULES-VERIFIED]`。

---

## 5. 明日预告（Day 13）

明天进入 **Day 13：`SKILL.md` 技能系统（按需加载）**，实现 YAML frontmatter 轻量索引扫描与 `load_skill` 按需加载工具，并自带 `code-review` 技能。
