"""Tool Scout: a map of free APIs and MCP servers MintMogul could use as building blocks.

Sources (all free, no key): the community public-apis catalog (about 1,400 APIs with auth/HTTPS/CORS columns), and the
official MCP registry (servers with remote endpoints, already collected by discovery). Each tool is scored by how
well it matches current agent demand (opportunity terms).

The map is RESEARCH. A third-party API's terms often forbid resale, so MintMogul never wraps or resells one
automatically. A candidate becomes a product only through the normal builders, after its licence is checked
(`terms_verified`).
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from .db import now
from .text import terms

PUBLIC_APIS = "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md"
PUBLIC_APIS_ENABLED = False  # the public-apis catalog is hosted on GitHub: off by owner rule (no GitHub data)
ROW = re.compile(r"^\|\s*\[([^\]]+)\]\(([^)]+)\)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|")


def ensure(db):
    db.conn.execute("""CREATE TABLE IF NOT EXISTS tools (
        id INTEGER PRIMARY KEY, source TEXT, name TEXT, url TEXT, description TEXT, category TEXT, auth TEXT,
        https INTEGER, free_no_key INTEGER, terms TEXT, relevance REAL DEFAULT 0, terms_verified INTEGER DEFAULT 0,
        updated_at TEXT, UNIQUE(source, url))""")


def parse_public_apis(md: str) -> list[dict]:
    out, cat = [], ""
    for line in md.splitlines():
        if line.startswith("### "):
            cat = line[4:].strip()
            continue
        m = ROW.match(line)
        if m and cat:
            name, url, desc, auth, https, _cors = (x.strip() for x in m.groups())
            auth = auth.strip("` ").lower()
            out.append({"name": name, "url": url, "description": desc, "category": cat, "auth": auth or "no",
                        "https": https.lower() == "yes", "free_no_key": auth in ("no", "") and https.lower() == "yes"})
    return out


class ToolScout:
    role = "market_intel"

    def __init__(self, co, refresh_days: int = 7):
        self.co, self.refresh_days = co, refresh_days
        ensure(co.db)

    def stale(self) -> bool:
        r = self.co.db.one("SELECT MAX(updated_at) FROM tools WHERE source='public-apis'")[0]
        return not r or datetime.fromisoformat(r) < datetime.now(UTC) - timedelta(days=self.refresh_days)

    def run(self, force: bool = False) -> dict:
        co, db = self.co, self.co.db
        co.guard.require("market_intel", "fetch_external", "toolscout")
        added, fetch_error = 0, None
        rows = []
        if (force or self.stale()) and PUBLIC_APIS_ENABLED:
            try:
                _, _, raw = co.http.request("GET", PUBLIC_APIS, "public_apis", headers={"Accept": "text/plain"})
                rows = parse_public_apis(raw.decode("utf-8", "replace"))
            except Exception as e:  # catalog unreachable this cycle: keep the existing map, retry next cycle
                fetch_error = f"{type(e).__name__}: {e}"[:200]
        if rows:
            for t in rows:
                db.x("""INSERT INTO tools (source,name,url,description,category,auth,https,free_no_key,terms,updated_at)
                        VALUES ('public-apis',?,?,?,?,?,?,?,?,?) ON CONFLICT(source,url) DO UPDATE SET
                        description=excluded.description, auth=excluded.auth, free_no_key=excluded.free_no_key,
                        updated_at=excluded.updated_at""",
                     (t["name"], t["url"], t["description"][:300], t["category"], t["auth"], int(t["https"]),
                      int(t["free_no_key"]), json.dumps(terms(f"{t['name']} {t['description']} {t['category']}", 10)),
                      now()))
                added += 1
        for r in db.q("SELECT external_id, title, body, metrics, terms FROM signals WHERE source='mcp_registry'"):
            m = json.loads(r["metrics"] or "{}")
            if m.get("remotes"):
                db.x("""INSERT INTO tools (source,name,url,description,category,auth,https,free_no_key,terms,updated_at)
                        VALUES ('mcp_registry',?,?,?,'MCP server','unknown',1,0,?,?) ON CONFLICT(source,url)
                        DO UPDATE SET updated_at=excluded.updated_at""",
                     (r["title"], f"mcp:{r['external_id']}", (r["body"] or "")[:300], r["terms"], now()))
        demand = {}
        for o in db.q("SELECT terms, score FROM opportunities ORDER BY score DESC LIMIT 40"):
            for t in json.loads(o["terms"] or "[]")[:8]:
                demand[t] = demand.get(t, 0) + (o["score"] or 0)
        for t in db.q("SELECT id, terms, free_no_key FROM tools"):
            rel = sum(demand.get(w, 0) for w in json.loads(t["terms"] or "[]")) * (1.5 if t["free_no_key"] else 1.0)
            db.x("UPDATE tools SET relevance=? WHERE id=?", (round(rel, 4), t["id"]))
        top = [dict(r) for r in db.q("""SELECT source, name, url, category, auth, free_no_key, relevance FROM tools
                                        WHERE relevance>0 ORDER BY relevance DESC LIMIT 15""")]
        return {"catalog_rows_refreshed": added, "total_tools": db.one("SELECT COUNT(*) FROM tools")[0],
                "free_no_key": db.one("SELECT COUNT(*) FROM tools WHERE free_no_key=1")[0], "top_candidates": top,
                "fetch_error": fetch_error,
                "note": "research map only: third-party API terms are not verified, nothing is resold automatically"}
