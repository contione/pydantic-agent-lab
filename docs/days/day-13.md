# Day 13：`SKILL.md` 技能系统（按需加载）

> 分支：`feat/day-13-skills-system`  
> 目标：实现现代 Coding Agent 的按需技能系统——启动时仅向系统提示词注入 YAML frontmatter 轻量索引（极省 token），触发时通过 `load_skill` 工具按需读取完整 `SKILL.md`，并内置 `skills/code-review/SKILL.md` 技能。

---

## 1. 今天具体实现了什么

1. **技能扫描器与按需加载工具（`src/agent_lab/skills.py`）**：
   - `parse_skill_frontmatter()`：解析 `SKILL.md` 头部 YAML frontmatter 的 `name` 与 `description`；
   - `discover_skills()`：按 `builtin` → `user (~/.mini_pup/skills/)` → `workspace (<repo>/skills/ & .mini_pup/skills/)` 优先级扫描技能目录；
   - `format_skills_index()`：仅输出精简的 `name: description` 索引，由 `rules.py` 自动注入动态指令（绝不把大篇幅 `SKILL.md` 正文塞入初始上下文）；
   - `skills_toolset` + `load_skill(name)`：模型判断任务匹配时按需调用，返回完整 `SKILL.md` 指导正文。
2. **自带 `code-review` 技能（`skills/code-review/SKILL.md`）**：
   - 提供结构化代码审查清单（正确性、安全边界、类型安全与单一事实来源）与标准输出模板（`Verdict` / `Findings` / `Suggested Improvements`）。
3. **REPL `/skills` 命令与集成（`src/agent_lab/agent.py`、`src/agent_lab/repl.py`、`src/agent_lab/cli.py`）**：
   - 主 Agent 挂载 `skills_toolset`（现共 7 个工具）；REPL 新增 `/skills` 命令展示已发现技能列表。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `skills/code-review/SKILL.md` | **新增** | 内置结构化代码审查技能。 |
| `src/agent_lab/skills.py` | **新增** | 实现 frontmatter 解析、多级目录扫描、轻量索引格式化与 `load_skill` 工具集。 |
| `src/agent_lab/rules.py` | **修改** | `build_dynamic_instructions()` 自动追加 `Available Skills` 轻量索引。 |
| `src/agent_lab/agent.py` | **修改** | 主 Agent 挂载 `skills_toolset`。 |
| `src/agent_lab/repl.py` | **修改** | 新增 `/skills` 斜杠命令。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 进度。 |
| `tests/test_day13_skills.py` | **新增** | Day 13 单元测试（3 个用例）。 |
| `docs/days/day-13.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**60 passed in 15.95s**
- 真实模型验收（`deepseek:deepseek-v4-flash`）：
  自主依次调用 `load_skill({"name":"code-review"})` → `read_file("src/agent_lab/deps.py")` → `grep_search(...)` → `read_file("src/agent_lab/tools/shell.py")`（4 次请求，6.11s），严格按技能模板输出 `Verdict: Approve with nits` 与具体行号级改进建议。

---

## 4. 明日预告（Day 14）

明天进入 **Day 14：MCP（Model Context Protocol）客户端接入**，直接使用 `pydantic-ai` 原生 `MCPServerStdio` / `MCPServerStreamableHTTP` 从 `mcp_servers.json` 加载外部工具，并支持 `/mcp` 管理与延迟加载。
