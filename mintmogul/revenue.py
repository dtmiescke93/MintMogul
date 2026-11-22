"""Volume levers for per-call APIs: prepaid call packs (API keys), a response cache, and public reliability stats.

Agents in automated loops pick the endpoint that is cheapest, fastest and most reliable, then call it thousands of times.
  * Call packs: pay once over x402 for 100 / 1,000 / 10,000 calls at a volume discount. You get an API key
    (shown once; only its SHA-256 hash is stored) and send it as `X-MintMogul-Key`. Credits are decremented
    atomically, so a key can never be overdrawn.
  * Cache: identical read-only requests within a short TTL are answered from memory (faster, fewer upstream RPC calls).
  * Stats: every API call records success and latency; /status.json publishes 7-day availability and latency,
    which directories (Bazaar featured tier: >= 99% availability) and agents use to choose providers.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta

from .db import now

PACKS = {100: 0.10, 1000: 0.25, 10000: 0.40}   # calls -> discount vs. per-call price
CACHE_TTL = {"block_number": 10}                  # seconds; default for other read ops below
DEFAULT_TTL = 30
CACHEABLE_PREFIXES = ("chain-lens", "erc-20-balance-api", "token-metadata-api", "native-balance-api",
                      "token-allowance-api", "nft-owner-api", "contract-detector-api", "transaction-receipt-api",
                      "chain-head-api", "token-risk-scanner")


def ensure(db):
    db.conn.executescript("""
        CREATE TABLE IF NOT EXISTS api_keys (key_hash TEXT PRIMARY KEY, slug TEXT, credits INTEGER, order_id INTEGER,
                                             created_at TEXT, last_used TEXT);
        CREATE TABLE IF NOT EXISTS api_stats (day TEXT, slug TEXT, calls INTEGER DEFAULT 0, errors INTEGER DEFAULT 0,
                                              total_ms REAL DEFAULT 0, cache_hits INTEGER DEFAULT 0,
                                              PRIMARY KEY(day, slug));
    """)


def pack_price(per_call: float, size: int) -> float:
    if size not in PACKS:
        raise ValueError(f"pack size must be one of {sorted(PACKS)}")
    return round(max(per_call * size * (1 - PACKS[size]), 0.01), 4)


class Keys:
    def __init__(self, db):
        self.db = db
        ensure(db)
        self._lock = threading.Lock()

    @staticmethod
    def _h(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def issue(self, slug: str, credits: int, order_id: int) -> str:
        """Idempotent per order: a retried purchase never mints a second key."""
        row = self.db.one("SELECT key_hash FROM api_keys WHERE order_id=?", (order_id,))
        if row:
            return ""  # already issued (the key itself was shown once and is not recoverable)
        key = "mmk_" + secrets.token_urlsafe(24)
        self.db.x("INSERT INTO api_keys VALUES (?,?,?,?,?,NULL)", (self._h(key), slug, credits, order_id, now()))
        return key

    def consume(self, key: str, slug: str, n: int = 1) -> int | None:
        """Use n credits. Returns remaining credits, or None if the key is invalid, for another product, or short."""
        if not key or not key.startswith("mmk_") or len(key) > 80:
            return None
        h = self._h(key)
        with self._lock:
            cur = self.db.conn.execute("UPDATE api_keys SET credits=credits-?, last_used=? WHERE key_hash=? AND slug=? "
                                       "AND credits>=?", (n, now(), h, slug, n))
            if cur.rowcount != 1:
                return None
            return self.db.one("SELECT credits FROM api_keys WHERE key_hash=?", (h,))[0]


class Cache:
    def __init__(self, max_items: int = 5000, clock=time.time):
        self.data: OrderedDict = OrderedDict()
        self.max, self.clock = max_items, clock
        self._lock = threading.Lock()

    def key(self, slug: str, req: dict) -> str:
        return slug + ":" + json.dumps(req, sort_keys=True, default=str)

    def get(self, k: str):
        with self._lock:
            v = self.data.get(k)
            if v and v[0] > self.clock():
                self.data.move_to_end(k)
                return v[1]
            self.data.pop(k, None)
            return None

    def put(self, k: str, value, ttl: int):
        with self._lock:
            self.data[k] = (self.clock() + ttl, value)
            self.data.move_to_end(k)
            while len(self.data) > self.max:
                self.data.popitem(last=False)


class Stats:
    def __init__(self, db):
        self.db = db
        ensure(db)

    def record(self, slug: str, ok: bool, ms: float, cache_hit: bool = False):
        day = datetime.now(UTC).date().isoformat()
        self.db.x("""INSERT INTO api_stats(day,slug,calls,errors,total_ms,cache_hits) VALUES(?,?,1,?,?,?)
                     ON CONFLICT(day,slug) DO UPDATE SET calls=calls+1, errors=errors+excluded.errors,
                     total_ms=total_ms+excluded.total_ms, cache_hits=cache_hits+excluded.cache_hits""",
                  (day, slug, 0 if ok else 1, ms, 1 if cache_hit else 0))

    def summary(self, days: int = 7) -> dict:
        since = (datetime.now(UTC) - timedelta(days=days)).date().isoformat()
        out = {}
        for r in self.db.q("""SELECT slug, SUM(calls) c, SUM(errors) e, SUM(total_ms) ms, SUM(cache_hits) h FROM api_stats
                              WHERE day>=? GROUP BY slug""", (since,)):
            out[r["slug"]] = {"calls_7d": r["c"], "availability_7d": round(1 - (r["e"] or 0) / r["c"], 4) if r["c"] else None,
                              "avg_latency_ms": round((r["ms"] or 0) / r["c"], 1) if r["c"] else None,
                              "cache_hit_rate": round((r["h"] or 0) / r["c"], 3) if r["c"] else None}
        return out


class ApiRunner:
    """Runs a product handler with caching (read-only on-chain products) and stats."""

    def __init__(self, db):
        self.cache, self.stats = Cache(), Stats(db)

    def run(self, slug: str, handler, req: dict) -> dict:
        t0 = time.perf_counter()
        cacheable = slug.startswith(CACHEABLE_PREFIXES)
        k = self.cache.key(slug, req) if cacheable else None
        if k:
            hit = self.cache.get(k)
            if hit is not None:
                self.stats.record(slug, True, (time.perf_counter() - t0) * 1000, cache_hit=True)
                return hit
        try:
            out = handler(req)
            ok = not (isinstance(out, dict) and out.get("retryable"))  # upstream outage counts against availability
        except Exception:
            out, ok = {"ok": False, "error": "internal error", "retryable": True}, False
        self.stats.record(slug, ok, (time.perf_counter() - t0) * 1000)
        if k and ok and isinstance(out, dict) and out.get("ok", True):
            self.cache.put(k, out, CACHE_TTL.get(str(req.get("op")), DEFAULT_TTL))
        return out
