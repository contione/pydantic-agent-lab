"""Day 7 tests: `write_file`, exact search/replace `edit_file`, unified diff, and permissions."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_lab.agent import ask_once
from agent_lab.deps import PermissionMode, WorkspaceDeps
from agent_lab.tools.edit import edit_file, make_unified_diff, write_file


def _ctx(root: Path, mode: PermissionMode = "full") -> SimpleNamespace:
    return SimpleNamespace(deps=WorkspaceDeps(workspace_root=root, permission_mode=mode))


def test_write_file_creates_and_protects_existing_file(tmp_path: Path) -> None:
    res = write_file(_ctx(tmp_path), "pkg/hello.py", "def hi() -> str:\n    return 'hi'\n")  # type: ignore[arg-type]
    assert "Created pkg/hello.py" in res
    assert "+++ b/pkg/hello.py" in res
    assert (tmp_path / "pkg" / "hello.py").read_text(encoding="utf-8").startswith("def hi()")

    # Refuses accidental overwrite by default
    blocked = write_file(_ctx(tmp_path), "pkg/hello.py", "new")  # type: ignore[arg-type]
    assert "already exists" in blocked

    # Allows explicit overwrite=True and returns unified diff
    overwritten = write_file(  # type: ignore[arg-type]
        _ctx(tmp_path), "pkg/hello.py", "def hi() -> str:\n    return 'hello'\n", overwrite=True
    )
    assert "Overwrote pkg/hello.py" in overwritten
    assert "-    return 'hi'" in overwritten
    assert "+    return 'hello'" in overwritten


def test_edit_file_enforces_uniqueness_and_returns_unified_diff(tmp_path: Path) -> None:
    target = tmp_path / "math_utils.py"
    target.write_text(
        "def add(a: int, b: int) -> int:\n"
        "    return a + b\n\n"
        "def double(x: int) -> int:\n"
        "    return x + x\n",
        encoding="utf-8",
    )

    # Non-existent snippet fails
    missing = edit_file(_ctx(tmp_path), "math_utils.py", "nonexistent", "replacement")  # type: ignore[arg-type]
    assert "not found" in missing

    # Ambiguous snippet fails unless replace_all=True
    ambiguous = edit_file(_ctx(tmp_path), "math_utils.py", "return ", "return  ")  # type: ignore[arg-type]
    assert "matched 2 times" in ambiguous

    # Unique snippet succeeds with unified diff
    edited = edit_file(  # type: ignore[arg-type]
        _ctx(tmp_path),
        "math_utils.py",
        "def double(x: int) -> int:\n    return x + x\n",
        "def double(x: int) -> int:\n    return x * 2\n",
    )
    assert "Edited math_utils.py (1 occurrence" in edited
    assert "--- a/math_utils.py" in edited
    assert "-    return x + x" in edited
    assert "+    return x * 2" in edited
    assert "return x * 2" in target.read_text(encoding="utf-8")


def test_write_and_edit_blocked_in_read_only_mode_and_path_traversal(tmp_path: Path) -> None:
    sample = tmp_path / "a.txt"
    sample.write_text("hello\n", encoding="utf-8")

    ro_write = write_file(_ctx(tmp_path, mode="read-only"), "new.txt", "data")  # type: ignore[arg-type]
    assert "read-only" in ro_write
    assert not (tmp_path / "new.txt").exists()

    ro_edit = edit_file(_ctx(tmp_path, mode="read-only"), "a.txt", "hello", "world")  # type: ignore[arg-type]
    assert "read-only" in ro_edit
    assert sample.read_text(encoding="utf-8") == "hello\n"

    escape = write_file(_ctx(tmp_path, mode="full"), "../escape.txt", "nope")  # type: ignore[arg-type]
    assert "Access denied" in escape


def test_make_unified_diff_formats_headers() -> None:
    diff = make_unified_diff("demo.py", "x = 1\n", "x = 2\n")
    assert "--- a/demo.py" in diff
    assert "+++ b/demo.py" in diff
    assert "-x = 1" in diff
    assert "+x = 2" in diff


def test_agent_can_edit_file_via_registered_toolset(tmp_path: Path) -> None:
    target = tmp_path / "calc.py"
    target.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    step = 0

    def editing_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal step
        step += 1
        if step == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="edit_file",
                        args={
                            "path": "calc.py",
                            "old_text": "return a + b\n",
                            "new_text": "return a + b\n\n\ndef multiply(a: int, b: int) -> int:\n    return a * b\n",
                        },
                    )
                ]
            )
        return ModelResponse(parts=[TextPart(content="Added multiply() to calc.py.")])

    deps = WorkspaceDeps(workspace_root=tmp_path, permission_mode="full")
    result = ask_once("Add multiply function", model=FunctionModel(editing_model), deps=deps)

    assert "Added multiply()" in result.output
    assert "def multiply(a: int, b: int) -> int:" in target.read_text(encoding="utf-8")


def test_edit_and_write_preserve_lf_crlf_and_utf8_bom(tmp_path: Path) -> None:
    lf_file = tmp_path / "script.sh"
    lf_file.write_bytes(b"#!/bin/bash\necho hi\n")
    out_lf = edit_file(_ctx(tmp_path), "script.sh", "echo hi", "echo bye")  # type: ignore[arg-type]
    assert "Edited script.sh" in out_lf
    assert lf_file.read_bytes() == b"#!/bin/bash\necho bye\n"

    bom_crlf = tmp_path / "win.ps1"
    bom_crlf.write_bytes(b"\xef\xbb\xbfWrite-Host 'a'\r\nWrite-Host 'b'\r\n")
    out_bom = edit_file(_ctx(tmp_path), "win.ps1", "Write-Host 'a'", "Write-Host 'ok'")  # type: ignore[arg-type]
    assert "Edited win.ps1" in out_bom
    assert bom_crlf.read_bytes() == b"\xef\xbb\xbfWrite-Host 'ok'\r\nWrite-Host 'b'\r\n"


def test_write_file_returns_clean_error_on_oserror(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from agent_lab.tools import edit as edit_mod

    def boom(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("file locked by another process")

    monkeypatch.setattr(edit_mod, "_write_text_with_style", boom)
    res = write_file(_ctx(tmp_path), "locked.txt", "hello")  # type: ignore[arg-type]
    assert res.startswith("Error: failed to write 'locked.txt':")
    assert "file locked" in res
