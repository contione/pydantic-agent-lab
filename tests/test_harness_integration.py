"""Tests for the official `pydantic-ai-harness` integration in Contione."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.coder import Coder
from pydantic_ai_harness.permissions import Permissions
from pydantic_ai_harness.report_tool_errors import ReportToolErrors
from pydantic_ai_harness.skills import Skills

from agent_lab.agent import ask_once, ask_stream, create_agent
from agent_lab.capabilities import (
    ContioneWorkspaceCapability,
    WorkspaceContextCapability,
    default_capabilities,
    default_skill_directories,
    safe_command_env,
)
from agent_lab.deps import WorkspaceDeps


def test_default_capabilities_composes_official_harness_stack() -> None:
    caps = default_capabilities()
    types = [type(c) for c in caps]
    assert ContioneWorkspaceCapability in types
    assert WorkspaceContextCapability in types
    assert Coder in types
    assert Skills in types
    assert Permissions in types
    assert ReportToolErrors in types


def test_safe_command_env_strips_provider_api_keys() -> None:
    env = safe_command_env(
        {
            "PATH": "/usr/bin",
            "DEEPSEEK_API_KEY": "sk-secret",
            "OPENAI_API_KEY": "sk-openai",
            "CUSTOM_AUTH_TOKEN": "tok-123",
            "CONTIONE_SAFE_FLAG": "1",
        }
    )
    assert "DEEPSEEK_API_KEY" not in env
    assert "OPENAI_API_KEY" not in env
    assert "CUSTOM_AUTH_TOKEN" not in env
    assert env["PATH"] == "/usr/bin"
    assert env["CONTIONE_SAFE_FLAG"] == "1"


def test_harness_coder_tools_list_and_read_workspace(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hello harness world\n", encoding="utf-8")
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")

    result = ask_once(
        "List and inspect files",
        model=TestModel(call_tools=["list_files"]),
        deps=deps,
    )
    assert "hello.txt" in result.output


def test_harness_permissions_enforce_read_only_ask_and_full_modes(tmp_path: Path) -> None:
    # 1. read-only mode hides write_file from the model via read-only workspace
    from pydantic_ai.exceptions import UserError

    ro_prompts: list[str] = []
    ro_deps = WorkspaceDeps(
        workspace_root=tmp_path,
        permission_mode="read-only",
        approval_handler=lambda action, detail: ro_prompts.append(action) or True,
    )
    with pytest.raises(UserError, match="write_file"):
        ask_once("create file", model=TestModel(call_tools=["write_file"]), deps=ro_deps)
    assert ro_prompts == []
    assert not (tmp_path / "a").exists()

    # 2. ask mode calls approval_handler; denying keeps file absent
    ask_prompts: list[str] = []

    def deny(action: str, detail: str) -> bool:
        ask_prompts.append(action)
        return False

    deny_deps = WorkspaceDeps(
        workspace_root=tmp_path,
        permission_mode="ask",
        approval_handler=deny,
    )
    ask_once("create file", model=TestModel(call_tools=["write_file"]), deps=deny_deps)
    assert len(ask_prompts) == 1
    assert "WRITE" in ask_prompts[0]
    assert not (tmp_path / "a").exists()

    # 3. ask mode approving allows write_file to succeed
    approve_prompts: list[str] = []

    def approve(action: str, detail: str) -> bool:
        approve_prompts.append(action)
        return True

    allow_deps = WorkspaceDeps(
        workspace_root=tmp_path,
        permission_mode="ask",
        approval_handler=approve,
    )
    ask_once("create file", model=TestModel(call_tools=["write_file"]), deps=allow_deps)
    assert len(approve_prompts) == 1
    assert (tmp_path / "a").is_file()

    # 4. full mode executes directly without prompting
    (tmp_path / "a").unlink()
    full_prompts: list[str] = []
    full_deps = WorkspaceDeps(
        workspace_root=tmp_path,
        permission_mode="full",
        approval_handler=lambda action, detail: full_prompts.append(action) or False,
    )
    ask_once("create file", model=TestModel(call_tools=["write_file"]), deps=full_deps)
    assert full_prompts == []
    assert (tmp_path / "a").is_file()


@pytest.mark.asyncio
async def test_ask_stream_handles_harness_permissions_approval_loop(tmp_path: Path) -> None:
    prompts: list[str] = []
    deps = WorkspaceDeps(
        workspace_root=tmp_path,
        permission_mode="ask",
        approval_handler=lambda action, detail: prompts.append(action) or True,
    )
    turn = await ask_stream(
        "write a file",
        model=TestModel(call_tools=["write_file"]),
        deps=deps,
    )
    assert len(prompts) == 1
    assert (tmp_path / "a").is_file()
    assert turn.output


def test_harness_skills_and_repo_context_are_discovered(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("HARNESS_RULE_SENTINEL", encoding="utf-8")
    skill_dir = tmp_path / ".agents" / "skills" / "demo-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: Demo harness skill\n---\n\nAlways check demo.\n",
        encoding="utf-8",
    )

    seen_instructions: list[str] = []
    seen_tools: list[str] = []

    async def inspect_stream(_messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        seen_tools.extend(t.name for t in info.function_tools)
        if info.instructions:
            seen_instructions.append(info.instructions)
        yield "inspected"

    agent = create_agent(
        FunctionModel(stream_function=inspect_stream),
        capabilities=[
            ContioneWorkspaceCapability(),
            WorkspaceContextCapability(),
            Coder[WorkspaceDeps](sub_agents=False, detect_loops=False, repo_context=True),
            Skills[WorkspaceDeps](
                directories=default_skill_directories(),
                missing_directories="skip",
                duplicate_names="keep_first",
                unknown_names="skip",
            ),
        ],
    )
    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="full")
    res = agent.run_sync("check rules and skills", deps=deps)
    assert res.output == "inspected"
    assert {"read_file", "write_file", "edit_file", "list_files", "grep", "shell"}.issubset(
        set(seen_tools)
    )
    joined_instructions = "\n".join(seen_instructions)
    assert "HARNESS_RULE_SENTINEL" in joined_instructions
    assert "demo-skill" in joined_instructions
