"""Smoke tests for mini-pup CLI."""

from typer.testing import CliRunner

from agent_lab.cli import app

runner = CliRunner()


def test_status_command() -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "mini-pup" in result.stdout
