"""SEOData core: DataForSEO v3 wire format, cache, usage ledger.

The wire format matches DataForSEO's so OpenSEO (and anything else written for DataForSEO) works unchanged:
    {"version", "status_code": 20000, "status_message": "Ok.", "time", "cost", "tasks_count", "tasks_error",
     "tasks": [{"id", "status_code", "status_message", "time", "cost", "result_count", "path", "data", "result"}]}
"""
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

VERSION = "0.1.mintmogul"
OK, CREATED, NO_RESULTS, NOT_FOUND, BAD_FIELD, INTERNAL = 20000, 20100, 40501, 40400, 40501, 50000

_lock = threading.Lock()


def data_dir():
    d = Path(os.environ.get("SEODATA_DIR") or Path(os.environ.get("MINTMOGUL_DATA", "/tmp")) / "seodata")
    d.mkdir(parents=True, exist_ok=True)
    return d


class Store:
    """One small SQLite file: response cache, queued tasks, usage ledger, calibration pairs."""

    def __init__(self, path=None):
        self.path = str(path or data_dir() / "seodata.db")
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, t REAL);
                CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, path TEXT, data TEXT, result TEXT, t REAL);
                CREATE TABLE IF NOT EXISTS usage (day TEXT, source TEXT, n INTEGER, usd REAL,
                                                  PRIMARY KEY(day, source));
                CREATE TABLE IF NOT EXISTS calib (keyword TEXT PRIMARY KEY, features TEXT, volume INTEGER, t REAL);
            """)

    def _db(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def get(self, key, ttl):
        with self._db() as db:
            row = db.execute("SELECT v, t FROM cache WHERE k=?", (key,)).fetchone()
        if row and time.time() - row["t"] < ttl:
            return json.loads(row["v"])
        return None

    def put(self, key, value):
        with _lock, self._db() as db:
            db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps(value), time.time()))

    def count(self, source, n=1, usd=0.0):
        day = time.strftime("%Y-%m-%d")
        with _lock, self._db() as db:
            db.execute("""INSERT INTO usage VALUES (?,?,?,?) ON CONFLICT(day, source)
                          DO UPDATE SET n=n+excluded.n, usd=usd+excluded.usd""", (day, source, n, usd))

    def used(self, source, period="day"):
        key = time.strftime("%Y-%m-%d") if period == "day" else time.strftime("%Y-%m")
        with self._db() as db:
            row = db.execute("SELECT SUM(n) n, SUM(usd) usd FROM usage WHERE source=? AND day LIKE ?",
                             (source, key + "%")).fetchone()
        return int(row["n"] or 0), float(row["usd"] or 0.0)

    def usage_today(self):
        with self._db() as db:
            return {r["source"]: {"calls": r["n"], "usd": round(r["usd"], 4)}
                    for r in db.execute("SELECT * FROM usage WHERE day=?", (time.strftime("%Y-%m-%d"),))}

    def save_task(self, task_id, path, data, result):
        with _lock, self._db() as db:
            db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?)",
                       (task_id, path, json.dumps(data), json.dumps(result), time.time()))

    def load_task(self, task_id):
        with self._db() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            return None
        return {"path": row["path"], "data": json.loads(row["data"]), "result": json.loads(row["result"])}

    def calibrate(self, keyword, features, volume):
        with _lock, self._db() as db:
            db.execute("INSERT OR REPLACE INTO calib VALUES (?,?,?,?)",
                       (keyword.lower(), json.dumps(features), int(volume), time.time()))

    def calibration_rows(self, limit=2000):
        with self._db() as db:
            return [(json.loads(r["features"]), r["volume"]) for r in
                    db.execute("SELECT features, volume FROM calib ORDER BY t DESC LIMIT ?", (limit,))]


def cache_key(path, data):
    return hashlib.sha256((path + json.dumps(data, sort_keys=True, default=str)).encode()).hexdigest()


def task(path, data, result, status=OK, message="Ok.", started=None):
    parts = [p for p in path.strip("/").split("/") if p]
    return {"id": time.strftime("%m%d%H%M") + "-" + uuid.uuid4().hex[:20], "status_code": status,
            "status_message": message, "time": f"{time.time() - (started or time.time()):.4f} sec.", "cost": 0,
            "result_count": len(result or []), "path": parts, "data": {"api": parts[1] if len(parts) > 1 else "",
                                                                      "function": parts[-1], **(data or {})},
            "result": result}


def envelope(tasks, started):
    errors = sum(1 for t in tasks if t["status_code"] >= 40000)
    return {"version": VERSION, "status_code": OK, "status_message": "Ok.",
            "time": f"{time.time() - started:.4f} sec.", "cost": 0, "tasks_count": len(tasks),
            "tasks_error": errors, "tasks": tasks}


def error(status, message, started):
    return {"version": VERSION, "status_code": status, "status_message": message,
            "time": f"{time.time() - started:.4f} sec.", "cost": 0, "tasks_count": 0, "tasks_error": 0, "tasks": []}


# Locations and languages: the US first (MintMogul's market), plus the big English markets.
LOCATIONS = [
    {"location_code": 2840, "location_name": "United States", "country_iso_code": "US", "location_type": "Country"},
    {"location_code": 2124, "location_name": "Canada", "country_iso_code": "CA", "location_type": "Country"},
    {"location_code": 2826, "location_name": "United Kingdom", "country_iso_code": "GB", "location_type": "Country"},
    {"location_code": 2036, "location_name": "Australia", "country_iso_code": "AU", "location_type": "Country"},
]
LANGUAGES = [{"language_name": "English", "language_code": "en"}, {"language_name": "Spanish", "language_code": "es"}]
