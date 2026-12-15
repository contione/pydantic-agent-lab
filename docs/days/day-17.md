# Day 17：自定义插件系统（Plugin Architecture）

> 分支：`feat/day-17-plugin-system`  
> 目标：参考 Code Puppy 1.0 / `pydantic-ai-pax` 插件架构，实现从内置 `plugins/`、用户目录 `~/.mini_pup/plugins/` 与项目目录 `.mini_pup/plugins/` 动态发现、启用、禁用 `AbstractCapability` 插件，并提供示例插件 `git-helper` 与 `/plugins` / `mini-pup plugins` 管理命令。

---

## 1. 今天具体实现了什么

1. **动态插件加载器与启停状态管理（`src/agent_lab/plugins/loader.py`）**：
   - 极简插件契约：任何 `.py` 文件只要导出 `PLUGIN_NAME`、`PLUGIN_DESCRIPTION` 与 `create_capability() -> AbstractCapability[WorkspaceDeps]`，无需修改主程序代码即可自动挂载；
   - `PluginManager` 支持三级目录发现（`builtin` → `user` → `workspace`）、启停状态持久化至 `~/.mini_pup/plugins_state.json`，以及损坏插件隔离告警（不崩溃主程序）。
2. **示例插件（`plugins/git_helper.py`）**：
   - 提供 `GitHelperCapability` 与只读 `git_summary(recent_commits=5)` 工具。
3. **CLI & REPL 集成（`src/agent_lab/cli.py`、`src/agent_lab/repl.py`）**：
   - 流式调用自动挂载所有已启用插件的 `AbstractCapability`；
   - 新增 `/plugins [enable|disable <name>]` 与 `mini-pup plugins [--enable/--disable <name>]` 命令。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/plugins/__init__.py` | **新增** | 导出 `PluginManager` 与 `LoadedPlugin`。 |
| `src/agent_lab/plugins/loader.py` | **新增** | 动态加载插件文件、启停状态持久化与 `active_capabilities()`。 |
| `plugins/git_helper.py` | **新增** | 内置示例插件 `git-helper`（注册 `git_summary` 工具）。 |
| `src/agent_lab/repl.py` | **修改** | 新增 `render_plugins_table()` 与 `/plugins` 斜杠命令。 |
| `src/agent_lab/cli.py` | **修改** | 自动挂载已启用插件；新增 `mini-pup plugins` 子命令并更新 `status`。 |
| `tests/test_day17_plugins.py` | **新增** | Day 17 单元测试（2 个用例）。 |
| `docs/days/day-17.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**69 passed in 15.81s**
- 真实模型验收（`deepseek:deepseek-v4-flash`）：
  Banner 显示 `tools: 10 • capabilities: 7`，自主调用 `🔧 git_summary({"recent_commits":3})`，1.27s 准确汇报当前分支与最近 3 条提交。

---

## 4. 明日预告（Day 18）

明天进入 **Day 18：安全沙箱与 Git Worktree 隔离**，实现 `mini-pup --worktree` 自动创建独立 Git worktree 隔离工作区并在退出时支持合并或清理，确保主分支零污染。
