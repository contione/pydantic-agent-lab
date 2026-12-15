"""Day 6 tests: safe read-only workspace tools (`list_dir`, `read_file`, `grep_search`)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_lab.agent import ask_once
from agent_lab.deps import WorkspaceDeps
from agent_lab.tools.fs import grep_search, list_dir, read_file, resolve_workspace_path


def _ctx(root: Path) -> SimpleNamespace:
    return SimpleNamespace(deps=WorkspaceDeps(workspace_root=root, permission_mode="read-only"))


def test_resolve_workspace_path_blocks_traversal(tmp_path: Path) -> None:
    inside = resolve_workspace_path(tmp_path, "src/app.py")
    assert inside == (tmp_path / "src" / "app.py").resolve()

    with pytest.raises(ValueError, match="Access denied"):
        resolve_workspace_path(tmp_path, "../outside.txt")

    outside_abs = tmp_path.parent / "secret.txt"
    with pytest.raises(ValueError, match="Access denied"):
        resolve_workspace_path(tmp_path, str(outside_abs))


def test_list_dir_ignores_noise_respects_depth_and_truncates(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("git", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "src" / "nested").mkdir()
    (tmp_path / "src" / "nested" / "deep.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")

    out = list_dir(_ctx(tmp_path), path=".", max_depth=2)  # type: ignore[arg-type]
    assert ".git" not in out
    assert ".venv" not in out
    assert "src/" in out
    assert "main.py" in out
    assert "deep.py" not in out  # depth 3 excluded when max_depth=2

    truncated = list_dir(_ctx(tmp_path), path=".", max_depth=3, max_entries=2)  # type: ignore[arg-type]
    assert "truncated" in truncated


def test_read_file_line_ranges_truncation_and_binary_guard(tmp_path: Path) -> None:
    sample = tmp_path / "demo.py"
    sample.write_text("\n".join(f"line_{i}" for i in range(1, 31)), encoding="utf-8")

    out = read_file(_ctx(tmp_path), "demo.py", start_line=5, end_line=10)  # type: ignore[arg-type]
    assert "lines 5-10 of 30" in out
    assert "   5 | line_5" in out
    assert "  10 | line_10" in out
    assert "start_line=11" in out

    # Binary guard
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\x89PNG\x00\x00\x01\x02")
    bin_out = read_file(_ctx(tmp_path), "blob.bin")  # type: ignore[arg-type]
    assert "binary file" in bin_out

    # Path traversal blocked inside tool
    escape_out = read_file(_ctx(tmp_path), "../../etc/passwd")  # type: ignore[arg-type]
    assert "Access denied" in escape_out


def test_grep_search_regex_glob_and_invalid_pattern(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("def greet():\n    return 'Hello World'\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("hello world in markdown\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "skip.py").write_text("Hello World\n", encoding="utf-8")

    py_only = grep_search(_ctx(tmp_path), r"Hello\s+World", file_glob="*.py")  # type: ignore[arg-type]
    assert "a.py:2:" in py_only
    assert "b.md" not in py_only
    assert ".venv" not in py_only

    case_insensitive = grep_search(  # type: ignore[arg-type]
        _ctx(tmp_path), "hello world", case_sensitive=False
    )
    assert "a.py:2:" in case_insensitive
    assert "b.md:1:" in case_insensitive

    bad_regex = grep_search(_ctx(tmp_path), "[unclosed")  # type: ignore[arg-type]
    assert "invalid regex" in bad_regex


def test_agent_calls_registered_fs_tools_end_to_end(tmp_path: Path) -> None:
    (tmp_path / "hello.py").write_text("ANSWER = 42\n", encoding="utf-8")
    seen_tool_names: list[str] = []

    def tool_calling_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not seen_tool_names:
            seen_tool_names.extend(t.name for t in info.function_tools)
            return ModelResponse(
                parts=[ToolCallPart(tool_name="read_file", args={"path": "hello.py"})]
            )
        # Second turn: inspect tool return content in message history
        tool_output = str(messages[-1].parts[0].content)
        return ModelResponse(parts=[TextPart(content=f"Read result: {tool_output}")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="read-only")
    result = ask_once("Read hello.py", model=FunctionModel(tool_calling_model), deps=deps)

    assert {"list_dir", "read_file", "grep_search"}.issubset(set(seen_tool_names))
    assert "ANSWER = 42" in result.output
    assert result.usage.requests == 2
