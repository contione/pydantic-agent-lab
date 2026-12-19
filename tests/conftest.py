"""Shared pytest fixtures to keep offline tests isolated from user home configs."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_lab import mcp_client


@pytest.fixture(autouse=True)
def _isolate_user_mcp_and_banner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Prevent developer `~/.contione/mcp_servers.json` from leaking into offline tests."""
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    monkeypatch.setattr(mcp_client, "USER_MCP_CONFIG_PATH", tmp_path / "__no_user_mcp__.json")
