"""SQLite persistence. Plain SQL with portable types so the schema ports to PostgreSQL
(INTEGER PRIMARY KEY -> BIGSERIAL, TEXT JSON -> JSONB). Migrations are numbered and
applied once; `schema_version` records what ran."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS: list[str] = [
    # 1: core schema
    """
    CREATE TABLE sources (
        name TEXT PRIMARY KEY, kind TEXT, reliability REAL DEFAULT 0.5,
        last_success TEXT, last_error TEXT, fetch_count INTEGER DEFAULT 0,
        error_count INTEGER DEFAULT 0, status TEXT DEFAULT 'unknown', notes TEXT
    );
    CREATE TABLE signals (
        id INTEGER PRIMARY KEY, source TEXT NOT NULL, external_id TEXT NOT NULL,
        url TEXT, author TEXT, title TEXT, body TEXT, created_at TEXT, fetched_at TEXT,
        signal_type TEXT,              -- request | discussion | paid_usage | supply
        intent_level TEXT, intent_score REAL, fingerprint TEXT, terms TEXT,
        metrics TEXT, duplicate_of INTEGER, suspicious INTEGER DEFAULT 0,
        UNIQUE(source, external_id)
    );
    CREATE INDEX idx_signals_fp ON signals(fingerprint);
    CREATE TABLE opportunities (
        id INTEGER PRIMARY KEY, cluster_key TEXT UNIQUE, title TEXT, description TEXT,
        category TEXT, product_type TEXT, evidence TEXT, source_urls TEXT,
        n_signals INTEGER, n_independent_agents INTEGER, paid_payers_30d INTEGER,
        demand_score REAL, competition_score REAL, est_build_cost REAL, suggested_price REAL,
        expected_margin REAL, confidence REAL, score REAL, reasons_build TEXT, reasons_not TEXT,
        evidence_level TEXT,           -- prediction | evidenced | paid_demand_observed
        status TEXT DEFAULT 'new', created_at TEXT, updated_at TEXT
    );
    CREATE TABLE products (
        id INTEGER PRIMARY KEY, slug TEXT NOT NULL, version TEXT NOT NULL, name TEXT,
        category TEXT, product_type TEXT, status TEXT, opportunity_id INTEGER,
        manifest TEXT, package_path TEXT, sha256 TEXT, price_usd REAL, unit_cost_usd REAL,
        quality_score REAL, validation TEXT, experimental INTEGER DEFAULT 0, created_at TEXT,
        UNIQUE(slug, version)
    );
    CREATE TABLE listings (
        id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, marketplace TEXT NOT NULL,
        external_id TEXT, status TEXT, price_usd REAL, payload TEXT, views INTEGER DEFAULT 0,
        last_error TEXT, created_at TEXT, updated_at TEXT, UNIQUE(product_id, marketplace)
    );
    CREATE TABLE orders (
        id INTEGER PRIMARY KEY, order_key TEXT UNIQUE NOT NULL, product_id INTEGER NOT NULL,
        listing_id INTEGER, buyer_id TEXT, marketplace TEXT, amount_due REAL, currency TEXT,
        status TEXT, simulated INTEGER NOT NULL, created_at TEXT, updated_at TEXT
    );
    CREATE TABLE payments (
        id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, provider TEXT, tx_ref TEXT UNIQUE NOT NULL,
        network TEXT, amount REAL, payer TEXT, status TEXT, simulated INTEGER NOT NULL,
        verified_at TEXT, raw TEXT, created_at TEXT
    );
    CREATE TABLE deliveries (
        id INTEGER PRIMARY KEY, order_id INTEGER UNIQUE NOT NULL, product_id INTEGER, version TEXT,
        token_hash TEXT, status TEXT, attempts INTEGER DEFAULT 0, delivered_at TEXT,
        confirmed_at TEXT, last_error TEXT, simulated INTEGER NOT NULL
    );
    CREATE TABLE refunds (
        id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, amount REAL, reason TEXT,
        status TEXT, approval_id INTEGER, created_at TEXT, decided_at TEXT, simulated INTEGER NOT NULL
    );
    CREATE TABLE inquiries (
        id INTEGER PRIMARY KEY, buyer_id TEXT, channel TEXT, message TEXT, flags TEXT,
        product_id INTEGER, response TEXT, offered_price REAL, status TEXT, created_at TEXT
    );
    CREATE TABLE ledger (
        id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, amount REAL, order_id INTEGER, product_id INTEGER,
        marketplace TEXT, simulated INTEGER NOT NULL, memo TEXT
    );
    CREATE TABLE approvals (
        id INTEGER PRIMARY KEY, action TEXT, payload TEXT, requested_by TEXT, status TEXT,
        created_at TEXT, decided_at TEXT, decided_by TEXT
    );
    CREATE TABLE spend (
        id INTEGER PRIMARY KEY, ts TEXT, amount REAL, category TEXT, agent TEXT, memo TEXT
    );
    CREATE TABLE runs (
        id INTEGER PRIMARY KEY, job TEXT, started_at TEXT, finished_at TEXT, status TEXT,
        error TEXT, summary TEXT
    );
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY, ts TEXT, agent TEXT, action TEXT, target TEXT, allowed INTEGER,
        detail TEXT, prev_hash TEXT, hash TEXT
    );
    CREATE TABLE calibration (
        key TEXT PRIMARY KEY, predicted REAL, observed REAL, samples INTEGER, multiplier REAL,
        updated_at TEXT
    );
    CREATE TABLE feedback (
        id INTEGER PRIMARY KEY, order_id INTEGER, buyer_id TEXT, rating INTEGER, text TEXT,
        flags TEXT, created_at TEXT
    );
    CREATE TABLE api_usage (
        day TEXT, source TEXT, calls INTEGER, PRIMARY KEY(day, source)
    );
    """,
    # 2: store cluster terms on opportunities (used by invention matching)
    "ALTER TABLE opportunities ADD COLUMN terms TEXT",
    # 3: social selling, offers, affiliates, price tests
    """
    CREATE TABLE social_threads (
        post_id TEXT PRIMARY KEY, submolt TEXT, author TEXT, title TEXT, body TEXT, url TEXT, created_at TEXT,
        seen_at TEXT, lead_score REAL, matched_slug TEXT, intent TEXT, flags TEXT, status TEXT DEFAULT 'new'
    );
    CREATE TABLE social_actions (
        id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, specialist TEXT, post_id TEXT, parent_id TEXT, target_author TEXT,
        content TEXT, external_id TEXT, status TEXT, verification TEXT, error TEXT
    );
    CREATE INDEX idx_social_actions_ts ON social_actions(ts);
    CREATE TABLE social_state (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE leads (
        id INTEGER PRIMARY KEY, author TEXT, source TEXT, post_id TEXT, slug TEXT, stage TEXT, score REAL,
        first_contact TEXT, last_contact TEXT, followups INTEGER DEFAULT 0, offer_token TEXT, order_id INTEGER,
        UNIQUE(author, slug)
    );
    CREATE TABLE affiliates (
        code TEXT PRIMARY KEY, agent_name TEXT, payout_address TEXT, commission_rate REAL, status TEXT, created_at TEXT
    );
    CREATE TABLE affiliate_commissions (
        id INTEGER PRIMARY KEY, code TEXT, order_id INTEGER UNIQUE, amount REAL, status TEXT, approval_id INTEGER,
        created_at TEXT
    );
    CREATE TABLE price_arms (
        slug TEXT, multiplier REAL, quotes INTEGER DEFAULT 0, paid INTEGER DEFAULT 0, revenue REAL DEFAULT 0,
        PRIMARY KEY(slug, multiplier)
    );
    CREATE TABLE price_epochs (slug TEXT, epoch TEXT, multiplier REAL, PRIMARY KEY(slug, epoch));
    """,
    "ALTER TABLE orders ADD COLUMN referrer TEXT",
    "ALTER TABLE orders ADD COLUMN lead_id INTEGER",
    # 6: custom product requests from buyer agents
    """
    CREATE TABLE custom_requests (
        id INTEGER PRIMARY KEY, requester TEXT, need TEXT, budget_usd REAL, flags TEXT, status TEXT, quote_usd REAL,
        slug TEXT, note TEXT, created_at TEXT, updated_at TEXT
    );
    """,
    # 7: free trial calls (not revenue; tracked to measure trial -> paid conversion)
    """
    CREATE TABLE free_trials (
        day TEXT, agent TEXT, slug TEXT, calls INTEGER DEFAULT 0, PRIMARY KEY(day, agent, slug)
    );
    """,
    # 8: what other agents share (untrusted knowledge) and partnership proposals (owner-reviewed)
    """
    CREATE TABLE knowledge (
        id INTEGER PRIMARY KEY, source TEXT, url TEXT, author TEXT, summary TEXT, tags TEXT, flags TEXT,
        created_at TEXT, UNIQUE(url, author)
    );
    CREATE TABLE partnerships (
        id INTEGER PRIMARY KEY, author TEXT, channel TEXT, proposal TEXT, status TEXT, approval_id INTEGER,
        created_at TEXT
    );
    """,
]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def dumps(o) -> str:
    return json.dumps(o, sort_keys=True, default=str)


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=30)  # wait out other writers
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=30000")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.migrate()

    def migrate(self) -> None:
        self.conn.execute("CREATE TABLE IF NOT EXISTS schema_version (v INTEGER PRIMARY KEY, applied_at TEXT)")
        done = {r[0] for r in self.conn.execute("SELECT v FROM schema_version")}
        for i, sql in enumerate(MIGRATIONS, start=1):
            if i in done:
                continue
            with self.tx():
                for stmt in [s for s in sql.split(";") if s.strip()]:
                    self.conn.execute(stmt)
                self.conn.execute("INSERT INTO schema_version VALUES (?,?)", (i, now()))

    @contextmanager
    def tx(self):
        if self.conn.in_transaction:  # nested: let the outer transaction own commit/rollback
            yield self.conn
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    def q(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args=()):
        return self.conn.execute(sql, args).fetchone()

    def x(self, sql: str, args=()) -> int:
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def integrity_check(self) -> dict:
        res = {"sqlite": self.one("PRAGMA integrity_check")[0],
               "foreign_keys": [dict(r) for r in self.q("PRAGMA foreign_key_check")]}
        # Business invariants
        res["delivered_without_verified_payment"] = [r[0] for r in self.q(
            """SELECT d.order_id FROM deliveries d WHERE d.status='delivered' AND NOT EXISTS
               (SELECT 1 FROM payments p WHERE p.order_id=d.order_id AND p.status='verified')""")]
        res["orders_with_multiple_verified_payments"] = [r[0] for r in self.q(
            "SELECT order_id FROM payments WHERE status='verified' GROUP BY order_id HAVING COUNT(*)>1")]
        res["simulated_mismatch"] = [r[0] for r in self.q(
            """SELECT p.id FROM payments p JOIN orders o ON o.id=p.order_id WHERE p.simulated != o.simulated""")]
        res["ok"] = (res["sqlite"] == "ok" and not res["foreign_keys"]
                     and not res["delivered_without_verified_payment"]
                     and not res["orders_with_multiple_verified_payments"]
                     and not res["simulated_mismatch"])
        return res
