"""Durable, idempotent cross-engine event outbox for Goldloop.

This is an integration boundary, not a transaction engine. Source systems publish facts;
workers lease events, perform downstream notifications/integrations, then acknowledge them.
SQLite/WAL keeps the default free-tier deployment self-contained.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

def _default_db() -> Path:
    """Resolved on every call (not at import) so the data folder can change, e.g. in tests. If /data isn't
    writable (a developer machine or CI), fall back to the repository's own data/ folder instead of crashing."""
    if DEFAULT_DB is not None:                 # explicit override (tests set this)
        return Path(DEFAULT_DB)
    if os.environ.get("GOLDLOOP_OUTBOX_DB"):
        return Path(os.environ["GOLDLOOP_OUTBOX_DB"])
    base = Path(os.environ.get("MINTMOGUL_DATA", "/data"))
    if not os.environ.get("MINTMOGUL_DATA") and not os.access(base if base.exists() else base.parent, os.W_OK):
        base = Path(__file__).resolve().parent.parent / "data"
    return base / "goldloop_outbox.sqlite3"


DEFAULT_DB = None   # kept for compatibility; use _default_db()


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    target = Path(path or _default_db())
    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(target), timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=15000")
    con.execute("""
        CREATE TABLE IF NOT EXISTS event_outbox (
            id INTEGER PRIMARY KEY,
            event_key TEXT NOT NULL UNIQUE,
            event_type TEXT NOT NULL,
            source TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','processing','delivered','dead')),
            attempts INTEGER NOT NULL DEFAULT 0,
            available_at REAL NOT NULL,
            lease_until REAL,
            lease_token TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            delivered_at REAL,
            last_error TEXT
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_outbox_ready ON event_outbox(status, available_at, id)")
    return con


def publish(event_type: str, source: str, payload: dict[str, Any], event_key: str,
            path: str | Path | None = None) -> int:
    """Append one event. Repeated event_key returns the original row (idempotent)."""
    if not event_type or not source or not event_key:
        raise ValueError("event_type, source and event_key are required")
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    now = time.time()
    con = _connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            """INSERT OR IGNORE INTO event_outbox
               (event_key,event_type,source,payload_json,available_at,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (event_key[:240], event_type[:120], source[:120], body, now, now, now),
        )
        row = con.execute("SELECT id FROM event_outbox WHERE event_key=?", (event_key[:240],)).fetchone()
        con.execute("COMMIT")
        return int(row["id"])
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def claim(limit: int = 25, lease_seconds: int = 60, path: str | Path | None = None) -> list[dict]:
    """Lease due events. Expired worker leases become claimable again."""
    limit = max(1, min(int(limit), 250))
    lease_seconds = max(5, min(int(lease_seconds), 3600))
    now = time.time()
    con = _connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            """SELECT id FROM event_outbox
               WHERE (status='pending' AND available_at<=?)
                  OR (status='processing' AND lease_until<=?)
               ORDER BY id LIMIT ?""",
            (now, now, limit),
        ).fetchall()
        claimed = []
        for row in rows:
            token = uuid.uuid4().hex
            con.execute(
                """UPDATE event_outbox SET status='processing', attempts=attempts+1,
                   lease_until=?, lease_token=?, updated_at=? WHERE id=?""",
                (now + lease_seconds, token, now, row["id"]),
            )
            item = con.execute("SELECT * FROM event_outbox WHERE id=?", (row["id"],)).fetchone()
            event = dict(item)
            event["payload"] = json.loads(event.pop("payload_json"))
            claimed.append(event)
        con.execute("COMMIT")
        return claimed
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def ack(event_id: int, lease_token: str, path: str | Path | None = None) -> bool:
    now = time.time()
    con = _connect(path)
    try:
        cur = con.execute(
            """UPDATE event_outbox SET status='delivered', delivered_at=?, updated_at=?,
               lease_until=NULL, lease_token=NULL, last_error=NULL
               WHERE id=? AND status='processing' AND lease_token=?""",
            (now, now, int(event_id), lease_token),
        )
        return cur.rowcount == 1
    finally:
        con.close()


def fail(event_id: int, lease_token: str, error: str, max_attempts: int = 8,
         path: str | Path | None = None) -> bool:
    """Retry with bounded exponential backoff; exhausted events move to dead-letter state."""
    now = time.time()
    con = _connect(path)
    try:
        row = con.execute(
            "SELECT attempts FROM event_outbox WHERE id=? AND status='processing' AND lease_token=?",
            (int(event_id), lease_token),
        ).fetchone()
        if not row:
            return False
        attempts = int(row["attempts"])
        status = "dead" if attempts >= max(1, int(max_attempts)) else "pending"
        delay = min(3600, 2 ** min(attempts, 11))
        cur = con.execute(
            """UPDATE event_outbox SET status=?, available_at=?, lease_until=NULL,
               lease_token=NULL, updated_at=?, last_error=? WHERE id=? AND status='processing'
               AND lease_token=?""",
            (status, now + delay, now, str(error)[:1000], int(event_id), lease_token),
        )
        return cur.rowcount == 1
    finally:
        con.close()


def stats(path: str | Path | None = None) -> dict[str, int]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT status, COUNT(*) n FROM event_outbox GROUP BY status").fetchall()
        result = {"pending": 0, "processing": 0, "delivered": 0, "dead": 0}
        result.update({r["status"]: int(r["n"]) for r in rows})
        return result
    finally:
        con.close()
