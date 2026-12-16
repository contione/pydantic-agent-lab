# SWE-bench Lite 本地打分 Runbook（Docker / WSL2）

> 目标：在**你自己的机器**上跑出官方 [SWE-bench Lite](https://www.swebench.com/lite.html) 的
> **Resolved Rate (Pass@1 %)**，并把结果回填到 `docs/evals/`。
>
> 官方打分（`swebench.harness.run_evaluation`）依赖 Docker + Linux，**Windows 原生不支持**，
> 因此全部步骤在 **WSL2 Ubuntu** 里执行。

---

## 0. 前置条件

| 需求 | 检查命令 | 说明 |
| :--- | :--- | :--- |
| Docker Desktop + WSL2 后端 | `docker ps` | Settings → Resources → WSL Integration 里要打开你的发行版 |
| WSL2 Ubuntu | `wsl -l -v` | 版本必须是 2 |
| `uv` | `uv --version` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| DeepSeek Key | `echo $DEEPSEEK_API_KEY` | 生成 patch 阶段要用 |
| 磁盘 | `df -h ~` | 300 题全跑建议预留 **150 GB+**（镜像 + repo 克隆 + 日志） |

**重要：仓库必须放在 WSL 自己的文件系统里**（例如 `~/work/pydantic-agent-lab`），
放在 `/mnt/c/...` 上 Docker 挂载会慢到不可用，甚至出现权限错误。

```bash
# WSL2 终端内
mkdir -p ~/work && cd ~/work
git clone https://github.com/contione/pydantic-agent-lab.git
cd pydantic-agent-lab
export DEEPSEEK_API_KEY="sk-..."
```

---

## 1. 安装依赖

```bash
uv sync --extra dev --python 3.12
uv pip install datasets swebench          # 数据集导出 + 官方 harness
docker ps                                  # 确认 Docker 可用
```

> `swebench` harness 官方支持 Python 3.9–3.12，**别用 3.13**。

---

## 2. 导出 SWE-bench Lite 数据集（300 实例）

```bash
uv run python scripts/export_swe_bench_lite.py --out swe_bench_lite.jsonl
wc -l swe_bench_lite.jsonl                 # 应为 300
```

只保留 `instance_id / repo / base_commit / problem_statement` 四个字段，正是
`agent_lab.evals.load_swebench_instances` 消费的 schema。

---

## 3. 生成 predictions.jsonl（mini-pup 跑题）

**先小样本试水（强烈建议）**：

```bash
uv run python scripts/run_swebench_lite.py \
  --dataset swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --out docs/evals/swebench_predictions.jsonl \
  --limit 3 \
  --timeout 900
```

看输出里每题的 `-> ok (N chars of diff)`：**空 patch 说明这题没救，重复率太高就说明提示词/工具要调**。

**确认无误后跑全量（可中断续跑）**：

```bash
uv run python scripts/run_swebench_lite.py \
  --dataset swe_bench_lite.jsonl \
  --repos-dir .cache/swebench-repos \
  --model deepseek:deepseek-v4-flash \
  --out docs/evals/swebench_predictions.jsonl \
  --timeout 900 \
  --resume
```

要点：

- `--resume` 会跳过 `--out` 里已存在的 `instance_id`，**每写完一题就 flush**，Ctrl-C 不丢进度。
- `--timeout` 是单题墙钟预算；超时不会丢弃已写的改动，仍会导出部分 patch。
- 该阶段只需要网络 + DeepSeek Key，**不需要 Docker**。
- 预算参考：单题约 25k tokens / 30–60 秒，300 题 ≈ 7.5M tokens、约 1–2 小时、
  成本量级 `<$1`（用 `mini-pup eval` 里同样的 `genai-prices` 计价）。

---

## 4. 官方 Docker Harness 打分

```bash
uv run python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Lite \
  --predictions_path docs/evals/swebench_predictions.jsonl \
  --max_workers 8 \
  --run_id mini-pup-v1.0.0
```

- 首次运行会逐个拉取 `swebench/sweb.eval.x86_64.*` 镜像（**每个 repo/实例约 1–2 GB**），
  300 题的构建+测试时间在 8 核机器上是 **数小时量级**，中途可续跑（相同 `--run_id`）。
- 想先要一个"小样本 Pass@1"，就先把第 3 步的 `--limit` 调小（例如 20），
  打分时 predictions 里有几题就评几题，`total_instances` 会随之变化。

---

## 5. 读结果

harness 结束时会在当前目录写出报告，文件名形如：

```text
mini-pup-v1.0.0.mini-pup-deepseek-deepseek-v4-flash.json
```

> `model_name_or_path` 被刻意写成 `mini-pup-deepseek-deepseek-v4-flash`（无 `/` 和 `:`），
> 因为 harness 用这个名字拼报告文件名，带斜杠会写坏路径。

关键字段：

| 字段 | 含义 |
| :--- | :--- |
| `resolved_instances` | 通过官方 FAIL_TO_PASS / PASS_TO_PASS 判定的题数 |
| `unresolved_instances` | 未通过题数（含空 patch） |
| `total_instances` | 实际评测题数 |
| `resolved_ids` | 通过的 instance id 列表 |

`Resolved Rate (Pass@1 %) = resolved_instances / total_instances × 100`。

也可以用 `swebench.harness.reporting.make_run_report` 生成带明细的 JSON；把它放进
`docs/evals/`，我再帮你换算成 `docs/days/day-21.md` 里的验收表格
（Resolved Rate / instance breakdown / 平均延迟 / token 与成本汇总）。

---

## 6. 常见坑

| 现象 | 原因 | 处理 |
| :--- | :--- | :--- |
| `docker: command not found` in WSL | WSL integration 未开启 | Docker Desktop → Settings → Resources → WSL Integration |
| harness 卡在 pull image | 网络/镜像大小 | 提前 `docker pull`，或先小 `--limit` |
| 大量 `empty patch` | 模型没找到 bug / 工具调用失败 | 用 `--limit 3` 单题排查；看 `docs/evals/swebench_predictions.jsonl` 里的 `model_patch` |
| `predictions_path` 找不到 | 相对路径基准不同 | 用绝对路径 `$PWD/docs/evals/swebench_predictions.jsonl` |
| harness 报 dataset 下载失败 | HF 网络 | 配 `HF_ENDPOINT=https://hf-mirror.com` |
| 打分越跑越慢/磁盘满 | 镜像 + 日志 | 定期 `docker system prune`；`df -h` 监控 |

---

## 7. 为什么不用 Actions 而用本地（当前选择）

`.github/workflows/swebench-lite.yml` 也内置了完全相同的流水线（`workflow_dispatch` 一键跑），
适合"没有本地 Docker"的场景；本地 WSL2 跑的优势是**可中断续跑、可只跑 `--limit 20`、
不消耗 Actions 分钟数**。两条路线共用同一套 `scripts/` 与 `agent_lab.evals` 代码。
