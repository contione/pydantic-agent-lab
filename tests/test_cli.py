"""Smoke tests for contione-ai / mini-pup CLI."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from agent_lab import cli

runner = CliRunner()


def test_status_command() -> None:
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 0
    assert "mini-pup" in result.stdout


def test_no_subcommand_defaults_to_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[bool] = []
    monkeypatch.setattr(cli, "chat", lambda: called.append(True))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 0
    assert called == [True]
