from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _truncate(value: str, limit: int = 4000) -> str:
    return value if len(value) <= limit else value[:limit] + "...[truncated]"


class Store:
    def __init__(self, path: str | Path = "mcp_tools.db"):
        self.path = str(path)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self.lock:
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT,
                    method TEXT NOT NULL,
                    tool TEXT,
                    actor TEXT NOT NULL,
                    allowed INTEGER NOT NULL,
                    arguments TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT '',
                    error TEXT,
                    latency_ms REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            self.connection.commit()

    def create_ticket(
        self,
        title: str,
        priority: str,
        description: str = "",
    ) -> dict[str, Any]:
        with self.lock:
            cursor = self.connection.execute(
                """
                INSERT INTO tickets (title, priority, description, status, created_at)
                VALUES (?, ?, ?, 'open', ?)
                """,
                (title, priority, description, utc_now()),
            )
            self.connection.commit()
            ticket_id = int(cursor.lastrowid)
        ticket = self.get_ticket(ticket_id)
        assert ticket is not None
        return ticket

    def get_ticket(self, ticket_id: int) -> dict[str, Any] | None:
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_tickets(
        self,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        with self.lock:
            if status:
                rows = self.connection.execute(
                    "SELECT * FROM tickets WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = self.connection.execute(
                    "SELECT * FROM tickets ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(row) for row in rows]

    def add_audit(
        self,
        request_id: Any,
        method: str,
        tool: str | None,
        actor: str,
        allowed: bool,
        arguments: dict[str, Any] | None,
        result: Any,
        error: str | None,
        latency_ms: float,
    ) -> None:
        with self.lock:
            self.connection.execute(
                """
                INSERT INTO audit_events (
                    request_id, method, tool, actor, allowed, arguments,
                    result, error, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(request_id) if request_id is not None else None,
                    method,
                    tool,
                    actor,
                    int(allowed),
                    _truncate(json.dumps(arguments or {}, sort_keys=True)),
                    _truncate(json.dumps(result, sort_keys=True, default=str)),
                    error,
                    round(latency_ms, 3),
                    utc_now(),
                ),
            )
            self.connection.commit()

    def list_audit(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.connection.execute(
                "SELECT * FROM audit_events ORDER BY id ASC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        with self.lock:
            self.connection.close()
