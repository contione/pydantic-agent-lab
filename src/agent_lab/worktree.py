"""Day 18: Isolated Git worktree sandbox for safe agent code edits and tests."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_VALID_WORKTREE_SUFFIX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _handle_remove_readonly(
    func: Callable[[str], object],
    path: str,
    _exc: object,
) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


@dataclass(frozen=True, slots=True)
class WorktreeSession:
    """Metadata for an active isolated Git worktree sandbox."""

    repo_root: Path
    worktree_path: Path
    branch_name: str


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )


def find_repo_root(start: Path) -> Path:
    """Resolve the top-level Git repository root containing `start`."""
    resolved = start.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"'{start}' does not exist or is not a directory.")
    proc = _git(resolved, "rev-parse", "--show-toplevel")
    if proc.returncode != 0 or not proc.stdout.strip():
        raise ValueError(f"'{start}' is not inside a Git repository; cannot create worktree.")
    return Path(proc.stdout.strip()).resolve()


def create_worktree(
    repo_or_dir: Path,
    *,
    name: str | None = None,
    base_dir: Path | None = None,
) -> WorktreeSession:
    """Create a detached-safe Git worktree on a new branch `mini-pup/<id>` from HEAD."""
    repo_root = find_repo_root(repo_or_dir)
    suffix = name.strip() if name and name.strip() else uuid.uuid4().hex[:8]
    if ".." in suffix or not _VALID_WORKTREE_SUFFIX.fullmatch(suffix):
        raise ValueError(
            f"Invalid worktree name '{suffix}': use only letters, digits, '.', '_', or '-'."
        )
    branch_name = f"mini-pup/{suffix}"

    parent = (
        base_dir.expanduser().resolve()
        if base_dir is not None
        else Path(tempfile.gettempdir()) / "mini-pup-worktrees"
    )
    parent.mkdir(parents=True, exist_ok=True)
    worktree_path = (parent / f"{repo_root.name}-{suffix}").resolve()

    proc = _git(repo_root, "worktree", "add", "-b", branch_name, str(worktree_path), "HEAD")
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to create Git worktree: {proc.stderr.strip()}")

    return WorktreeSession(
        repo_root=repo_root,
        worktree_path=worktree_path,
        branch_name=branch_name,
    )


def worktree_status_summary(session: WorktreeSession) -> str:
    """Return short status and diff stat inside an isolated worktree."""
    status = _git(session.worktree_path, "status", "--short").stdout.strip()
    diff_stat = _git(session.worktree_path, "diff", "--stat").stdout.strip()
    if not status and not diff_stat:
        return "(no changes in worktree)"
    parts = [p for p in (status, diff_stat) if p]
    return "\n".join(parts)


def remove_worktree(session: WorktreeSession, *, delete_branch: bool = True) -> None:
    """Remove the isolated Git worktree and optionally delete its temporary branch."""
    _git(session.repo_root, "worktree", "remove", "--force", str(session.worktree_path))
    if session.worktree_path.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(session.worktree_path, onexc=_handle_remove_readonly)
        else:
            shutil.rmtree(session.worktree_path, onerror=_handle_remove_readonly)
    _git(session.repo_root, "worktree", "prune")
    if delete_branch:
        _git(session.repo_root, "branch", "-D", session.branch_name)


@contextmanager
def isolated_worktree(
    repo_or_dir: Path,
    *,
    name: str | None = None,
    keep: bool = False,
) -> Iterator[WorktreeSession]:
    """Context manager that provisions an isolated worktree and cleans it up on exit."""
    session = create_worktree(repo_or_dir, name=name)
    try:
        yield session
    finally:
        if not keep:
            remove_worktree(session, delete_branch=True)
