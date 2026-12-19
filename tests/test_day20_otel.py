"""Day 20 tests: OpenTelemetry instrumentation via `Agent.instrument_all()` & trace tree."""

from __future__ import annotations

from pathlib import Path

from pydantic_ai.models.test import TestModel

from agent_lab.agent import ask_once
from agent_lab.deps import WorkspaceDeps
from agent_lab.telemetry import configure_telemetry, format_trace_tree


def test_opentelemetry_captures_agent_and_tool_spans(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("otel works", encoding="utf-8")
    handle = configure_telemetry(in_memory=True, console_export=False)
    try:
        deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
        res = ask_once("List files", model=TestModel(call_tools=["list_files"]), deps=deps)
        assert "note.txt" in res.output

        spans = handle.get_spans()
        assert len(spans) >= 3
        tree = format_trace_tree(spans)
        assert "list_files" in tree or "execute_tool" in tree
        assert "ms)" in tree
    finally:
        handle.shutdown()
