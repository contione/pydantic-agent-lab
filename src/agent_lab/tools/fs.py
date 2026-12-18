"""Day 6: Safe read-only workspace tools (`list_dir`, `read_file`, `grep_search`)."""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterator
from pathlib import Path

from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from agent_lab.deps import WorkspaceDeps

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "node_modules",
        ".tox",
        "dist",
        "build",
    }
)

MAX_READ_LINES = 300
MAX_READ_CHARS = 24_000
MAX_LIST_ENTRIES = 200
MAX_GREP_MATCHES = 50
MAX_SEARCH_FILE_BYTES = 1_000_000


def resolve_workspace_path(workspace_root: Path, raw_path: str = ".") -> Path:
    """Resolve `raw_path` inside `workspace_root` and block path traversal escapes."""
    root = workspace_root.expanduser().resolve()
    candidate = Path(raw_path)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(
            f"Access denied: path '{raw_path}' resolves outside workspace root '{root}'."
        )
    return resolved


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f}KB"
    return f"{num_bytes / (1024 * 1024):.1f}MB"


readonly_fs_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="readonly-fs",
    instructions=(
        "Use `list_dir`, `read_file`, and `grep_search` to inspect files in the workspace "
        "before answering questions about the codebase. Never guess file contents."
    ),
)


@readonly_fs_toolset.tool
def list_dir(
    ctx: RunContext[WorkspaceDeps],
    path: str = ".",
    max_depth: int = 2,
    max_entries: int = MAX_LIST_ENTRIES,
) -> str:
    """List files and subdirectories inside the workspace (ignoring `.git`, `.venv`, caches).

    Args:
        path: Directory path relative to workspace root (default: ".").
        max_depth: Maximum recursion depth (1 to 6, default: 2).
        max_entries: Maximum number of entries to return before truncating (default: 200).
    """
    try:
        target = resolve_workspace_path(ctx.deps.workspace_root, path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not target.exists():
        return f"Error: path '{path}' does not exist."
    if not target.is_dir():
        return f"Error: path '{path}' is not a directory."

    clamped_depth = max(1, min(max_depth, 6))
    clamped_limit = max(1, min(max_entries, 500))
    root = ctx.deps.workspace_root.resolve()
    rel_target = target.relative_to(root).as_posix() or "."

    lines: list[str] = [f"Directory: {rel_target} (max_depth={clamped_depth})"]
    emitted = 0
    truncated = 0
    visited_dirs: set[Path] = {target.resolve()}

    def _walk(current: Path, depth: int) -> None:
        nonlocal emitted, truncated
        try:
            entries = sorted(
                current.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            )
        except OSError:
            return

        for entry in entries:
            try:
                resolved_entry = entry.resolve()
            except OSError:
                continue
            if not resolved_entry.is_relative_to(root):
                continue
            is_dir = resolved_entry.is_dir()
            if is_dir and entry.name in DEFAULT_IGNORED_DIRS:
                continue
            if emitted >= clamped_limit:
                truncated += 1
                continue

            indent = "  " * (depth - 1)
            if is_dir:
                lines.append(f"{indent}{entry.name}/")
                emitted += 1
                if depth < clamped_depth and resolved_entry not in visited_dirs:
                    visited_dirs.add(resolved_entry)
                    _walk(entry, depth + 1)
            else:
                try:
                    size_str = _format_size(resolved_entry.stat().st_size)
                except OSError:
                    size_str = "?"
                lines.append(f"{indent}{entry.name} ({size_str})")
                emitted += 1

    _walk(target, 1)
    if truncated:
        lines.append(f"... (truncated, {truncated}+ more entries)")
    return "\n".join(lines)


@readonly_fs_toolset.tool
def read_file(
    ctx: RunContext[WorkspaceDeps],
    path: str,
    start_line: int = 1,
    end_line: int | None = None,
    max_lines: int = MAX_READ_LINES,
) -> str:
    """Read a UTF-8 text file from the workspace with 1-based line numbers and truncation.

    Args:
        path: File path relative to workspace root.
        start_line: 1-based starting line number (default: 1).
        end_line: Optional 1-based inclusive ending line number.
        max_lines: Maximum lines to return in one call (default: 200, max: 500).
    """
    try:
        target = resolve_workspace_path(ctx.deps.workspace_root, path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not target.exists():
        return f"Error: file '{path}' does not exist."
    if not target.is_file():
        return f"Error: '{path}' is not a regular file."

    try:
        with target.open("rb") as fh:
            head = fh.read(4096)
        if _is_binary_bytes(head):
            return f"Error: '{path}' appears to be a binary file and cannot be displayed as text."
        raw_text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"Error reading '{path}': {exc}"

    all_lines = raw_text.splitlines()
    total_lines = len(all_lines)
    if total_lines == 0:
        return f"File: {path} (0 lines, empty file)"

    start = max(1, start_line)
    if start > total_lines:
        return f"Error: start_line={start} exceeds total lines ({total_lines}) in '{path}'."

    clamped_max_lines = max(1, min(max_lines, 500))
    requested_end = total_lines if end_line is None else min(total_lines, max(start, end_line))
    effective_end = min(requested_end, start + clamped_max_lines - 1)

    selected = all_lines[start - 1 : effective_end]
    formatted: list[str] = []
    char_count = 0
    char_truncated = False
    last_included_line = start - 1

    for offset, line in enumerate(selected):
        line_no = start + offset
        rendered = f"{line_no:>4} | {line}"
        if char_count + len(rendered) + 1 > MAX_READ_CHARS:
            if not formatted:
                formatted.append(f"{rendered[:MAX_READ_CHARS]}... [line truncated]")
                last_included_line = line_no
            char_truncated = True
            break
        formatted.append(rendered)
        char_count += len(rendered) + 1
        last_included_line = line_no

    header = f"File: {path} (lines {start}-{last_included_line} of {total_lines})"
    body = "\n".join(formatted)
    footer_notes: list[str] = []
    if char_truncated:
        footer_notes.append(
            f"... (truncated at {MAX_READ_CHARS} chars; pass start_line={last_included_line + 1} to continue)"
        )
    elif last_included_line < total_lines:
        footer_notes.append(
            f"... ({total_lines - last_included_line} more lines; pass start_line={last_included_line + 1} to continue)"
        )

    if footer_notes:
        return f"{header}\n{body}\n" + "\n".join(footer_notes)
    return f"{header}\n{body}"


@readonly_fs_toolset.tool
def grep_search(
    ctx: RunContext[WorkspaceDeps],
    pattern: str,
    path: str = ".",
    file_glob: str | None = None,
    case_sensitive: bool = True,
    max_matches: int = MAX_GREP_MATCHES,
) -> str:
    """Search text files in the workspace using a regular expression.

    Args:
        pattern: Regular expression pattern to search for.
        path: File or directory path relative to workspace root (default: ".").
        file_glob: Optional filename glob filter, e.g. "*.py" or "*.md".
        case_sensitive: Whether regex matching is case-sensitive (default: True).
        max_matches: Maximum matching lines to return (default: 50, max: 200).
    """
    try:
        target = resolve_workspace_path(ctx.deps.workspace_root, path)
    except ValueError as exc:
        return f"Error: {exc}"

    if not target.exists():
        return f"Error: path '{path}' does not exist."

    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        regex = re.compile(pattern, flags)
    except re.error as exc:
        return f"Error: invalid regex pattern '{pattern}': {exc}"

    root = ctx.deps.workspace_root.resolve()
    clamped_limit = max(1, min(max_matches, 200))
    matches: list[str] = []
    truncated = False

    def _iter_files(base: Path) -> Iterator[Path]:
        if base.is_file():
            yield base
            return
        visited_dirs: set[Path] = {base.resolve()}
        stack = [base]
        while stack:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            dirs: list[Path] = []
            for entry in entries:
                try:
                    resolved_entry = entry.resolve()
                except OSError:
                    continue
                if not resolved_entry.is_relative_to(root):
                    continue
                if resolved_entry.is_dir():
                    if entry.name not in DEFAULT_IGNORED_DIRS and resolved_entry not in visited_dirs:
                        visited_dirs.add(resolved_entry)
                        dirs.append(entry)
                elif resolved_entry.is_file() and (
                    file_glob is None or fnmatch.fnmatch(entry.name, file_glob)
                ):
                    yield entry
            stack.extend(reversed(dirs))

    for file_path in _iter_files(target):
        try:
            if file_path.stat().st_size > MAX_SEARCH_FILE_BYTES:
                continue
            with file_path.open("rb") as fh:
                if _is_binary_bytes(fh.read(2048)):
                    continue
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        rel = file_path.relative_to(root).as_posix()
        for line_no, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                snippet = line.strip()
                if len(snippet) > 200:
                    snippet = snippet[:200] + "..."
                matches.append(f"{rel}:{line_no}: {snippet}")
                if len(matches) >= clamped_limit:
                    truncated = True
                    break
        if truncated:
            break

    if not matches:
        return f"No matches found for pattern '{pattern}' in '{path}'."

    header = f"Matches for /{pattern}/ in {path} ({len(matches)} shown):"
    if truncated:
        matches.append(f"... (truncated at {clamped_limit} matches; narrow `path` or `file_glob`)")
    return f"{header}\n" + "\n".join(matches)
