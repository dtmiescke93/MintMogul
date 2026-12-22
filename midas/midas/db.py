"""SQLite persistence layer. Zero dependencies, thread-safe via a lock."""
import json
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(__import__("os").environ.get("MIDAS_DATA") or ROOT / "data") / "midas.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    avenue TEXT NOT NULL,
    niche TEXT,
    source TEXT,
    signal REAL DEFAULT 0,
    score REAL DEFAULT 0,
    est_margin REAL DEFAULT 0,
    est_price REAL DEFAULT 0,
    est_cost REAL DEFAULT 0,
    competition REAL DEFAULT 0.5,
    status TEXT DEFAULT 'discovered',   -- discovered|validating|queued|rejected|launched
    reason TEXT,
    data TEXT DEFAULT '{}',
    created REAL,
    updated REAL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id INTEGER,
    name TEXT NOT NULL,
    avenue TEXT NOT NULL,
    niche TEXT,
    price REAL DEFAULT 0,
    unit_cost REAL DEFAULT 0,
    status TEXT DEFAULT 'testing',      -- testing|winner|scaling|paused|killed
    channel TEXT,
    listing_url TEXT,
    daily_budget REAL DEFAULT 0,
    budget_mode TEXT DEFAULT 'auto',    -- auto|manual
    spend REAL DEFAULT 0,
    revenue REAL DEFAULT 0,
    orders INTEGER DEFAULT 0,
    impressions INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    roas REAL DEFAULT 0,
    data TEXT DEFAULT '{}',
    created REAL,
    updated REAL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    product_id INTEGER,
    kind TEXT,          -- revenue|ad_spend|cogs|fee
    amount REAL,
    simulated INTEGER DEFAULT 1,
    cycle INTEGER DEFAULT 0,
    note TEXT
);
CREATE TABLE IF NOT EXISTS creatives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER,
    parent_id INTEGER,
    generation INTEGER DEFAULT 1,
    impressions INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    orders INTEGER DEFAULT 0,
    spend REAL DEFAULT 0,
    revenue REAL DEFAULT 0,
    platform TEXT,
    angle TEXT,
    headline TEXT,
    body TEXT,
    cta TEXT,
    image_prompt TEXT,
    image_url TEXT,
    video TEXT,
    status TEXT DEFAULT 'draft',   -- draft|live|winner|retired
    ctr REAL DEFAULT 0,
    created REAL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    level TEXT,         -- info|win|warn|error|evolve|heal
    module TEXT,
    message TEXT,
    data TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE,
    purpose TEXT,
    version INTEGER DEFAULT 1,
    status TEXT DEFAULT 'pending',   -- pending|active|failed|rolled_back|awaiting_approval
    origin TEXT DEFAULT 'agent',
    code TEXT,
    test_result TEXT,
    created REAL,
    updated REAL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    session TEXT,
    role TEXT,
    content TEXT
);
CREATE TABLE IF NOT EXISTS learnings (
    dim TEXT,            -- avenue|niche|ptype|price_band|platform|angle
    key TEXT,
    n INTEGER DEFAULT 0,
    wins REAL DEFAULT 0,
    spend REAL DEFAULT 0,
    profit REAL DEFAULT 0,
    updated REAL,
    PRIMARY KEY (dim, key)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    severity TEXT,       -- info|warn|critical
    title TEXT,
    detail TEXT,
    acked INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS content (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    cycle INTEGER,
    product_id INTEGER,
    channel TEXT,
    marketplace TEXT,
    title TEXT,
    body TEXT,
    status TEXT DEFAULT 'ready',   -- simulated|ready|posted|failed|skipped
    url TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    email TEXT UNIQUE,
    source TEXT,
    opted_in INTEGER DEFAULT 1,
    unsubscribed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS builds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    build_id TEXT UNIQUE,
    product_id INTEGER,
    token TEXT,
    kind TEXT,
    title TEXT,
    pages INTEGER,
    dir TEXT,
    status TEXT,
    listing TEXT,
    videos TEXT
);
CREATE TABLE IF NOT EXISTS fulfillments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    order_ref TEXT UNIQUE,
    build_id TEXT,
    job_id TEXT,
    status TEXT,
    cost REAL DEFAULT 0,
    note TEXT
);
CREATE INDEX IF NOT EXISTS ix_content ON content(status, id);
CREATE INDEX IF NOT EXISTS ix_ledger_cycle ON ledger(cycle);
CREATE INDEX IF NOT EXISTS ix_ledger_prod ON ledger(product_id);
CREATE INDEX IF NOT EXISTS ix_opp_status ON opportunities(status, score);
CREATE INDEX IF NOT EXISTS ix_cr_prod ON creatives(product_id, status);
CREATE INDEX IF NOT EXISTS ix_prod_status ON products(status);
CREATE TABLE IF NOT EXISTS metrics_daily (
    day TEXT,
    product_id INTEGER,
    revenue REAL DEFAULT 0,
    spend REAL DEFAULT 0,
    cogs REAL DEFAULT 0,
    orders INTEGER DEFAULT 0,
    PRIMARY KEY (day, product_id)
);
"""


MIGRATIONS = [
    ("creatives", "parent_id", "INTEGER"), ("creatives", "generation", "INTEGER DEFAULT 1"),
    ("creatives", "impressions", "INTEGER DEFAULT 0"), ("creatives", "clicks", "INTEGER DEFAULT 0"),
    ("creatives", "orders", "INTEGER DEFAULT 0"), ("creatives", "spend", "REAL DEFAULT 0"),
    ("creatives", "revenue", "REAL DEFAULT 0"), ("ledger", "cycle", "INTEGER DEFAULT 0"), ("creatives", "video", "TEXT"),
]


def one_at_a_time(fn):
    """For read-change-write of a shared setting (the Needs-you list): threads take turns, so no change is ever lost.
    The first argument is the DB, or something with a .db."""
    import functools

    @functools.wraps(fn)
    def inner(first, *a, **k):
        d = first if hasattr(first, "lock") and hasattr(first, "get_setting") else first.db
        with d.lock:
            return fn(first, *a, **k)
    return inner


def trim_tasks(tasks, keep=500):
    """The Needs-you list, capped: finished ones go first, then the oldest suggestions; never an open order or alert."""
    if len(tasks) <= keep:
        return tasks
    extra = len(tasks) - keep
    for junk in (lambda t: t.get("done"), lambda t: t.get("kind") in ("program", "marketplace_setup", "digital_publish")):
        out = []
        for t in tasks:
            if extra > 0 and junk(t):
                extra -= 1
                continue
            out.append(t)
        tasks = out
    return tasks


class DB:
    def __init__(self, path=DB_PATH, quiet=False):
        self.quiet = quiet
        self.path = str(path)
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            # migrate older databases before the schema creates indexes on new columns
            for table, col, typ in MIGRATIONS:
                try:
                    cols = [r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")]
                    if cols and col not in cols:
                        self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
                except sqlite3.Error:
                    pass
            self.conn.executescript(SCHEMA)
            if str(path) != ":memory:":
                self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.commit()

    def close(self):
        """Close the underlying SQLite connection."""
        with self.lock:
            self.conn.close()

    # ---- generic helpers -------------------------------------------------
    def q(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    def one(self, sql, params=()):
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def x(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur.lastrowid

    def insert(self, table, **fields):
        now = time.time()
        if table in ("opportunities", "products", "skills"):
            fields.setdefault("created", now)
            fields.setdefault("updated", now)
        if table in ("events", "ledger", "chat", "alerts", "content", "subscribers", "builds", "fulfillments"):
            fields.setdefault("ts", now)
        if table == "creatives":
            fields.setdefault("created", now)
        for k, v in list(fields.items()):
            if isinstance(v, (dict, list)):
                fields[k] = json.dumps(v)
        cols = ",".join(fields)
        qs = ",".join("?" for _ in fields)
        return self.x(f"INSERT INTO {table} ({cols}) VALUES ({qs})", tuple(fields.values()))

    def update(self, table, row_id, **fields):
        if table in ("opportunities", "products", "skills"):
            fields["updated"] = time.time()
        if not fields:
            return
        for k, v in list(fields.items()):
            if isinstance(v, (dict, list)):
                fields[k] = json.dumps(v)
        sets = ",".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE {table} SET {sets} WHERE id=?", (*fields.values(), row_id))

    # ---- settings --------------------------------------------------------
    def get_setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return row["value"]

    def set_setting(self, key, value):
        self.x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value)))

    # ---- logging ---------------------------------------------------------
    def log(self, level, module, message, **data):
        self.insert("events", level=level, module=module, message=message, data=data)
        if self.quiet:
            return
        print(f"[{time.strftime('%H:%M:%S')}] {level.upper():6} {module:10} {message}", flush=True)

    def alert(self, severity, title, detail=""):
        # de-duplicate: same open alert within the last hour is not repeated
        if self.one("SELECT id FROM alerts WHERE title=? AND acked=0 AND ts>?", (title, time.time() - 3600)):
            return
        self.insert("alerts", severity=severity, title=title, detail=detail)
        self.log("alert" if severity != "info" else "info", "risk", f"{title} {detail}".strip())

    def retain(self, keep_events=5000, keep_chat=2000):
        """Keep the database small and fast forever."""
        self.x("DELETE FROM events WHERE id <= (SELECT COALESCE(MAX(id),0) FROM events) - ?", (keep_events,))
        self.x("DELETE FROM chat WHERE id <= (SELECT COALESCE(MAX(id),0) FROM chat) - ?", (keep_chat,))
        self.x("DELETE FROM opportunities WHERE status IN ('rejected','expired') AND id <= "
               "(SELECT COALESCE(MAX(id),0) FROM opportunities) - 3000")
        self.x("DELETE FROM creatives WHERE status='retired' AND id <= (SELECT COALESCE(MAX(id),0) FROM creatives) - 4000")
        self.x("DELETE FROM content WHERE status IN ('simulated','posted','skipped') AND id <= "
               "(SELECT COALESCE(MAX(id),0) FROM content) - 3000")

    # ---- money -----------------------------------------------------------
    def book(self, product_id, kind, amount, simulated=True, note="", cycle=0):
        if not amount:
            return
        self.insert("ledger", product_id=product_id, kind=kind, amount=round(amount, 2),
                    simulated=1 if simulated else 0, note=note, cycle=cycle)
        day = time.strftime("%Y-%m-%d")
        col = {"revenue": "revenue", "ad_spend": "spend", "cogs": "cogs", "fee": "cogs"}.get(kind)
        if col:
            self.x(f"""INSERT INTO metrics_daily(day,product_id,{col}) VALUES(?,?,?)
                       ON CONFLICT(day,product_id) DO UPDATE SET {col}={col}+excluded.{col}""",
                   (day, product_id, amount))


_db = None


def get_db():
    global _db
    if _db is None:
        _db = DB()
    return _db
