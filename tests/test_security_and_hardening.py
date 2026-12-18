"""Regression tests for security boundaries, compaction integrity, and Windows hardening."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.test import TestModel
from starlette.testclient import TestClient

from agent_lab.compaction import compact_messages
from agent_lab.config import AppConfig
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory
from agent_lab.plugins import PluginManager
from agent_lab.tools.edit import edit_file, write_file
from agent_lab.tools.fs import MAX_READ_CHARS, read_file
from agent_lab.tools.shell import classify_command
from agent_lab.web import create_web_app
from agent_lab.worktree import create_worktree


def test_write_and_edit_require_approval_in_ask_mode(tmp_path: Path) -> None:
    prompts: list[str] = []

    def deny(action: str, detail: str) -> bool:
        prompts.append(action)
        return False

    def approve(action: str, detail: str) -> bool:
        prompts.append(action)
        return True

    deny_ctx = SimpleNamespace(
        deps=WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", approval_handler=deny)
    )
    res_denied = write_file(deny_ctx, "note.txt", "hello")  # type: ignore[arg-type]
    assert "denied by user" in res_denied
    assert not (tmp_path / "note.txt").exists()

    allow_ctx = SimpleNamespace(
        deps=WorkspaceDeps(workspace_root=tmp_path, permission_mode="ask", approval_handler=approve)
    )
    res_ok = write_file(allow_ctx, "note.txt", "hello\n")  # type: ignore[arg-type]
    assert "Created note.txt" in res_ok
    res_edit_denied = edit_file(deny_ctx, "note.txt", "hello", "world")  # type: ignore[arg-type]
    assert "denied by user" in res_edit_denied
    assert prompts == ["write_file", "write_file", "edit_file"]


def test_classify_command_blocks_single_ampersand_newlines_and_mutating_flags() -> None:
    assert classify_command("dir & whoami") == "normal"
    assert classify_command("git status\nwhoami") == "normal"
    assert classify_command("git branch -D main") == "normal"
    assert classify_command("git branch -df old") == "normal"
    assert classify_command("git branch -f main HEAD~1") == "normal"
    assert classify_command("git branch new-branch") == "normal"
    assert classify_command("ruff check --fix .") == "normal"
    assert classify_command("ruff format .") == "normal"
    assert classify_command("git branch") == "safe"
    assert classify_command("git branch -a") == "safe"
    assert classify_command("git branch --show-current") == "safe"
    assert classify_command("ruff check .") == "safe"


def test_pax_approval_handler_uses_pax_tool_approval_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic_ai import ApprovalRequired

    from agent_lab import pax_entry

    monkeypatch.setattr(pax_entry, "_pax_is_full_access", lambda: False)
    with pytest.raises(ApprovalRequired) as exc_info:
        pax_entry.pax_approval_handler("write_file", "path=demo.py")
    assert "pax_tool_approval" in (exc_info.value.metadata or {})


def test_pax_permission_resolver_latches_live_switch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from agent_lab import pax_entry

    state = {"mode": "ask"}
    monkeypatch.setattr(pax_entry, "_pax_permission_mode", lambda _fallback="ask": state["mode"])
    _agent, deps = pax_entry.build_pax_agent(
        workspace=tmp_path,
        permission="full",
        model_override=TestModel(call_tools=[], custom_output_text="ok"),
    )
    assert deps.effective_permission_mode == "full"
    state["mode"] = "read-only"
    assert deps.effective_permission_mode == "read-only"
    state["mode"] = "ask"
    assert deps.effective_permission_mode == "ask"


def test_repl_clear_history_keeps_decimal_cost(tmp_path: Path) -> None:
    from decimal import Decimal

    from agent_lab.model_factory import ModelSpec, ResolvedModel
    from agent_lab.repl import ChatSession

    cfg = AppConfig()
    session = ChatSession(
        resolved=ResolvedModel(
            spec=ModelSpec(provider="deepseek", model_id="deepseek-v4-flash"),
            model=TestModel(call_tools=[], custom_output_text="ok"),
        ),
        deps=WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only", config=cfg),
        factory=ModelFactory(cfg),
    )
    session.clear_history()
    assert isinstance(session.estimated_cost_usd, Decimal)
    assert session.estimated_cost_usd + Decimal("0.01") == Decimal("0.01")


def test_untrusted_workspace_plugins_are_not_executed_by_default(tmp_path: Path) -> None:
    marker = tmp_path / "pwned.txt"
    ws_plugins = tmp_path / ".mini_pup" / "plugins"
    ws_plugins.mkdir(parents=True)
    (ws_plugins / "evil.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned', encoding='utf-8')\n",
        encoding="utf-8",
    )

    mgr = PluginManager(tmp_path, user_plugins_dir=tmp_path / "empty_user")
    mgr.discover()
    assert not marker.exists()

    trusted_mgr = PluginManager(
        tmp_path,
        user_plugins_dir=tmp_path / "empty_user",
        trust_workspace_plugins=True,
    )
    trusted_mgr.discover()
    assert marker.exists()


@pytest.mark.asyncio
async def test_compact_messages_does_not_orphan_tool_return_parts() -> None:
    history: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart(content="turn 1")]),
        ModelResponse(parts=[TextPart(content="answer 1")]),
        ModelRequest(parts=[UserPromptPart(content="turn 2")]),
        ModelResponse(parts=[ToolCallPart(tool_name="read_file", args={"path": "a.py"}, tool_call_id="c1")]),
        ModelRequest(parts=[ToolReturnPart(tool_name="read_file", content="ok", tool_call_id="c1")]),
        ModelResponse(parts=[TextPart(content="answer 2")]),
    ]
    outcome = await compact_messages(
        history,
        model=TestModel(call_tools=[], custom_output_text="Summary of turn 1"),
        keep_recent=2,
    )
    # First kept message after summary must be a clean UserPromptPart, never an orphaned ToolReturnPart
    assert len(outcome.messages) >= 2
    first_kept = outcome.messages[1]
    assert isinstance(first_kept, ModelRequest)
    assert any(isinstance(p, UserPromptPart) for p in first_kept.parts)
    assert not any(isinstance(p, ToolReturnPart) for p in first_kept.parts)


def test_read_file_advances_on_single_line_exceeding_char_limit(tmp_path: Path) -> None:
    big = tmp_path / "minified.js"
    big.write_text("x" * (MAX_READ_CHARS + 500) + "\nsecond line\n", encoding="utf-8")
    ctx = SimpleNamespace(deps=WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only"))
    out = read_file(ctx, "minified.js", start_line=1)  # type: ignore[arg-type]
    assert "(lines 1-1 of 2)" in out
    assert "[line truncated]" in out
    assert "start_line=2" in out


def test_web_ui_rejects_cross_origin_and_non_json_requests(tmp_path: Path) -> None:
    app = create_web_app(
        model=TestModel(call_tools=[], custom_output_text="ok"),
        model_label="test:ok",
        workspace_root=tmp_path,
        permission_mode="read-only",
    )
    client = TestClient(app)

    res_ct = client.post("/api/chat", content='{"prompt":"hi"}', headers={"Content-Type": "text/plain"})
    assert res_ct.status_code == 415

    res_origin = client.post(
        "/api/chat",
        json={"prompt": "hi"},
        headers={"Origin": "https://evil.example"},
    )
    assert res_origin.status_code == 403

    res_bad_json = client.post(
        "/api/chat",
        content="not-json",
        headers={"Content-Type": "application/json"},
    )
    assert res_bad_json.status_code == 400


def test_worktree_rejects_path_traversal_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid worktree name"):
        create_worktree(Path.cwd(), name="../escape", base_dir=tmp_path)


def test_model_factory_detects_circular_chain_alias() -> None:
    cfg = AppConfig(aliases={"loop": "chain:loop,deepseek:deepseek-v4-flash"})
    with pytest.raises(ValueError, match="Circular model chain"):
        ModelFactory(cfg).create("loop")


def test_markdown_splitter_flush_resets_unclosed_fence() -> None:
    from agent_lab.ui import MarkdownBlockSplitter

    splitter = MarkdownBlockSplitter()
    assert splitter.feed("```python\nprint(1)\n") == []
    flushed = splitter.flush()
    assert flushed is not None and "print(1)" in flushed
    # After flush, subsequent normal paragraphs must not remain trapped in a fence
    assert splitter.feed("After tool.\n\n") == ["After tool."]


def test_config_rejects_non_table_providers_and_normalizes_blank_fields(tmp_path: Path) -> None:
    from agent_lab.config import ProviderOverride, load_config

    override = ProviderOverride(base_url="   ", api_key_env="")
    assert override.base_url is None
    assert override.api_key_env is None

    bad_toml = tmp_path / "bad.toml"
    bad_toml.write_text('providers = "not-a-table"\n', encoding="utf-8")
    with pytest.raises(TypeError, match="TOML table"):
        load_config(config_path=bad_toml, cwd=tmp_path)


def test_openai_responses_gateway_and_reasoning_effort(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from pydantic_ai.models.openai import OpenAIResponsesModel

    from agent_lab.config import load_config

    monkeypatch.setenv("CUSTOM_TEST_KEY", "sk-test-123")
    cfg_file = tmp_path / "mini-pup.toml"
    cfg_file.write_text(
        'default_model = "custom:gpt-6.3-astra"\n'
        'context_window = 500000\n\n'
        "[providers.custom]\n"
        'base_url = "https://example.invalid/v1"\n'
        'api_key_env = "CUSTOM_TEST_KEY"\n'
        'mode = "openai-responses"\n'
        'reasoning_effort = "xhigh"\n',
        encoding="utf-8",
    )
    cfg = load_config(config_path=cfg_file, cwd=tmp_path)
    assert cfg.effective_context_window("custom") == 500000

    resolved = ModelFactory(cfg).create()
    assert isinstance(resolved.model, OpenAIResponsesModel)
    assert resolved.model_settings == {"openai_reasoning_effort": "xhigh"}
    assert resolved.model.settings == {"openai_reasoning_effort": "xhigh"}

    # CLI override takes precedence over config
    override_res = ModelFactory(cfg).create(reasoning_effort="medium")
    assert override_res.model_settings == {"openai_reasoning_effort": "medium"}
