"""Janitor: keeps the Fly volume small without ever losing information MIDAS still needs.

KEEP-FIRST: nothing is deleted unless it is on the delete list below AND is past its "still needed" point.

Always kept (until the owner deletes them):
  the databases themselves; money (ledger, sales, metrics_daily); every product row and its learning (skills,
  learnings, toolsense money + weights, program brain, scout picks, supplier verifications); subscribers;
  secrets; knowledge / vault / skill files; the 7 newest backups.
  Files of any product that is live, testing, winner, scaling, paused or dormant, or that EVER made a sale or has
  an order/fulfillment (buyers may need a re-download or reprint).

Deleted when no longer needed:
  caches past their expiry          search answers (SEARCH_CACHE_DAYS), AI answers (7 days), *.tmp scratch (1 day),
                                    render scratch (Remotion props, ffmpeg temp) after 2 days
  log-type database rows            old events / chat / rejected ideas / retired ads / posted drafts (db.retain);
                                    tool performance calls older than 90 days (toolsense keeps the learned totals)
  files of dead products            killed / retired with $0 revenue and no orders, untouched for DEAD_DAYS (90):
                                    first the remakeable media (videos, pins, previews), later the whole folder.
                                    The product row and what MIDAS learned from it stay.

Then: VACUUM (databases give freed space back), and a disk check against DATA_BUDGET_MB (default 800 of a 1 GB
volume): over budget -> alert + a tighter pass (caches halved, never the keep list). JANITOR=off turns it off;
JANITOR_DRY_RUN=1 only reports.
"""
import os
import shutil
import sqlite3
import time
from pathlib import Path

from . import config

DAY = 86400
ALIVE = ("live", "testing", "winner", "scaling", "paused", "dormant")
MEDIA = (".mp4", ".mov", ".webm", ".gif")
REMAKEABLE_PREFIX = ("promo_", "pin_", "preview", "mockup")


def _data_root():
    return Path(os.environ.get("MINTMOGUL_DATA") or os.environ.get("MIDAS_DATA") or
                Path(__file__).resolve().parents[2] / "data")


def _size(p):
    p = Path(p)
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


def _flag(name, default):
    return str(config.secret(name, default)).lower() not in ("0", "off", "false", "no")


class Pass:
    def __init__(self, dry):
        self.dry, self.freed, self.deleted, self.kept = dry, 0, [], []

    def rm(self, p, why):
        p = Path(p)
        n = _size(p)
        self.deleted.append({"path": str(p)[-120:], "mb": round(n / 1e6, 2), "why": why})
        self.freed += n
        if self.dry:
            return
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            try:
                p.unlink()
            except FileNotFoundError:
                pass


# ------------------------------------------------------------------------------------------------ what is needed
def needed_builds(db):
    """Build folders that must stay: alive products, anything that sold, anything with an order."""
    keep = set()
    rows = db.q("""SELECT b.dir, p.status, COALESCE(p.revenue,0) rev, p.id pid FROM builds b
                   LEFT JOIN products p ON p.id=b.product_id""")
    sold = {r["product_id"] for r in db.q("SELECT DISTINCT product_id FROM ledger WHERE kind IN ('revenue','sale') "
                                           "AND product_id IS NOT NULL")} if _has(db, "ledger") else set()
    ordered = set()
    if _has(db, "fulfillments"):
        cols = {c["name"] for c in db.q("PRAGMA table_info(fulfillments)")}
        if "product_id" in cols:
            ordered = {r["product_id"] for r in db.q("SELECT DISTINCT product_id FROM fulfillments")}
        elif "build_id" in cols:
            keep |= {r["dir"] for r in db.q("""SELECT b.dir FROM builds b JOIN fulfillments f
                                              ON f.build_id=b.build_id""") if r["dir"]}
    for r in rows:
        if not r["dir"]:
            continue
        if r["pid"] is None or r["status"] in ALIVE or r["rev"] > 0 or r["pid"] in sold or r["pid"] in ordered:
            keep.add(r["dir"])
    return keep


def _has(db, table):
    return bool(db.one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)))


# ------------------------------------------------------------------------------------------------ the passes
def dead_builds(db, ps, now, days):
    """Killed / retired, $0, no orders, untouched for `days`: media first, whole folder at 2x days."""
    keep = needed_builds(db)
    for r in db.q("""SELECT b.dir, p.status, COALESCE(p.updated, p.created, b.ts, 0) touched FROM builds b
                     JOIN products p ON p.id=b.product_id WHERE p.status IN ('killed','retired')"""):
        d = r["dir"]
        if not d or d in keep or not Path(d).is_dir():
            continue
        age = now - float(r["touched"] or now)
        if age > 2 * days * DAY:
            ps.rm(d, f"product {r['status']} {int(age / DAY)}d ago, no sales, no orders")
        elif age > days * DAY:
            for f in Path(d).rglob("*"):
                if f.is_file() and (f.suffix.lower() in MEDIA or f.name.startswith(REMAKEABLE_PREFIX)):
                    ps.rm(f, "remakeable media of a dead product")


def scratch(root, ps, now, budget_tight=False):
    """Temp + render scratch past use. Never touches databases, backups, secrets, knowledge or builds."""
    tmp_age = (0.5 if budget_tight else 1) * DAY
    render_age = (1 if budget_tight else 2) * DAY
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        name, age = f.name, now - f.stat().st_mtime
        if name.endswith((".tmp", ".part", ".reading")) and age > tmp_age:
            ps.rm(f, "temp file")
        elif ("remotion" in f.parts and name in ("props.json", "out.mp4")) and age > render_age:
            ps.rm(f, "render scratch")
        elif name.startswith(("ffmpeg_", "render_tmp")) and age > render_age:
            ps.rm(f, "render scratch")


def caches(root, ps, now, budget_tight=False):
    """AI answer cache rows past 7 days (3.5 when tight). Search cache expires itself in hq.searchpool."""
    for f in root.rglob("tokensaver.db"):
        days = 3.5 if budget_tight else 7
        if ps.dry:
            continue
        try:
            c = sqlite3.connect(str(f), timeout=5)
            n = c.execute("DELETE FROM answers WHERE ts<?", (now - days * DAY,)).rowcount
            c.commit()
            c.execute("VACUUM")
            c.close()
            if n:
                ps.deleted.append({"path": f.name, "mb": 0, "why": f"{n} cached AI answers older than {days}d"})
        except Exception:
            pass


def compact(db, ps):
    if ps.dry:
        return
    db.retain()                                      # old events / chat / rejected ideas / retired ads / posted drafts
    if _has(db, "ts_calls"):
        db.x("DELETE FROM ts_calls WHERE ts<?", (time.time() - 90 * DAY,))
    last = float(db.get_setting("_janitor_vacuum_at", 0) or 0)
    if time.time() - last > 7 * DAY:
        try:
            db.x("VACUUM")
            db.set_setting("_janitor_vacuum_at", time.time())
        except Exception:
            pass


def run(db, root=None, now=None, dry=None):
    """Daily. Returns what it freed and what it found on disk."""
    if not _flag("JANITOR", "on"):
        return {"skipped": "JANITOR=off"}
    now = now or time.time()
    root = Path(root or _data_root())
    dry = _flag("JANITOR_DRY_RUN", "0") if dry is None else dry
    try:
        budget = float(config.secret("DATA_BUDGET_MB", 800)) * 1e6
    except (TypeError, ValueError):
        budget = 800e6
    try:
        dead_days = float(config.secret("DEAD_DAYS", 90))
    except (TypeError, ValueError):
        dead_days = 90.0
    used = _size(root) if root.exists() else 0
    tight = used > budget
    ps = Pass(dry)
    scratch(root, ps, now, tight)
    caches(root, ps, now, tight)
    dead_builds(db, ps, now, dead_days / (2 if tight else 1))
    compact(db, ps)
    after = _size(root) if root.exists() and not dry else used - ps.freed
    out = {"used_mb": round(used / 1e6, 1), "freed_mb": round(ps.freed / 1e6, 1), "after_mb": round(after / 1e6, 1),
           "budget_mb": round(budget / 1e6), "dry_run": dry, "deleted": ps.deleted[:50]}
    db.set_setting("janitor_last", {k: v for k, v in out.items() if k != "deleted"} | {"ts": now,
                                                                                       "items": len(ps.deleted)})
    if after > budget:
        db.alert("warn", "Disk almost full", f"{after / 1e6:.0f} MB of {budget / 1e6:.0f} MB used after cleanup. "
                                             "Everything left is still needed: grow the Fly volume or lower DEAD_DAYS.")
    try:
        from . import toolsense
        toolsense.record(db, "engine", "janitor", True, 0, ps.freed / 1e6, note=f"{len(ps.deleted)} items")
    except Exception:
        pass
    return out


def usage(root=None):
    """MB per top-level folder of the data volume (biggest first)."""
    root = Path(root or _data_root())
    if not root.exists():
        return {}
    sizes = {p.name: round(_size(p) / 1e6, 1) for p in root.iterdir()}
    return dict(sorted(sizes.items(), key=lambda kv: -kv[1]))
