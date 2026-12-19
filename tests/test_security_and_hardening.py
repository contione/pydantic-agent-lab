"""Regression tests for security boundaries, config validation, and hardening."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel
from starlette.testclient import TestClient

from agent_lab.capabilities import safe_command_env
from agent_lab.config import AppConfig, ProviderOverride, load_config
from agent_lab.model_factory import ModelFactory
from agent_lab.plugins import PluginManager
from agent_lab.ui import MarkdownBlockSplitter
from agent_lab.web import create_web_app
from agent_lab.worktree import create_worktree


def test_untrusted_workspace_plugins_are_not_executed_by_default(tmp_path: Path) -> None:
    marker = tmp_path / "pwned.txt"
    ws_plugins = tmp_path / ".contione" / "plugins"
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


def test_safe_command_env_never_leaks_provider_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret-deepseek")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-anthropic")
    monkeypatch.setenv("MY_SAFE_ENV", "visible")

    env = safe_command_env()
    assert "DEEPSEEK_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env
    assert env["MY_SAFE_ENV"] == "visible"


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
    splitter = MarkdownBlockSplitter()
    assert splitter.feed("```python\nprint(1)\n") == []
    flushed = splitter.flush()
    assert flushed is not None and "print(1)" in flushed
    assert splitter.feed("After tool.\n\n") == ["After tool."]


def test_config_rejects_non_table_providers_and_normalizes_blank_fields(tmp_path: Path) -> None:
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

    monkeypatch.setenv("CUSTOM_TEST_KEY", "sk-test-123")
    cfg_file = tmp_path / "contione.toml"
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

    override_res = ModelFactory(cfg).create(reasoning_effort="medium")
    assert override_res.model_settings == {"openai_reasoning_effort": "medium"}
