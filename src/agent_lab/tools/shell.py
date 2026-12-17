"""Day 8: Async shell execution tool with timeout, output truncation, and approval flow."""

from __future__ import annotations

import asyncio
import contextlib
import locale
import os
import re
import signal
import sys
from typing import Literal

from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from agent_lab.deps import WorkspaceDeps
from agent_lab.tools.fs import resolve_workspace_path

CommandRisk = Literal["safe", "normal", "dangerous"]

DEFAULT_SHELL_TIMEOUT = 30
MAX_SHELL_TIMEOUT = 120
MAX_SHELL_OUTPUT_CHARS = 12_000

_SHELL_META_PATTERN = re.compile(r"([&;|><`\r\n]|\$\()")
_MUTATING_SAFE_ARG_PATTERN = re.compile(
    r"(^|\s)(--fix|--unsafe-fixes|format\b)",
    re.IGNORECASE,
)
_GIT_BRANCH_READONLY_FLAGS: frozenset[str] = frozenset(
    {"-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose", "--list", "--show-current", "--merged", "--no-merged"}
)

_DANGEROUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\b", re.IGNORECASE),
    re.compile(r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*r\b", re.IGNORECASE),
    re.compile(r"\b(del|erase)\s+/[sqf]\b", re.IGNORECASE),
    re.compile(r"\b(rmdir|rd)\s+/s\b", re.IGNORECASE),
    re.compile(r"\bremove-item\b.*-(recurse|force)\b", re.IGNORECASE),
    re.compile(r"\bgit\s+reset\s+--hard\b", re.IGNORECASE),
    re.compile(r"\bgit\s+push\b.*(--force|-f)\b", re.IGNORECASE),
    re.compile(r"\bgit\s+clean\b.*-[a-zA-Z]*f", re.IGNORECASE),
    re.compile(r"\b(shutdown|reboot|mkfs|dd\s+if=)\b|^\s*format\b", re.IGNORECASE),
    re.compile(r"\bchmod\s+-R\s+777\b", re.IGNORECASE),
    re.compile(r"\b(curl|wget|irm)\b.*\|\s*(sh|bash|pwsh|powershell|iex)\b", re.IGNORECASE),
)

_SAFE_PREFIXES: tuple[str, ...] = (
    "pytest",
    "uv run pytest",
    "python -m pytest",
    "ruff",
    "uv run ruff",
    "git status",
    "git diff",
    "git log",
    "git branch",
    "gh status",
    "gh pr list",
    "gh pr view",
    "gh run list",
    "gh run view",
    "gh issue list",
    "gh issue view",
    "python --version",
    "uv --version",
    "ls",
    "dir",
    "pwd",
    "echo ",
)


def classify_command(command: str) -> CommandRisk:
    """Classify a shell command into `safe`, `normal`, or `dangerous`.

    Commands containing shell chaining/redirection operators (`&&`, `;`, `|`, `>`, etc.)
    are never classified as `safe` to prevent chained-command bypasses.
    """
    stripped = command.strip()
    if not stripped:
        return "normal"

    for pattern in _DANGEROUS_PATTERNS:
        if pattern.search(stripped):
            return "dangerous"

    if _SHELL_META_PATTERN.search(stripped):
        return "normal"

    lowered = stripped.lower()
    for prefix in _SAFE_PREFIXES:
        if lowered == prefix.strip() or lowered.startswith(f"{prefix.strip()} "):
            if lowered == "git branch" or lowered.startswith("git branch "):
                args = lowered.split()[2:]
                if any(arg not in _GIT_BRANCH_READONLY_FLAGS for arg in args):
                    return "normal"
            elif lowered.startswith(("ruff", "uv run ruff")) and _MUTATING_SAFE_ARG_PATTERN.search(
                stripped
            ):
                return "normal"
            return "safe"

    return "normal"


_SENSITIVE_ENV_SUFFIXES: tuple[str, ...] = ("_API_KEY", "_AUTH_TOKEN")
_SENSITIVE_ENV_EXACT: frozenset[str] = frozenset(
    {
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "MOONSHOTAI_API_KEY",
        "LOGFIRE_TOKEN",
    }
)


def _sanitized_shell_env() -> dict[str, str]:
    """Return a copy of the process environment stripped of LLM provider API keys."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in _SENSITIVE_ENV_EXACT
        and not k.upper().endswith(_SENSITIVE_ENV_SUFFIXES)
    }
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _decode_shell_output(data: bytes) -> str:
    """Decode subprocess output as UTF-8 first, falling back to the OS preferred encoding."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False) or "utf-8", errors="replace")


async def _terminate_process_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill the subprocess and its descendants cleanly on both Windows and POSIX."""
    if sys.platform == "win32" and proc.pid:
        with contextlib.suppress(OSError):
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/F",
                "/T",
                "/PID",
                str(proc.pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await killer.wait()
    elif proc.pid:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            with contextlib.suppress(ProcessLookupError, OSError):
                proc.kill()
    else:
        with contextlib.suppress(ProcessLookupError, OSError):
            proc.kill()
    with contextlib.suppress(ProcessLookupError, OSError):
        await proc.wait()


def _truncate_output(text: str, limit: int = MAX_SHELL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return f"{text[:limit]}\n... (truncated {omitted} chars)"


shell_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="shell",
    instructions=(
        "Use `run_shell` to run tests, linters, or workspace commands. "
        "Prefer read-only file tools over shell commands for reading or searching code."
    ),
)


@shell_toolset.tool
async def run_shell(
    ctx: RunContext[WorkspaceDeps],
    command: str,
    cwd: str = ".",
    timeout_seconds: int = DEFAULT_SHELL_TIMEOUT,
) -> str:
    """Execute a shell command asynchronously inside the workspace with permission checks.

    Args:
        command: Shell command string to execute.
        cwd: Working directory relative to workspace root (default: ".").
        timeout_seconds: Execution timeout in seconds (1 to 120, default: 30).
    """
    cleaned = command.strip()
    if not cleaned:
        return "Error: command cannot be empty."

    try:
        workdir = resolve_workspace_path(ctx.deps.workspace_root, cwd)
    except ValueError as exc:
        return f"Error: {exc}"

    if not workdir.is_dir():
        return f"Error: working directory '{cwd}' does not exist or is not a directory."

    risk = classify_command(cleaned)
    mode = ctx.deps.effective_permission_mode

    if mode == "read-only" and risk != "safe":
        return (
            f"Error: shell command blocked in 'read-only' mode (risk={risk}): `{cleaned}`. "
            "Only safe read-only/test commands are allowed in read-only mode."
        )

    if mode == "ask" and risk != "safe" and not getattr(ctx, "tool_call_approved", False):
        label = "DANGEROUS shell command" if risk == "dangerous" else "shell command"
        detail = f"Command: {cleaned}\nWorking dir: {workdir}\nRisk: {risk}"
        if not ctx.deps.request_approval(label, detail):
            return f"Command denied by user (risk={risk}): `{cleaned}`."

    clamped_timeout = max(1, min(timeout_seconds, MAX_SHELL_TIMEOUT))

    proc = await asyncio.create_subprocess_shell(
        cleaned,
        cwd=str(workdir),
        env=_sanitized_shell_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=(sys.platform != "win32"),
    )

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=clamped_timeout,
        )
    except TimeoutError:
        await _terminate_process_tree(proc)
        return f"Error: command timed out after {clamped_timeout}s: `{cleaned}`"
    except BaseException:
        await _terminate_process_tree(proc)
        raise

    stdout_text = _truncate_output(_decode_shell_output(stdout_bytes).strip())
    stderr_text = _truncate_output(_decode_shell_output(stderr_bytes).strip())

    parts = [f"exit_code={proc.returncode} | risk={risk} | cwd={cwd}"]
    if stdout_text:
        parts.append(f"--- stdout ---\n{stdout_text}")
    if stderr_text:
        parts.append(f"--- stderr ---\n{stderr_text}")
    if not stdout_text and not stderr_text:
        parts.append("(no output)")
    return "\n".join(parts)
