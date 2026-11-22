"""Discovery engine: independent adapters -> normalized Signals -> dedup -> store."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from ..db import DB, dumps, now
from ..text import classify_intent, fingerprint, jaccard, sanitize, terms


@dataclass
class Signal:
    source: str
    external_id: str
    url: str
    title: str
    body: str = ""
    author: str = ""
    created_at: str = ""
    signal_type: str = "discussion"  # request | discussion | paid_usage | supply
    metrics: dict = field(default_factory=dict)
    suspicious: bool = False


class Adapter:
    """Base class. Subclasses set name/kind/reliability and implement fetch()."""
    name = "base"
    kind = "community"
    reliability = 0.5          # prior; updated from observed fetch health
    requires: tuple[str, ...] = ()   # settings fields that must be non-empty

    def __init__(self, http, settings):
        self.http = http
        self.settings = settings

    def available(self) -> tuple[bool, str]:
        missing = [r for r in self.requires if not getattr(self.settings, r, "")]
        return (not missing, f"missing credentials: {', '.join(missing)}" if missing else "ok")

    def fetch(self) -> list[Signal]:
        raise NotImplementedError


def store_signals(db: DB, signals: list[Signal]) -> dict:
    """Insert signals idempotently. Exact (source, external_id) repeats are skipped; near-duplicates
    (same author restating, or cross-posted text) are stored but linked via duplicate_of so they do
    not inflate demand counts."""
    stats = {"new": 0, "seen": 0, "near_duplicate": 0}
    for s in signals:
        if db.one("SELECT 1 FROM signals WHERE source=? AND external_id=?", (s.source, s.external_id)):
            # refresh metrics (e.g. payer counts change) without creating a new signal
            db.x("UPDATE signals SET metrics=?, fetched_at=? WHERE source=? AND external_id=?",
                 (dumps(s.metrics), now(), s.source, s.external_id))
            stats["seen"] += 1
            continue
        text = f"{s.title}\n{s.body}"
        t = terms(text)
        fp = fingerprint(text)
        if s.signal_type == "trend":
            level, score = "trend", 0.0  # market momentum, never purchase intent
        elif s.signal_type in ("paid_usage", "supply"):
            level, score = ("paid_usage", 1.0) if s.signal_type == "paid_usage" else ("supply", 0.0)
        else:
            level, score = classify_intent(text, require_agent_context=s.metrics.get("author_kind") != "agent")
            if level in ("explicit_buy", "request"):
                s.signal_type = "request"
        dup = None
        # Same text from the SAME author (or anonymous) is a duplicate; the same need voiced by DIFFERENT agents is
        # independent demand and must be counted, not collapsed.
        row = db.one("SELECT id FROM signals WHERE fingerprint=? AND duplicate_of IS NULL AND (author=? OR author='' "
                     "OR ?='') LIMIT 1", (fp, s.author or "", s.author or ""))
        if row:
            dup = row["id"]
        elif s.author and s.signal_type == "request":
            for r in db.q("SELECT id, terms FROM signals WHERE author=? AND duplicate_of IS NULL "
                          "AND signal_type='request' ORDER BY id DESC LIMIT 50", (s.author,)):
                if jaccard(t, json.loads(r["terms"] or "[]")) >= 0.6:
                    dup = r["id"]
                    break
        db.x("""INSERT INTO signals (source,external_id,url,author,title,body,created_at,fetched_at,signal_type,
                intent_level,intent_score,fingerprint,terms,metrics,duplicate_of,suspicious)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (s.source, s.external_id, s.url, sanitize(s.author, 120), sanitize(s.title, 300),
              sanitize(s.body, 4000), s.created_at, now(), s.signal_type, level, score, fp, json.dumps(t),
              dumps(s.metrics), dup, int(s.suspicious)))
        stats["near_duplicate" if dup else "new"] += 1
    return stats


def record_source_health(db: DB, adapter: Adapter, ok: bool, err: str = "", status: str = "") -> None:
    db.x("INSERT OR IGNORE INTO sources(name, kind, reliability) VALUES (?,?,?)",
         (adapter.name, adapter.kind, adapter.reliability))
    if ok:
        db.x("UPDATE sources SET last_success=?, fetch_count=fetch_count+1, status='working', last_error=NULL "
             "WHERE name=?", (now(), adapter.name))
    else:
        db.x("UPDATE sources SET last_error=?, error_count=error_count+1, status=? WHERE name=?",
             (err[:300], status or "error", adapter.name))
    # reliability = prior blended with observed success rate
    r = db.one("SELECT fetch_count, error_count FROM sources WHERE name=?", (adapter.name,))
    total = r["fetch_count"] + r["error_count"]
    obs = r["fetch_count"] / total if total else 0.5
    db.x("UPDATE sources SET reliability=? WHERE name=?",
         (round(0.5 * adapter.reliability + 0.5 * obs, 3), adapter.name))
