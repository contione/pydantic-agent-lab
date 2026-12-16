# Day 22 — SWE-bench Lite 本地打分链路加固（修复会算错分数的 5 个 bug）

> 本日不属于最初 21 天计划，是 `v1.0.0` 发布后针对 **AGENTS.md 强制验收项「SWE-bench Lite 官方 Resolved Rate」**
> 的一次专项加固：不新增功能，只把已经写好但从没真正跑通的打分链路修到「能跑出可信分数」。

---

## 1. 本日目标与具体实现了什么

**目标**：让 `mini-pup` 生成的 `predictions.jsonl` 能在官方
[`swebench.harness.run_evaluation`](https://www.swebench.com/lite.html) 里跑出**真实、可信**的 Resolved Rate。

**背景**：Day 19 交付了 SWE-bench 适配层、Day 21 交付了批处理脚本与 Actions 工作流，但这条链路
**从未真正执行过**（本机无 Docker）。本次逐行审计后发现 5 个「不报错但会静默污染分数」的缺陷，全部修复：

| # | 缺陷 | 后果 | 修复 |
| :--- | :--- | :--- | :--- |
| 1 | `_extract_patch` 用裸 `git diff` | **`write_file` 新建的文件是 untracked，`git diff` 完全不含它们**，正确修复被判成空 patch | `git add --all --intent-to-add` + `git diff HEAD` |
| 2 | 复用仓库只 `checkout --force` + `clean -fdx` | `--intent-to-add` 写进 index 的条目 `git clean` **不会删**（clean 只清 untracked），下一题会带上上一题的残留文件 | 重置序列改为 `checkout --force` → `reset --hard` → `clean -fdx` |
| 3 | `ModelFactory()` 空构造 | 忽略 `mini-pup.toml`，自定义网关 `base_url` / `api_key_env` 在批量跑分时全部失效 | `ModelFactory(load_config())` |
| 4 | 无单题时间上限、结果一次性落盘 | 一题卡死整夜挂死；跑到第 150 题崩溃前面全丢 | 新增 `--timeout`（默认 900s，超时仍导出已写的部分 patch）+ 逐题 `flush` + `--resume` 断点续跑 |
| 5 | `model_name_or_path = "mini-pup/deepseek:..."` | 官方 harness 用该字段拼报告文件名，`/` 与 `:` 会写坏路径 | `mini-pup-deepseek-deepseek-v4-flash`（无路径分隔符） |

另外两处工程化收尾：

- **数据集导出脚本独立成文件**（原先塞在 GitHub Actions 的 `python -c` 字符串里，本地跑分无法复用）。
- **默认模型只构造一次**（原来每题都 `ModelFactory().create(...)`），并改写 prompt：明确告知
  「这个 checkout 没装依赖，别浪费轮次 `pip install`」，把 5 步预算省给真正的定位与修复。

---

## 2. 新增 / 修改的文件

| 文件 | 类型 | 职责与关键代码 |
| :--- | :--- | :--- |
| `src/agent_lab/evals.py` | 修改 | 新增 `_run_git` / `prepare_repo_checkout` / `extract_repo_patch` 三个公共函数。仓库克隆与 patch 提取逻辑从脚本**下沉到库里**，成为 Single Source of Truth，才能被单测覆盖：<br>`extract_repo_patch` 先 `git add --all --intent-to-add` 再 `git diff HEAD`；`prepare_repo_checkout` 固定 `checkout --force → reset --hard → clean -fdx` 三步重置 |
| `scripts/run_swebench_lite.py` | 重写 | 退化成**薄 CLI**：只做 argparse、循环、进度打印。新增 `--timeout` / `--resume`、`_prediction_model_name()`、`_completed_instance_ids()`；`solve_instance()` 返回 `(patch, timed_out)` 用 `asyncio.wait_for` 兜底 |
| `scripts/export_swe_bench_lite.py` | 新增 | Hugging Face `princeton-nlp/SWE-bench_Lite` → 只保留 `instance_id / repo / base_commit / problem_statement` 四字段的 JSONL。`datasets` 延迟导入，不导出就不需要装 |
| `.github/workflows/swebench-lite.yml` | 修改 | 内联 `python -c` 导出步骤替换为调用 `scripts/export_swe_bench_lite.py`，与本地共用同一份代码 |
| `tests/evals/test_eval_harness.py` | 修改 | 新增 `test_extract_repo_patch_includes_new_files_and_ignores_artifacts`：真实 `git init` 一个仓 → 改文件 + 新建文件 + 生成被 `.gitignore` 忽略的产物 → 断言 patch 含新文件、不含产物 |
| `docs/swebench-lite-runbook.md` | 新增 | WSL2/Docker 打分 runbook：前置条件、4 步命令、结果字段、成本与耗时估算、6 条常见坑 |
| `README.md` | 修改 | SWE-bench 章节顶部加 runbook 指引；目录结构补两个脚本与 runbook |
| `.gitignore` | 修改 | 补 `.coverage` / `htmlcov/` / `.cache/` / `swe_bench_lite.jsonl` / `swebench_predictions.jsonl`（打分产物不该进版本库） |

---

## 3. 核心概念与框架 API 解析

### 3.1 为什么 `git diff` 会漏掉 agent 的新文件

Git 的三种「差异」语义：

- `git diff`：工作区 vs **index（暂存区）** —— 只涉及已跟踪文件，untracked 文件根本不在 index 里，所以不出现。
- `git add --intent-to-add`（`-N`）：在 index 里为 untracked 文件登记一个**空 blob 占位**，
  让 `git diff` 能把它渲染成 `new file mode ...` 的新增 diff，但**不真正把内容加进暂存区**。
  好处是 `.gitignore` 依然生效——构建产物不会被误塞进预测 patch。
- `git diff HEAD`：工作区 vs `HEAD`，把 index 里已 `-N` 登记的文件一起纳入，等价于「agent 对仓库做的全部改动」。

```python
_run_git(repo_dir, "add", "--all", "--intent-to-add")
return _run_git(repo_dir, "diff", "HEAD")
```

### 3.2 为什么重置顺序必须是 `reset --hard` 在 `clean -fdx` 之前

`git clean -fdx` 只删 **untracked** 文件；`-N` 登记过的文件**已经在 index 里**，
`clean` 认为它是被跟踪的、直接跳过。于是上一题的 `tests_new.py` 会活着进入下一题，
`prepare_repo_checkout` 的重置必须先用 `git reset --hard <commit>` 把 index 抹回 `base_commit`
（同时清掉 `-N` 占位），再 `git clean -fdx` 清掉真正未跟踪的残留。

### 3.3 `asyncio.wait_for` 做单题预算

`agent.run_stream_events()` 是一个异步上下文管理器，包在 `asyncio.wait_for(coro, timeout)` 里即可
获得墙钟级上限。超时抛 `TimeoutError`（Python 3.11+ 里 `asyncio.TimeoutError` 就是内建 `TimeoutError`），
捕获后**照常执行 patch 提取**——agent 已经写好的改动仍有得分机会，而不是整题作废。

```python
timed_out = False
try:
    await asyncio.wait_for(ask_stream(prompt, model=model, deps=deps), timeout=timeout_seconds)
except TimeoutError:
    timed_out = True
return extract_repo_patch(repo_dir), timed_out
```

### 3.4 官方 harness 的报告命名

`swebench.harness.run_evaluation` 的输出报告形如 `<run_id>.<model_name_or_path>.json`。
`model_name_or_path` 里的 `/` 或 `:` 会被当成路径分隔符写入磁盘，所以预测里的模型名
必须是文件系统安全字符串——这是本日第 5 个修复的由来。

---

## 4. 本地测试与真实模型验证结果

### 4.1 离线质量门禁（本机真实执行）

```text
ruff check .          -> All checks passed!
pytest tests/evals -q -> 4 passed in 4.43s
pytest -q             -> 83 passed in 20.96s
```

> 环境备注：`uv run ...` 本次因 `.venv/Scripts/mini-pup.exe` 被其他进程占用而无法重新同步环境
> （`os error 32`），故直接使用已同步好的 `ruff` / `pytest` 可执行文件；两者等价。

### 4.2 新增单测覆盖的关键行为

`test_extract_repo_patch_includes_new_files_and_ignores_artifacts` 断言：

1. 已跟踪文件的修改进入 patch（`return a + b` 出现在 diff 里）；
2. `write_file` 新建的文件进入 patch（`tests_new.py` 出现 `new file mode`）——**即本次修复的 1 号缺陷**；
3. 被 `.gitignore` 忽略的产物（`build/junk.txt`）**不**进入 patch。

### 4.3 官方 SWE-bench Lite 分数：仍待在有 Docker 的环境执行

本机（Windows，无 Docker/WSL2）**依然无法**运行官方 harness，因此不编造分数。
本次交付的是「让分数可被跑出来且可信」的全部前置修复 + `docs/swebench-lite-runbook.md`。
拿到报告后用 `resolved_instances / total_instances` 回填 `docs/evals/` 与本表：

| 指标 | 状态 | 备注 |
| :--- | :--- | :--- |
| Resolved Rate (Pass@1 %) | ⏳ 待本地 WSL2/Docker 执行 | runbook §3–§5 |
| 实例级明细（resolved_ids） | ⏳ 待执行 | harness 报告 JSON |
| 平均延迟 / token / 成本 | ⏳ 待执行 | 生成阶段约 25k tokens/题 |
| 自建 10 题 Eval | ✅ 10/10 (100%) | 见 `docs/evals/v1.0.0-eval-report.json` |

---

## 5. 下一步

1. 在有 Docker 的 WSL2 环境按 `docs/swebench-lite-runbook.md` 执行 Step 1–4（先用 `--limit 3` 试水）。
2. 把 harness 报告 JSON 放进 `docs/evals/`，回填本节 4.3 表格（历史 `day-01` ~ `day-21` 文档保持原样，不改写）。
3. 若空 patch 比例偏高，下一轮迭代方向为：给 SWE-bench 任务加"先复现再改"的两阶段提示词、
   限制单题工具调用次数（`UsageLimits`）。
