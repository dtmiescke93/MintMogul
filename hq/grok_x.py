"""Dedicated, opt-in xAI/Grok X-intelligence client.

This is intentionally separate from hq.freebrain: Grok is never a general LLM fallback.
No request is made at import time. X Search is metered; callers must explicitly enable
it with GROK_X_ENABLED=true and provide XAI_API_KEY. Publishing is not implemented here.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API_URL = "https://api.x.ai/v1/responses"
MODEL = os.environ.get("GROK_X_MODEL", "grok-4.7")
_DEFAULT_STATE_DIR = Path(os.environ.get("MINTMOGUL_DATA") or (Path.home() / ".local" / "share" / "mintmogul"))
STATE_PATH = Path(os.environ.get("GROK_X_STATE") or (_DEFAULT_STATE_DIR / "grok_x_usage.sqlite3"))
DEFAULT_MAX_REQUESTS_PER_DAY = 2


class GrokXError(RuntimeError):
    """Sanitized Grok/X integration error."""


def _connect() -> sqlite3.Connection:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(STATE_PATH), timeout=10)
    con.execute("PRAGMA busy_timeout=10000")
    con.execute("""CREATE TABLE IF NOT EXISTS grok_x_usage (
        day TEXT PRIMARY KEY, requests INTEGER NOT NULL DEFAULT 0,
        posts INTEGER NOT NULL DEFAULT 0, profiles INTEGER NOT NULL DEFAULT 0,
        estimated_usd REAL NOT NULL DEFAULT 0
    )""")
    return con


def usage_snapshot() -> dict[str, Any]:
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with _connect() as con:
        row = con.execute("SELECT requests,posts,profiles,estimated_usd FROM grok_x_usage WHERE day=?", (day,)).fetchone()
    if not row:
        return {"day": day, "requests": 0, "posts": 0, "profiles": 0, "estimated_usd": 0.0}
    return {"day": day, "requests": row[0], "posts": row[1], "profiles": row[2], "estimated_usd": row[3]}


def search_x(prompt: str, *, max_turns: int = 1, allowed_handles: list[str] | None = None,
             from_date: str | None = None, to_date: str | None = None,
             image_understanding: bool = False, video_understanding: bool = False) -> dict[str, Any]:
    """Run a metered X Search request; disabled unless explicitly enabled by deployment config.

    Usage pricing is recorded from xAI's returned counts. The daily request ceiling is a
    conservative request-count guard, not a guaranteed dollar cap: fetched-item costs vary.
    """
    if os.environ.get("GROK_X_ENABLED", "").lower() not in {"1", "true", "yes"}:
        raise GrokXError("Grok X is disabled; set GROK_X_ENABLED=true only after owner approval")
    key = os.environ.get("XAI_API_KEY", "")
    if not key:
        raise GrokXError("XAI_API_KEY is not configured")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 12000:
        raise ValueError("prompt must contain 1-12000 characters")
    if not 1 <= int(max_turns) <= 2:
        raise ValueError("max_turns must be between 1 and 2")
    if allowed_handles is not None and (
        not isinstance(allowed_handles, list) or len(allowed_handles) > 20
    ):
        raise ValueError("allowed_handles must be a list of at most 20 X handles")
    if any(not isinstance(handle, str) for handle in (allowed_handles or [])):
        raise ValueError("allowed X handles must be strings")
    handles = list(dict.fromkeys(h.strip().lstrip("@") for h in (allowed_handles or []) if h.strip()))
    if from_date and to_date and from_date >= to_date:
        raise ValueError("to_date must be later than from_date")

    day = time.strftime("%Y-%m-%d", time.gmtime())
    limit = max(1, int(os.environ.get("GROK_X_MAX_REQUESTS_PER_DAY", DEFAULT_MAX_REQUESTS_PER_DAY)))
    with _connect() as con:
        con.execute("INSERT OR IGNORE INTO grok_x_usage(day) VALUES(?)", (day,))
        row = con.execute("SELECT requests FROM grok_x_usage WHERE day=?", (day,)).fetchone()
        if int(row[0]) >= limit:
            raise GrokXError("daily Grok X request limit reached")
        con.execute("UPDATE grok_x_usage SET requests=requests+1 WHERE day=?", (day,))

    tool: dict[str, Any] = {"type": "x_search"}
    if handles:
        tool["allowed_x_handles"] = handles
    if from_date:
        tool["from_date"] = from_date
    if to_date:
        tool["to_date"] = to_date
    if image_understanding:
        tool["enable_image_understanding"] = True
    if video_understanding:
        tool["enable_video_understanding"] = True
    body = {"model": MODEL, "input": prompt, "tools": [tool], "max_turns": int(max_turns)}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as response:  # noqa: S310  # nosec B310 - fixed HTTPS API_URL
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not expose response bodies that might contain provider or account details.
        raise GrokXError(f"xAI request failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise GrokXError("xAI request failed or returned invalid JSON") from None

    usage = payload.get("usage") or {}
    details = usage.get("server_side_tool_usage_details") or {}
    posts = max(0, int(details.get("x_posts_fetched") or 0))
    profiles = max(0, int(details.get("x_users_fetched") or 0))
    estimated = posts * 0.005 + profiles * 0.01
    with _connect() as con:
        con.execute("""UPDATE grok_x_usage SET posts=posts+?, profiles=profiles+?,
                    estimated_usd=estimated_usd+? WHERE day=?""", (posts, profiles, estimated, day))
    return {
        "provider": "xai_grok_x",
        "model": MODEL,
        "output": payload.get("output", []),
        "usage": usage,
        "estimated_x_search_usd": round(estimated, 6),
        "citations": payload.get("citations", []),
        "response_id": payload.get("id"),
    }
