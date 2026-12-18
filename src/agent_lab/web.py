"""Day 21: Minimal local Starlette + SSE Web UI for mini-pup."""

from __future__ import annotations

import asyncio
import html
import json
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlparse

from pydantic_ai.models import Model
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

from agent_lab import __version__
from agent_lab.agent import ask_stream
from agent_lab.deps import PermissionMode, WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ResolvedModel

_INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Contione v__VERSION__ — Local Web UI</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 860px; margin: 24px auto; padding: 0 16px; background: #0f172a; color: #e2e8f0; }
    h1 { font-size: 1.35rem; color: #38bdf8; }
    #log { background: #1e293b; border-radius: 10px; padding: 16px; min-height: 360px; max-height: 62vh; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; }
    .user { color: #86efac; margin-top: 12px; font-weight: 600; }
    .tool { color: #94a3b8; font-size: 0.85rem; }
    .meta { color: #64748b; font-size: 0.8rem; margin-bottom: 8px; }
    form { display: flex; gap: 8px; margin-top: 12px; }
    input { flex: 1; padding: 10px 12px; border-radius: 8px; border: 1px solid #334155; background: #1e293b; color: #f8fafc; font-size: 0.95rem; }
    button { padding: 10px 18px; border-radius: 8px; border: none; background: #0284c7; color: white; font-weight: 600; cursor: pointer; }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
  </style>
</head>
<body>
  <h1>Contione v__VERSION__ <small style="color:#94a3b8">(__MODEL__)</small></h1>
  <div id="log"></div>
  <form id="chat-form">
    <input id="prompt" placeholder="Ask Contione about your workspace..." autocomplete="off" required />
    <button id="send" type="submit">Send</button>
  </form>
  <script>
    const log = document.getElementById("log");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("prompt");
    const btn = document.getElementById("send");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const prompt = input.value.trim();
      if (!prompt) return;
      input.value = "";
      btn.disabled = true;

      const userEl = document.createElement("div");
      userEl.className = "user";
      userEl.textContent = "you> " + prompt;
      log.appendChild(userEl);

      const botEl = document.createElement("div");
      log.appendChild(botEl);

      try {
        const resp = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt })
        });
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          const lines = buf.split("\\n\\n");
          buf = lines.pop() || "";
          for (const block of lines) {
            const dataLine = block.split("\\n").find((l) => l.startsWith("data: "));
            if (!dataLine) continue;
            const evt = JSON.parse(dataLine.slice(6));
            if (evt.type === "delta") botEl.textContent += evt.text;
            else if (evt.type === "tool") {
              const t = document.createElement("div");
              t.className = "tool";
              t.textContent = "🔧 " + evt.name + "(" + evt.args + ")";
              log.insertBefore(t, botEl);
            } else if (evt.type === "error") {
              const errEl = document.createElement("div");
              errEl.style.color = "#fb7185";
              errEl.textContent = "Error: " + evt.message;
              log.appendChild(errEl);
            } else if (evt.type === "done") {
              const m = document.createElement("div");
              m.className = "meta";
              m.textContent = `time=${evt.elapsed}s | total_tokens=${evt.total_tokens}`;
              log.appendChild(m);
            }
            log.scrollTop = log.scrollHeight;
          }
        }
      } catch (err) {
        const errEl = document.createElement("div");
        errEl.style.color = "#fb7185";
        errEl.textContent = "Error: " + (err && err.message ? err.message : String(err));
        log.appendChild(errEl);
      } finally {
        btn.disabled = false;
        input.focus();
      }
    });
  </script>
</body>
</html>
"""


def create_web_app(
    *,
    resolved: ResolvedModel | None = None,
    model: Model | str | None = None,
    model_label: str | None = None,
    workspace_root: Path | None = None,
    permission_mode: PermissionMode = "read-only",
) -> Starlette:
    """Create the local Starlette ASGI app with SSE streaming `/api/chat`."""
    active_model: Model | str
    active_label: str
    active_settings = None
    if resolved is not None:
        active_model = resolved.model
        active_label = resolved.spec.canonical
        active_settings = resolved.model_settings
    elif model is not None:
        active_model = model
        active_label = model_label or str(model)
    else:
        default_res = ModelFactory().create()
        active_model = default_res.model
        active_label = default_res.spec.canonical
        active_settings = default_res.model_settings

    deps = WorkspaceDeps(
        workspace_root=workspace_root or Path.cwd(),
        permission_mode=permission_mode,
    )

    async def index(_request: Request) -> HTMLResponse:
        page = (
            _INDEX_HTML.replace("__VERSION__", html.escape(__version__)).replace(
                "__MODEL__", html.escape(active_label)
            )
        )
        return HTMLResponse(page)

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "version": __version__,
                "model": active_label,
                "workspace": str(deps.workspace_root),
                "permission_mode": deps.permission_mode,
            }
        )

    async def chat_sse(request: Request) -> StreamingResponse | JSONResponse:
        content_type = request.headers.get("content-type", "")
        if not content_type.lower().startswith("application/json"):
            return JSONResponse({"error": "Content-Type must be application/json"}, status_code=415)
        if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
            return JSONResponse({"error": "Cross-site requests are forbidden"}, status_code=403)
        origin = request.headers.get("origin")
        if origin:
            parsed_origin = urlparse(origin)
            if parsed_origin.netloc != request.url.netloc:
                return JSONResponse({"error": "Cross-origin requests are forbidden"}, status_code=403)

        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
        if not isinstance(payload, dict):
            return JSONResponse({"error": "JSON body must be an object"}, status_code=400)

        prompt = str(payload.get("prompt", "")).strip()
        if not prompt:
            return StreamingResponse(
                iter([f"data: {json.dumps({'type': 'error', 'message': 'empty prompt'})}\n\n"]),
                media_type="text/event-stream",
            )

        queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()

        async def _producer() -> None:
            try:
                turn = await ask_stream(
                    prompt,
                    model=active_model,
                    model_settings=active_settings,
                    deps=deps,
                    on_delta=lambda chunk: queue.put_nowait({"type": "delta", "text": chunk}),
                    on_tool_call=lambda name, args: queue.put_nowait(
                        {"type": "tool", "name": name, "args": args}
                    ),
                )
                queue.put_nowait(
                    {
                        "type": "done",
                        "elapsed": round(turn.elapsed_seconds, 2),
                        "total_tokens": turn.usage.total_tokens,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                queue.put_nowait({"type": "error", "message": str(exc)})
            finally:
                queue.put_nowait(None)

        async def _stream() -> AsyncIterator[str]:
            task = asyncio.create_task(_producer())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            finally:
                if not task.done():
                    task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        return StreamingResponse(_stream(), media_type="text/event-stream")

    return Starlette(
        routes=[
            Route("/", index),
            Route("/health", health),
            Route("/api/chat", chat_sse, methods=["POST"]),
        ]
    )
