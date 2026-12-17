"""Day 7: File writing and exact search/replace diff editing (`write_file`, `edit_file`)."""

from __future__ import annotations

import difflib
from pathlib import Path

from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from agent_lab.deps import WorkspaceDeps
from agent_lab.tools.fs import resolve_workspace_path

MAX_DIFF_LINES = 160


def make_unified_diff(
    rel_path: str,
    old_text: str,
    new_text: str,
    *,
    context_lines: int = 3,
) -> str:
    """Build a standard unified diff string between `old_text` and `new_text`."""
    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=context_lines,
        )
    )
    if not diff_lines:
        return ""
    if len(diff_lines) > MAX_DIFF_LINES:
        omitted = len(diff_lines) - MAX_DIFF_LINES
        diff_lines = [
            *diff_lines[:MAX_DIFF_LINES],
            f"\n... ({omitted} diff lines truncated)\n",
        ]
    return "".join(diff_lines).rstrip("\n")


def _count_diff_changes(diff_text: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def _authorize_write(ctx: RunContext[WorkspaceDeps], action: str, detail: str) -> str | None:
    mode = ctx.deps.effective_permission_mode
    if mode == "read-only":
        return (
            "Error: write operation denied because permission_mode is 'read-only'. "
            "Restart with `--permission ask` or `--permission full` to allow edits."
        )
    if (
        mode == "ask"
        and not getattr(ctx, "tool_call_approved", False)
        and not ctx.deps.request_approval(action, detail)
    ):
        return f"Write operation denied by user ({action}): {detail}"
    return None


def _read_text_with_style(target: Path) -> tuple[str, str, bool]:
    """Read text normalized to LF while recording original newline style (`\\r\\n` vs `\\n`) and UTF-8 BOM."""
    raw = target.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    if has_bom:
        raw = raw[3:]
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    return text, newline, has_bom


def _write_text_with_style(target: Path, text: str, *, newline: str = "\n", has_bom: bool = False) -> None:
    """Write UTF-8 text preserving requested newline style and optional BOM."""
    normalized = text.replace("\r\n", "\n")
    if newline == "\r\n":
        normalized = normalized.replace("\n", "\r\n")
    payload = (b"\xef\xbb\xbf" if has_bom else b"") + normalized.encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)


write_fs_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="write-fs",
    max_retries=5,
    instructions=(
        "Prefer `edit_file` (exact search/replace) over `write_file` when modifying existing files. "
        "Always read the target file with `read_file` first so `old_text` matches verbatim. "
        "Avoid writing huge files in a single `write_file` call if incremental `edit_file` updates work."
    ),
)


@write_fs_toolset.tool
def write_file(
    ctx: RunContext[WorkspaceDeps],
    path: str,
    content: str,
    overwrite: bool = False,
) -> str:
    """Create a new file (or overwrite an existing file when `overwrite=True`) inside the workspace.

    Args:
        path: File path relative to workspace root.
        content: Full UTF-8 text content to write.
        overwrite: Set True to replace an existing file (default: False; prefer `edit_file`).
    """
    try:
        target = resolve_workspace_path(ctx.deps.workspace_root, path)
    except ValueError as exc:
        return f"Error: {exc}"

    existed = target.exists()
    newline = "\n"
    has_bom = False
    if existed:
        if target.is_dir():
            return f"Error: '{path}' is a directory."
        if not overwrite:
            return (
                f"Error: file '{path}' already exists. "
                "Prefer `edit_file` for targeted changes, or pass overwrite=True."
            )
        if err := _authorize_write(ctx, "write_file", f"path={path} (overwrite={overwrite})"):
            return err
        try:
            old_text, newline, has_bom = _read_text_with_style(target)
        except OSError as exc:
            return f"Error: cannot read '{path}': {exc}"
    else:
        if err := _authorize_write(ctx, "write_file", f"path={path} (overwrite={overwrite})"):
            return err
        old_text = ""

    normalized_content = content.replace("\r\n", "\n")
    try:
        _write_text_with_style(target, normalized_content, newline=newline, has_bom=has_bom)
    except OSError as exc:
        return f"Error: failed to write '{path}': {exc}"

    rel = target.relative_to(ctx.deps.workspace_root.resolve()).as_posix()
    diff_text = make_unified_diff(rel, old_text, normalized_content)
    added, removed = _count_diff_changes(diff_text)
    action = "Overwrote" if existed else "Created"
    summary = f"{action} {rel} (+{added}/-{removed} lines)"
    return f"{summary}\n{diff_text}" if diff_text else summary


@write_fs_toolset.tool
def edit_file(
    ctx: RunContext[WorkspaceDeps],
    path: str,
    old_text: str,
    new_text: str,
    replace_all: bool = False,
) -> str:
    """Apply an exact search-and-replace edit to an existing workspace file and return a unified diff.

    Args:
        path: File path relative to workspace root.
        old_text: Exact text snippet to find (must match uniquely unless `replace_all=True`).
        new_text: Replacement text.
        replace_all: Replace every occurrence instead of requiring a unique match (default: False).
    """
    if not old_text:
        return "Error: `old_text` must be non-empty."
    if old_text == new_text:
        return "Error: `old_text` and `new_text` are identical; no changes made."

    try:
        target = resolve_workspace_path(ctx.deps.workspace_root, path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not target.exists():
        return f"Error: file '{path}' does not exist."
    if not target.is_file():
        return f"Error: '{path}' is not a regular file."

    if err := _authorize_write(ctx, "edit_file", f"path={path} (replace_all={replace_all})"):
        return err

    try:
        with target.open("rb") as fh:
            if b"\x00" in fh.read(4096):
                return f"Error: '{path}' appears to be a binary file and cannot be edited."
        original, newline, has_bom = _read_text_with_style(target)
    except OSError as exc:
        return f"Error: cannot read '{path}': {exc}"

    norm_old = old_text.replace("\r\n", "\n")
    norm_new = new_text.replace("\r\n", "\n")
    occurrences = original.count(norm_old)
    if occurrences == 0:
        return (
            f"Error: `old_text` was not found in '{path}'. "
            "Use `read_file` to inspect exact text and whitespace before retrying."
        )
    if occurrences > 1 and not replace_all:
        return (
            f"Error: `old_text` matched {occurrences} times in '{path}'. "
            "Include more surrounding context lines to make it unique, or pass replace_all=True."
        )

    updated = original.replace(norm_old, norm_new) if replace_all else original.replace(norm_old, norm_new, 1)
    try:
        _write_text_with_style(target, updated, newline=newline, has_bom=has_bom)
    except OSError as exc:
        return f"Error: failed to write '{path}': {exc}"

    rel = target.relative_to(ctx.deps.workspace_root.resolve()).as_posix()
    diff_text = make_unified_diff(rel, original, updated)
    added, removed = _count_diff_changes(diff_text)
    count_note = f"{occurrences} occurrences" if replace_all else "1 occurrence"
    summary = f"Edited {rel} ({count_note}, +{added}/-{removed} lines)"
    return f"{summary}\n{diff_text}" if diff_text else summary
