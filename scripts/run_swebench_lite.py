"""Automated SWE-bench Lite patch generator for contione.

Usage:
    uv run python scripts/export_swe_bench_lite.py --out swe_bench_lite.jsonl
    uv run python scripts/run_swebench_lite.py \
        --dataset swe_bench_lite.jsonl \
        --repos-dir .cache/swebench-repos \
        --model deepseek:deepseek-v4-flash \
        --out docs/evals/swebench_predictions.jsonl \
        --limit 10

Then score `predictions.jsonl` with the official SWE-bench Docker harness:
    python -m swebench.harness.run_evaluation \
        --dataset_name princeton-nlp/SWE-bench_Lite \
        --predictions_path docs/evals/swebench_predictions.jsonl \
        --max_workers 4 \
        --run_id contione-v1.0.1
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.models import Model

from agent_lab.agent import ask_stream
from agent_lab.config import load_config
from agent_lab.deps import WorkspaceDeps
from agent_lab.evals import (
    SWEBenchInstance,
    extract_repo_patch,
    format_swebench_prediction,
    load_swebench_instances,
    prepare_repo_checkout,
)
from agent_lab.model_factory import ModelFactory

TASK_PROMPT = (
    "You are solving SWE-bench instance `{instance_id}` in repository `{repo}` "
    "(base commit `{base_commit}`).\n"
    "Locate the root cause from the problem statement, then apply the smallest correct fix "
    "with `edit_file`. Prefer editing existing files over creating new ones.\n"
    "Dependencies and test runners are usually NOT installed in this checkout, so do not "
    "burn turns installing them; only call `run_shell` when a command is cheap and certainly "
    "available.\n\n"
    "Problem statement:\n{problem_statement}"
)


def _prediction_model_name(model_spec: str) -> str:
    """Build a filesystem-safe `model_name_or_path` for the official harness report."""
    safe = re.sub(r"[:/\\]+", "-", model_spec.strip())
    return f"contione-{safe}"


def _completed_instance_ids(out_path: Path) -> set[str]:
    """Return instance ids already written to `out_path` (for `--resume`)."""
    if not out_path.exists():
        return set()
    ids: set[str] = set()
    for line in out_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        ids.add(str(json.loads(stripped)["instance_id"]))
    return ids


async def solve_instance(
    instance: SWEBenchInstance,
    *,
    repos_dir: Path,
    model: Model,
    timeout_seconds: float,
) -> tuple[str, bool]:
    """Solve one instance and return `(patch, timed_out)`.

    A timed-out turn still yields whatever patch the agent had already written,
    so partial work can score instead of being thrown away.
    """
    repo_dir = prepare_repo_checkout(instance.repo, instance.base_commit, repos_dir)
    deps = WorkspaceDeps(workspace_root=repo_dir, permission_mode="full")
    prompt = TASK_PROMPT.format(
        instance_id=instance.instance_id,
        repo=instance.repo,
        base_commit=instance.base_commit,
        problem_statement=instance.problem_statement,
    )
    timed_out = False
    try:
        await asyncio.wait_for(
            ask_stream(prompt, model=model, deps=deps),
            timeout=timeout_seconds,
        )
    except (TimeoutError, UsageLimitExceeded):
        timed_out = True
    return extract_repo_patch(repo_dir), timed_out


async def _main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Generate SWE-bench Lite predictions with contione.")
    parser.add_argument("--dataset", type=Path, required=True, help="Path to SWE-bench Lite JSONL.")
    parser.add_argument("--repos-dir", type=Path, required=True, help="Cache dir for cloned repos.")
    parser.add_argument("--model", default="deepseek:deepseek-v4-flash", help="Model spec.")
    parser.add_argument("--out", type=Path, default=Path("predictions.jsonl"), help="Output JSONL.")
    parser.add_argument("--limit", type=int, default=None, help="Optional max instances to run.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        help="Per-instance wall-clock budget in seconds (default: 900).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Keep existing predictions in --out and skip instances already solved.",
    )
    args = parser.parse_args()

    args.repos_dir.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    instances = load_swebench_instances(args.dataset, limit=args.limit)
    # One model instance for the whole run; `ModelFactory` honours `mini-pup.toml`.
    model = ModelFactory(load_config()).create(args.model).model

    done = _completed_instance_ids(args.out) if args.resume else set()
    if not args.resume:
        args.out.write_text("", encoding="utf-8")
    print(f"{len(instances)} instances loaded, {len(done)} already solved.")

    solved = 0
    timed_out_count = 0
    with args.out.open("a", encoding="utf-8") as sink:
        for idx, inst in enumerate(instances, start=1):
            if inst.instance_id in done:
                print(f"[{idx}/{len(instances)}] skip {inst.instance_id} (already solved)")
                continue
            print(f"[{idx}/{len(instances)}] solving {inst.instance_id} ...", flush=True)
            patch, timed_out = await solve_instance(
                inst,
                repos_dir=args.repos_dir,
                model=model,
                timeout_seconds=args.timeout,
            )
            sink.write(
                format_swebench_prediction(
                    instance_id=inst.instance_id,
                    model_name=_prediction_model_name(args.model),
                    patch=patch,
                )
                + "\n"
            )
            sink.flush()
            solved += 1
            state = "timeout, partial patch" if timed_out else ("empty patch" if not patch else "ok")
            timed_out_count += int(timed_out)
            print(f"    -> {state} ({len(patch)} chars of diff)", flush=True)

    total = len(done) + solved
    print(f"Wrote {total} predictions to {args.out} ({timed_out_count} timed out).")


if __name__ == "__main__":
    asyncio.run(_main())
