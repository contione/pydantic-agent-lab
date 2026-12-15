"""Day 18 tests: Git worktree isolation ensures zero main-branch pollution."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_lab.deps import WorkspaceDeps
from agent_lab.tools.edit import edit_file
from agent_lab.worktree import (
    create_worktree,
    isolated_worktree,
    remove_worktree,
    worktree_status_summary,
)


def _init_temp_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)


def test_worktree_isolates_edits_and_cleans_up_cleanly(tmp_path: Path) -> None:
    repo = tmp_path / "demo_repo"
    _init_temp_git_repo(repo)

    wt = create_worktree(repo, name="day18test", base_dir=tmp_path / "wts")
    assert wt.worktree_path.is_dir()
    assert wt.branch_name == "mini-pup/day18test"

    # Edit inside worktree
    ctx = SimpleNamespace(deps=WorkspaceDeps(workspace_root=wt.worktree_path, permission_mode="full"))
    out = edit_file(ctx, "app.py", "VALUE = 1\n", "VALUE = 99\n")  # type: ignore[arg-type]
    assert "Edited app.py" in out
    assert (wt.worktree_path / "app.py").read_text(encoding="utf-8") == "VALUE = 99\n"

    # Main repo remains completely untouched
    assert (repo / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert "app.py" in worktree_status_summary(wt)

    remove_worktree(wt, delete_branch=True)
    assert not wt.worktree_path.exists()
    branches = subprocess.run(
        ["git", "branch"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    assert "mini-pup/day18test" not in branches


def test_isolated_worktree_context_manager_and_non_git_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    non_git = tmp_path / "plain_dir"
    non_git.mkdir()
    with pytest.raises(ValueError, match="not inside a Git repository"):
        create_worktree(non_git)

    repo = tmp_path / "ctx_repo"
    _init_temp_git_repo(repo)
    with isolated_worktree(repo, name="ctxtest") as session:
        wt_path = session.worktree_path
        assert wt_path.is_dir()
    assert not wt_path.exists()
