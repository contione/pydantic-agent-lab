"""Day 9: SQLite session persistence (`config.db`) using `ModelMessagesTypeAdapter`."""

from __future__ import annotations

import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic_ai import ModelMessage, ModelMessagesTypeAdapter
from pydantic_ai.usage import RunUsage

DEFAULT_DB_PATH = Path.home() / ".contione" / "config.db"
DB_ENV_VAR = "CONTIONE_DB"
LEGACY_DB_ENV_VAR = "MINI_PUP_DB"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    model_spec TEXT NOT NULL,
    workspace_root TEXT NOT NULL,
    messages_json TEXT NOT NULL,
    turn_count INTEGER NOT NULL DEFAULT 0,
    requests INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd TEXT NOT NULL DEFAULT '0',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_updated_at ON sessions (updated_at DESC);
"""


def default_db_path() -> Path:
    """Resolve the active SQLite database path (`CONTIONE_DB` env or `~/.contione/config.db`)."""
    env_val = (
        os.environ.get(DB_ENV_VAR, "").strip()
        or os.environ.get(LEGACY_DB_ENV_VAR, "").strip()
    )
    if env_val:
        return Path(env_val).expanduser().resolve()
    return DEFAULT_DB_PATH


def new_session_id() -> str:
    """Generate a short, readable 8-hex session identifier."""
    return uuid.uuid4().hex[:8]


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """Lightweight session metadata for listing via `/sessions` or `mini-pup sessions`."""

    id: str
    title: str
    model_spec: str
    workspace_root: str
    turn_count: int
    total_tokens: int
    estimated_cost_usd: Decimal
    updated_at: str


@dataclass(frozen=True, slots=True)
class StoredSession:
    """Full persisted session record with deserialized `ModelMessage` history."""

    id: str
    title: str
    model_spec: str
    workspace_root: str
    messages: list[ModelMessage]
    turn_count: int
    usage: RunUsage
    estimated_cost_usd: Decimal
    created_at: str
    updated_at: str


class SessionStore:
    """SQLite-backed session persistence aligned with Pax's `config.db`."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = (db_path or default_db_path()).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def save_session(
        self,
        *,
        session_id: str,
        title: str,
        model_spec: str,
        workspace_root: Path,
        messages: list[ModelMessage],
        turn_count: int,
        usage: RunUsage,
        estimated_cost_usd: Decimal,
    ) -> None:
        """Insert or update a session snapshot in SQLite."""
        messages_json = ModelMessagesTypeAdapter.dump_json(messages).decode("utf-8")
        now = _utc_now_iso()
        clean_title = (title.strip() or "(untitled)")[:80]

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, title, model_spec, workspace_root, messages_json,
                    turn_count, requests, input_tokens, output_tokens, total_tokens,
                    estimated_cost_usd, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    model_spec = excluded.model_spec,
                    workspace_root = excluded.workspace_root,
                    messages_json = excluded.messages_json,
                    turn_count = excluded.turn_count,
                    requests = excluded.requests,
                    input_tokens = excluded.input_tokens,
                    output_tokens = excluded.output_tokens,
                    total_tokens = excluded.total_tokens,
                    estimated_cost_usd = excluded.estimated_cost_usd,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    clean_title,
                    model_spec,
                    str(workspace_root),
                    messages_json,
                    turn_count,
                    usage.requests,
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.total_tokens,
                    str(estimated_cost_usd),
                    now,
                    now,
                ),
            )

    def load_session(self, session_id_or_prefix: str) -> StoredSession | None:
        """Load a session by exact ID or unique prefix match."""
        query = session_id_or_prefix.strip()
        if not query:
            return None

        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (query,)).fetchone()
            if row is None:
                escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                matches = conn.execute(
                    "SELECT * FROM sessions WHERE id LIKE ? ESCAPE '\\' ORDER BY updated_at DESC LIMIT 2",
                    (f"{escaped}%",),
                ).fetchall()
                if len(matches) == 1:
                    row = matches[0]
                elif len(matches) > 1:
                    raise ValueError(
                        f"Ambiguous session prefix '{query}': matches multiple sessions. "
                        "Provide more characters."
                    )

        if row is None:
            return None

        messages = list(ModelMessagesTypeAdapter.validate_json(row["messages_json"]))
        usage = RunUsage(
            requests=int(row["requests"]),
            input_tokens=int(row["input_tokens"]),
            output_tokens=int(row["output_tokens"]),
        )
        return StoredSession(
            id=row["id"],
            title=row["title"],
            model_spec=row["model_spec"],
            workspace_root=row["workspace_root"],
            messages=messages,
            turn_count=int(row["turn_count"]),
            usage=usage,
            estimated_cost_usd=Decimal(row["estimated_cost_usd"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_sessions(self, *, limit: int = 20) -> list[SessionSummary]:
        """List recent sessions ordered by last update time (newest first)."""
        clamped = max(1, min(limit, 100))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, model_spec, workspace_root, turn_count,
                       total_tokens, estimated_cost_usd, updated_at
                FROM sessions
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (clamped,),
            ).fetchall()

        return [
            SessionSummary(
                id=row["id"],
                title=row["title"],
                model_spec=row["model_spec"],
                workspace_root=row["workspace_root"],
                turn_count=int(row["turn_count"]),
                total_tokens=int(row["total_tokens"]),
                estimated_cost_usd=Decimal(row["estimated_cost_usd"]),
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def delete_session(self, session_id: str) -> bool:
        """Delete a session by exact ID. Returns True if a row was removed."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id.strip(),))
            return cur.rowcount > 0
