"""Janitor crew: cleans up what the rest of MintMogul is finished with, so it keeps fitting in a small server.

Runs every cycle (CEO step `janitor`, last). Four specialists:
  * RowSweeper     deletes expired working data: old discovery signals and duplicates, old run records,
                   stats/trial/routing rows past their window.
  * PackageSweeper deletes package files of rejected or superseded product versions (keeps the newest 2
                   validated versions of each product) and generated sources no live product uses.
  * TempSweeper    deletes stale temporary files in the data directory.
  * Compactor      reclaims SQLite space (VACUUM when worthwhile, at most daily) and frees Python memory.

Never touched, whatever their age: money and proof (ledger, orders, payments, deliveries, refunds, statements,
referrals, affiliate commissions), the audit log, approvals, spend, partners, API keys, product rows, and any
package file a delivery or order points to. Retention windows are policy knobs (`janitor_*` under [limits]).
"""
from __future__ import annotations

import gc
import os
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .db import now

DEFAULTS = {"signals_days": 30, "duplicate_signals_days": 7, "runs_days": 60, "runs_keep": 500,
            "stats_days": 120, "free_trials_days": 30, "routed_days": 14, "social_actions_days": 90,
            "venture_events_days": 180, "keep_validated_versions": 2, "temp_hours": 24}
PROTECTED = {"ledger", "orders", "payments", "deliveries", "refunds", "statements", "referrals",
             "affiliate_commissions", "audit_log", "approvals", "spend", "partners", "api_keys", "products"}


def _cut(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


def _day(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).date().isoformat()


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def sweep_slug_packages(db, data_dir, slug: str, keep_n: int = DEFAULTS["keep_validated_versions"]) -> dict:
    """Delete package files of one product's old versions: never the newest `keep_n` validated versions, never a
    version any order or delivery points to, and only files inside the data directory."""
    data = Path(data_dir).resolve()
    referenced = {r[0] for r in db.q("SELECT DISTINCT product_id FROM orders UNION SELECT DISTINCT product_id FROM deliveries")}
    rows = db.q("SELECT id, status, package_path FROM products WHERE slug=? ORDER BY id DESC", (slug,))
    validated = [r["id"] for r in rows if r["status"] == "validated"][:keep_n]
    freed = files = 0
    for r in rows:
        # Keep draft/pending-review/building packages intact: they may be waiting for owner review.
        # Only remove explicitly rejected/superseded/archived packages, or old validated versions.
        if r["status"] not in ("validated", "rejected", "superseded", "archived"):
            continue
        if (r["status"] == "validated" and r["id"] in validated) or r["id"] in referenced or not r["package_path"]:
            continue
        p = Path(r["package_path"])
        try:
            if p.exists() and data in p.resolve().parents:
                freed += p.stat().st_size
                p.unlink()
                files += 1
                for extra in ("manifest.json", "validation.json"):
                    (p.parent / extra).unlink(missing_ok=True)
                if p.parent.exists() and not any(p.parent.iterdir()):
                    p.parent.rmdir()
        except OSError:
            continue
        db.x("UPDATE products SET package_path=NULL WHERE id=?", (r["id"],))
    return {"files": files, "bytes": freed}


class Janitor:
    role = "ceo"

    def __init__(self, co):
        self.co, self.db = co, co.db
        cfg = dict(DEFAULTS)
        cfg.update({k: co.policy.limits[f"janitor_{k}"] for k in DEFAULTS if f"janitor_{k}" in co.policy.limits})
        self.cfg = cfg
        self.data = Path(co.settings.data_dir)

    def _tables(self) -> set[str]:
        return {r[0] for r in self.db.q("SELECT name FROM sqlite_master WHERE type='table'")}

    def _delete(self, table: str, where: str, args=()) -> int:
        if table in PROTECTED:  # hard stop: money, proof and audit data are never swept
            raise PermissionError(f"janitor may not sweep protected table {table}")
        if table not in self._tables():
            return 0
        sql = f"DELETE FROM {table} WHERE {where}"  # noqa: S608  # nosec B608 - table/where are fixed literals here
        return self.db.conn.execute(sql, args).rowcount

    # ---------------- specialists ----------------
    def sweep_rows(self) -> dict:
        c = self.cfg
        out = {
            "signals": self._delete("signals", "fetched_at < ?", (_cut(c["signals_days"]),)),
            "duplicate_signals": self._delete("signals", "duplicate_of IS NOT NULL AND fetched_at < ?",
                                              (_cut(c["duplicate_signals_days"]),)),
            "runs": self._delete("runs", "started_at < ? AND id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT ?)",
                                 (_cut(c["runs_days"]), int(c["runs_keep"]))),
            "api_stats": self._delete("api_stats", "day < ?", (_day(c["stats_days"]),)),
            "market_calls": self._delete("market_calls", "day < ?", (_day(c["stats_days"]),)),
            "free_trials": self._delete("free_trials", "day < ?", (_day(c["free_trials_days"]),)),
            "routed": self._delete("routed", "day < ?", (_day(c["routed_days"]),)),
            "social_actions": self._delete("social_actions", "ts < ?", (_cut(c["social_actions_days"]),)),
            "venture_events": self._delete("venture_events", "ts < ?", (_cut(c["venture_events_days"]),)),
        }
        self.db.conn.commit()
        return out

    def sweep_packages(self) -> dict:
        freed = files = 0
        for slug_row in self.db.q("SELECT DISTINCT slug FROM products"):
            r = sweep_slug_packages(self.db, self.data, slug_row["slug"], int(self.cfg["keep_validated_versions"]))
            freed, files = freed + r["bytes"], files + r["files"]
        gen = self.data / "generated"
        # A generated folder may hold a draft or pending owner-review product. Protect every
        # non-terminal product; only stale folders with no active product record are disposable.
        live = {r[0] for r in self.db.q(
            "SELECT DISTINCT slug FROM products WHERE status NOT IN ('rejected','archived')"
        )}
        dirs = 0
        if gen.exists():
            for d in gen.iterdir():
                if d.is_dir() and d.name not in live and time.time() - d.stat().st_mtime > 3 * 86400:
                    freed += _size(d)
                    shutil.rmtree(d, ignore_errors=True)
                    dirs += 1
        return {"package_files": files, "generated_dirs": dirs, "bytes": freed}

    def sweep_temp(self) -> dict:
        cutoff, n, freed = time.time() - float(self.cfg["temp_hours"]) * 3600, 0, 0
        if not self.data.exists():
            return {"files": 0, "bytes": 0}
        for p in self.data.rglob("*"):
            if p.is_file() and (p.suffix in (".tmp", ".part") or p.name.startswith("tmp")) and p.stat().st_mtime < cutoff:
                try:
                    freed += p.stat().st_size
                    p.unlink()
                    n += 1
                except OSError:
                    continue
        return {"files": n, "bytes": freed}

    def compact(self) -> dict:
        db = self.db
        db.conn.execute("CREATE TABLE IF NOT EXISTS janitor_state (key TEXT PRIMARY KEY, value TEXT)")
        page = db.conn.execute("PRAGMA page_size").fetchone()[0]
        free_pages = db.conn.execute("PRAGMA freelist_count").fetchone()[0]
        total = db.conn.execute("PRAGMA page_count").fetchone()[0] or 1
        last = db.one("SELECT value FROM janitor_state WHERE key='last_vacuum'")
        due = not last or datetime.fromisoformat(last[0]) < datetime.now(UTC) - timedelta(days=1)
        vacuumed = 0
        if due and free_pages / total > 0.2 and free_pages * page > 1_000_000:
            db.conn.commit()
            db.conn.execute("VACUUM")
            vacuumed = free_pages * page
            db.x("INSERT INTO janitor_state(key,value) VALUES('last_vacuum',?) ON CONFLICT(key) DO UPDATE "
                 "SET value=excluded.value", (now(),))
        db.conn.execute("PRAGMA optimize")
        collected = gc.collect()
        rss = None
        try:
            import resource
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024  # MB on Linux
        except (ImportError, ValueError):
            pass
        return {"vacuum_bytes": vacuumed, "free_pages": free_pages, "gc_objects": collected, "peak_rss_mb": rss,
                "db_mb": round(os.path.getsize(self.co.settings.db_path) / 1e6, 2)
                if os.path.exists(self.co.settings.db_path) else None}

    # ---------------- the three janitors (each on its own fast schedule in the runtime) ----------------
    def quick(self) -> dict:
        """Janitor 1, every 5 minutes: stale temp files, then free Python memory. Light and instant."""
        t = self.sweep_temp()
        gc.collect()
        return {"temp": t}

    def rows(self) -> dict:
        """Janitor 2, every 15 minutes: expired working rows (signals, runs, stats, trials, routing)."""
        return self.sweep_rows()

    def deep(self) -> dict:
        """Janitor 3, every hour: old package files, unused generated code, database compaction."""
        return {"packages": self.sweep_packages(), "compact": self.compact()}

    def run(self) -> dict:
        out = {"rows": self.sweep_rows(), "packages": self.sweep_packages(), "temp": self.sweep_temp()}
        out["compact"] = self.compact()
        out["freed_mb"] = round((out["packages"]["bytes"] + out["temp"]["bytes"] + out["compact"]["vacuum_bytes"]) / 1e6, 3)
        return out
