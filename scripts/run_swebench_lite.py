"""Automated SWE-bench Lite patch generator for mini-pup.

Usage:
    uv run python scripts/run_swebench_lite.py \
        --dataset path/to/swe_bench_lite.jsonl \
        --repos-dir /tmp/swe_repos \
        --model deepseek:deepseek-v4-flash \
        --out predictions.jsonl \
        --limit 10

Then evaluate `predictions.jsonl` with the official SWE-bench Docker harness:
    python -m swebench.harness.run_evaluation \
        --dataset_name princeton-nlp/SWE-bench_Lite \
        --predictions_path predictions.jsonl \
        --max_workers 4 \
        --run_id mini-pup-v1.0.0
"""

from __future__ import annotations

import argparse
import asyncio
import subprocess
from pathlib import Path

from dotenv import load_dotenv

from agent_lab.agent import ask_stream
from agent_lab.deps import WorkspaceDeps
from agent_lab.evals import (
    SWEBenchInstance,
    format_swebench_prediction,
    load_swebench_instances,
)
from agent_lab.model_factory import ModelFactory


def _prepare_repo(repo_slug: str, base_commit: str, repos_dir: Path) -> Path:
    repo_dir = repos_dir / repo_slug.replace("/", "__")
    if not repo_dir.exists():
        subprocess.run(
            ["git", "clone", f"https://github.com/{repo_slug}.git", str(repo_dir)],
            check=True,
        )
    subprocess.run(["git", "checkout", "--force", base_commit], cwd=repo_dir, check=True)
    subprocess.run(["git", "clean", "-fdx"], cwd=repo_dir, check=True)
    return repo_dir


def _extract_patch(repo_dir: Path) -> str:
    proc = subprocess.run(
        ["git", "diff"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


async def solve_instance(
    instance: SWEBenchInstance,
    *,
    repos_dir: Path,
    model_spec: str,
) -> str:
    """Solve one SWE-bench Lite instance with mini-pup and return its `git diff` patch."""
    repo_dir = _prepare_repo(instance.repo, instance.base_commit, repos_dir)
    resolved = ModelFactory().create(model_spec)
    deps = WorkspaceDeps(workspace_root=repo_dir, permission_mode="full")
    prompt = (
        f"You are solving SWE-bench instance `{instance.instance_id}` in repository `{instance.repo}`.\n"
        "Inspect the codebase, reproduce or locate the bug, apply a minimal clean fix with `edit_file`, "
        "and run relevant tests via `run_shell`.\n\n"
        f"Problem statement:\n{instance.problem_statement}"
    )
    await ask_stream(prompt, model=resolved.model, deps=deps)
    return _extract_patch(repo_dir)


async def _main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Generate SWE-bench Lite predictions with mini-pup.")
    parser.add_argument("--dataset", type=Path, required=True, help="Path to SWE-bench Lite JSONL.")
    parser.add_argument("--repos-dir", type=Path, required=True, help="Cache dir for cloned repos.")
    parser.add_argument("--model", default="deepseek:deepseek-v4-flash", help="Model spec.")
    parser.add_argument("--out", type=Path, default=Path("predictions.jsonl"), help="Output JSONL.")
    parser.add_argument("--limit", type=int, default=None, help="Optional max instances to run.")
    args = parser.parse_args()

    args.repos_dir.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    instances = load_swebench_instances(args.dataset, limit=args.limit)

    lines: list[str] = []
    for idx, inst in enumerate(instances, start=1):
        print(f"[{idx}/{len(instances)}] Solving {inst.instance_id}...")
        patch = await solve_instance(inst, repos_dir=args.repos_dir, model_spec=args.model)
        lines.append(
            format_swebench_prediction(
                instance_id=inst.instance_id,
                model_name=f"mini-pup/{args.model}",
                patch=patch,
            )
        )

    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} SWE-bench predictions to {args.out}")


if __name__ == "__main__":
    asyncio.run(_main())
