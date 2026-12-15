"""Day 8 tests: async `run_shell`, command risk classification, timeouts, and HITL approval."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_lab.agent import ask_once
from agent_lab.deps import ApprovalHandler, PermissionMode, WorkspaceDeps
from agent_lab.tools.shell import classify_command, run_shell


def _ctx(
    root: Path,
    mode: PermissionMode = "ask",
    approval_handler: ApprovalHandler | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        deps=WorkspaceDeps(
            workspace_root=root,
            permission_mode=mode,
            approval_handler=approval_handler,
        )
    )


def test_classify_command_risk_levels() -> None:
    assert classify_command("uv run pytest -v") == "safe"
    assert classify_command("git status") == "safe"
    assert classify_command("python --version") == "safe"

    # Chained commands must never bypass as safe
    assert classify_command("pytest && echo done") == "normal"
    assert classify_command("pytest && rm -rf /tmp/foo") == "dangerous"

    assert classify_command("mkdir new_dir") == "normal"
    assert classify_command("rm -rf build/") == "dangerous"
    assert classify_command("git reset --hard HEAD~1") == "dangerous"
    assert classify_command("git push origin main --force") == "dangerous"
    assert classify_command("Remove-Item -Recurse -Force ./dist") == "dangerous"


@pytest.mark.asyncio
async def test_run_shell_permission_modes_and_hitl_approval(tmp_path: Path) -> None:
    prompted: list[tuple[str, str]] = []

    def approve(action: str, detail: str) -> bool:
        prompted.append((action, detail))
        return True

    def deny(action: str, detail: str) -> bool:
        prompted.append((action, detail))
        return False

    # 1. ask mode: safe command auto-runs WITHOUT prompting
    safe_out = await run_shell(_ctx(tmp_path, "ask", deny), "python --version")  # type: ignore[arg-type]
    assert "exit_code=0" in safe_out
    assert prompted == []

    # 2. ask mode: normal command prompts and respects denial
    cmd = f'"{sys.executable}" -c "print(123)"'
    denied_out = await run_shell(_ctx(tmp_path, "ask", deny), cmd)  # type: ignore[arg-type]
    assert "denied by user" in denied_out
    assert len(prompted) == 1

    # 3. ask mode: normal command executes when approved
    approved_out = await run_shell(_ctx(tmp_path, "ask", approve), cmd)  # type: ignore[arg-type]
    assert "exit_code=0" in approved_out
    assert "123" in approved_out
    assert len(prompted) == 2

    # 4. read-only mode: blocks normal/dangerous commands outright
    ro_out = await run_shell(_ctx(tmp_path, "read-only", approve), cmd)  # type: ignore[arg-type]
    assert "blocked in 'read-only' mode" in ro_out

    # 5. full mode: executes without prompting
    prompted.clear()
    full_out = await run_shell(_ctx(tmp_path, "full", deny), cmd)  # type: ignore[arg-type]
    assert "exit_code=0" in full_out
    assert "123" in full_out
    assert prompted == []


@pytest.mark.asyncio
async def test_run_shell_timeout_and_cwd_traversal(tmp_path: Path) -> None:
    escape_out = await run_shell(_ctx(tmp_path, "full"), "python --version", cwd="..")  # type: ignore[arg-type]
    assert "Access denied" in escape_out

    slow_cmd = f'"{sys.executable}" -c "import time; time.sleep(5)"'
    timeout_out = await run_shell(_ctx(tmp_path, "full"), slow_cmd, timeout_seconds=1)  # type: ignore[arg-type]
    assert "timed out after 1s" in timeout_out


def test_agent_invokes_run_shell_end_to_end(tmp_path: Path) -> None:
    step = 0

    def shell_calling_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal step
        step += 1
        if step == 1:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="run_shell", args={"command": "python --version"})]
            )
        tool_result = str(messages[-1].parts[0].content)
        return ModelResponse(parts=[TextPart(content=f"Shell output: {tool_result}")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask")
    result = ask_once("Check python version", model=FunctionModel(shell_calling_model), deps=deps)

    assert "exit_code=0" in result.output
    assert "Python" in result.output
    assert result.usage.requests == 2
