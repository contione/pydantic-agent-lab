# Day 18：安全沙箱与 Git Worktree 隔离

> 分支：`feat/day-18-worktree-sandbox`  
> 目标：实现独立 Git worktree 隔离工作区管理（`create_worktree` / `worktree_status_summary` / `remove_worktree` / `isolated_worktree`），支持 `mini-pup ask --worktree [--keep-worktree]` 在隔离分支上改代码与跑测试，退出自动展示改动摘要并清理，保证主分支零污染。

---

## 1. 今天具体实现了什么

1. **Git Worktree 隔离沙箱模块（`src/agent_lab/worktree.py`）**：
   - `find_repo_root()`、`create_worktree()`：在系统临时目录 `mini-pup-worktrees/` 下创建独立 worktree 与临时分支 `mini-pup/<id>`；
   - `worktree_status_summary()`：汇总隔离区未跟踪文件与 `git diff --stat`；
   - `remove_worktree()` 与 `isolated_worktree()` 上下文管理器：安全移除 worktree、清理临时分支并执行 `git worktree prune`。
2. **CLI `--worktree` / `--keep-worktree` 标志（`src/agent_lab/cli.py`）**：
   - `mini-pup ask --worktree` 启动即切换 `WorkspaceDeps.workspace_root` 至隔离 worktree；退出时以 Rich `Panel` 汇报改动摘要，默认自动清理，传 `--keep-worktree` 可保留分支供人工合并。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/worktree.py` | **新增** | Git worktree 隔离创建、状态汇总、清理与上下文管理器。 |
| `src/agent_lab/cli.py` | **修改** | `mini-pup ask` 新增 `--worktree` 与 `--keep-worktree` 选项，更新 `status`。 |
| `tests/test_day18_worktree.py` | **新增** | Day 18 单元测试（2 个用例）：验证隔离编辑零污染主仓库、自动清理与非 Git 目录报错。 |
| `docs/days/day-18.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**71 passed in 19.45s**
- 真实模型 `--worktree` 验收（`deepseek:deepseek-v4-flash`）：
  在隔离 worktree `mini-pup/ef60dd14` 中成功创建 `sandbox_demo.txt`（0.92s），退出自动展示 Worktree Summary 并清理，`git status` 确认主仓库零污染。

---

## 4. 明日预告（Day 19）

明天进入 **Day 19：Agent 自动化评测（Eval）与 SWE-bench Lite 评测 Harness**，在 `tests/evals/` 建立 5 个典型编码评测任务与 SWE-bench Lite 自动化评测适配器，一键输出通过率、平均耗时与 Token/费用报告。
