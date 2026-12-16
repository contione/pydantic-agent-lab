"""Day 19 tests: automated eval harness (5 tasks) and SWE-bench Lite JSONL adapter."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from agent_lab.evals import (
    EvalTask,
    builtin_eval_tasks,
    extract_repo_patch,
    format_swebench_prediction,
    load_swebench_instances,
    run_eval_suite,
)


def test_builtin_eval_suite_has_ten_distinct_coding_tasks() -> None:
    tasks = builtin_eval_tasks()
    assert len(tasks) == 10
    categories = {t.category for t in tasks}
    assert {
        "read_code",
        "fix_bug",
        "write_test",
        "refactor",
        "tool_accuracy",
        "multi_file_fix",
        "multi_file_refactor",
        "algorithm",
        "debug_recovery",
        "security_review",
    } == categories


@pytest.mark.asyncio
async def test_run_eval_suite_computes_pass_rate_and_metrics() -> None:
    tasks = [
        EvalTask(
            id="pass-case",
            category="read_code",
            prompt="Return OK",
            expected_substrings=["EVAL_OK"],
        ),
        EvalTask(
            id="fail-case",
            category="read_code",
            prompt="Return missing token",
            expected_substrings=["NEVER_PRESENT"],
        ),
    ]
    model = TestModel(call_tools=[], custom_output_text="EVAL_OK")
    report = await run_eval_suite(tasks, model_spec="deepseek:deepseek-v4-flash", model=model)

    assert report.total_count == 2
    assert report.passed_count == 1
    assert report.pass_rate == 50.0
    assert report.total_tokens > 0
    assert report.results[0].passed is True
    assert report.results[1].passed is False


def test_swebench_lite_jsonl_loader_and_prediction_formatter(tmp_path: Path) -> None:
    dataset = tmp_path / "swe_lite_sample.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "instance_id": "psf__requests-1963",
                "repo": "psf/requests",
                "base_commit": "110048f9837f8441ea536804115e80b69f400277",
                "problem_statement": "Session.resolve_redirects copies original method.",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    instances = load_swebench_instances(dataset)
    assert len(instances) == 1
    assert instances[0].instance_id == "psf__requests-1963"

    pred_line = format_swebench_prediction(
        instance_id=instances[0].instance_id,
        model_name="mini-pup/deepseek-v4-flash",
        patch="diff --git a/a.py b/a.py\n",
    )
    parsed = json.loads(pred_line)
    assert parsed["instance_id"] == "psf__requests-1963"
    assert parsed["model_name_or_path"] == "mini-pup/deepseek-v4-flash"
    assert parsed["model_patch"].startswith("diff --git")


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_extract_repo_patch_includes_new_files_and_ignores_artifacts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "mini-pup@example.com")
    _git(repo, "config", "user.name", "mini-pup")
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")

    # Simulate an agent turn: edit an existing file, create a new one, drop an artifact.
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    new_test = "from calc import add\n\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    (repo / "tests_new.py").write_text(new_test, encoding="utf-8")
    (repo / "build").mkdir()
    (repo / "build" / "junk.txt").write_text("artifact\n", encoding="utf-8")

    patch = extract_repo_patch(repo)

    assert "return a + b" in patch
    assert "tests_new.py" in patch, "new files created by write_file must be part of the prediction"
    assert "junk.txt" not in patch, "gitignored artifacts must stay out of the prediction"

