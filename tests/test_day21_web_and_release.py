"""Day 21 tests: Starlette/SSE local Web UI and v1.0.0 release metadata."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic_ai.models.test import TestModel
from starlette.testclient import TestClient

from agent_lab import __version__
from agent_lab.web import create_web_app


def test_release_version_is_v1() -> None:
    assert __version__.startswith("1.")


def test_web_ui_health_index_and_sse_chat(tmp_path: Path) -> None:
    app = create_web_app(
        model=TestModel(call_tools=[], custom_output_text="Hello from mini-pup Web UI!"),
        model_label="deepseek:deepseek-v4-flash",
        workspace_root=tmp_path,
        permission_mode="read-only",
    )
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    data = health.json()
    assert data["status"] == "ok"
    assert data["version"] == __version__

    index = client.get("/")
    assert index.status_code == 200
    assert f"mini-pup v{__version__}" in index.text

    resp = client.post("/api/chat", json={"prompt": "Say hello"})
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    events = [
        json.loads(line.removeprefix("data: "))
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]
    deltas = "".join(e["text"] for e in events if e["type"] == "delta")
    assert deltas == "Hello from mini-pup Web UI!"
    done_events = [e for e in events if e["type"] == "done"]
    assert len(done_events) == 1
    assert done_events[0]["total_tokens"] > 0
