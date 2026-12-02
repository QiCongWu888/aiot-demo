"""SQLite persistence: telemetry, commands, chats, audit.

One short-lived connection per operation keeps the demo thread-safe without a
connection pool. WAL mode is enabled once at startup.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    ts INTEGER,
    seq INTEGER,
    temp REAL,
    hum REAL,
    rssi INTEGER,
    fw TEXT,
    alert INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    action TEXT NOT NULL,
    value TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    cost_cny REAL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_telemetry_device ON telemetry(device_id, id);
CREATE INDEX IF NOT EXISTS idx_commands_device ON commands(device_id, id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _db_path() -> str:
    return get_settings().db_path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = Path(_db_path())
    if str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)


def insert_telemetry(device_id: str, payload: dict[str, Any], alert: bool) -> int:
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO telemetry
               (device_id, ts, seq, temp, hum, rssi, fw, alert, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                device_id,
                payload.get("ts"),
                payload.get("seq"),
                payload.get("temp"),
                payload.get("hum"),
                payload.get("rssi"),
                payload.get("fw"),
                1 if alert else 0,
                now(),
            ),
        )
        return int(cur.lastrowid)


def recent_telemetry(device_id: str, limit: int = 10) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM telemetry WHERE device_id = ? ORDER BY id DESC LIMIT ?",
            (device_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def insert_command(device_id: str, action: str, value: str, reason: str) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO commands (device_id, action, value, reason, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)",
            (device_id, action, value, reason, now()),
        )
        return int(cur.lastrowid)


def list_commands(device_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM commands WHERE device_id = ? AND id > ? ORDER BY id ASC LIMIT 50",
            (device_id, after_id),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_command_sent(command_id: int) -> None:
    with connect() as conn:
        conn.execute("UPDATE commands SET status = 'sent' WHERE id = ?", (command_id,))


def insert_chat(
    device_id: str | None,
    question: str,
    answer: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_cny: float = 0.0,
) -> int:
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO chats
               (device_id, question, answer, prompt_tokens, completion_tokens, cost_cny, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (device_id, question, answer, prompt_tokens, completion_tokens, cost_cny, now()),
        )
        return int(cur.lastrowid)


def audit(event: str, detail: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit (event, detail, created_at) VALUES (?, ?, ?)",
            (event, detail, now()),
        )


def recent_audit(limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]
