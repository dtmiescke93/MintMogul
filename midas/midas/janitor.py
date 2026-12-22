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

Measure + regulate (daily):
  categorize   every byte goes in one bucket: databases, backups, builds_needed, builds_dead, caches, scratch, other
  growth       MB/day per bucket (least squares over 14 days of daily snapshots, kept 180 days)
  plan         days until DATA_BUDGET_MB (default 800) is reached -> pressure level 0 calm / 1 watch / 2 tight /
               3 urgent. Higher levels shorten the "still needed" windows of the deletable buckets only (caches,
               scratch, dead products), and the fastest-growing deletable bucket is squeezed twice as hard.
               Never the keep list.
  alerts       only when the space left is NEEDED data (live/sold products, databases): it says how many days are left
               so the volume can be grown in time - cleaning can't fix that.
Then: VACUUM weekly. JANITOR=off turns it off; JANITOR_DRY_RUN=1 only reports.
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


def scratch(root, ps, now, factor=1.0):
    """Temp + render scratch past use. Never touches databases, backups, secrets, knowledge or builds."""
    tmp_age = max(0.1, factor) * DAY
    render_age = max(0.25, 2 * factor) * DAY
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


def _search_cache(root, ps, now, factor):
    import json
    for f in root.rglob("cache.json"):
        if "searchpool" not in f.parts or ps.dry:
            continue
        try:
            days = float(config.secret("SEARCH_CACHE_DAYS", 14)) * factor
            c = json.loads(f.read_text())
            keep = {k: v for k, v in c.items() if v.get("t", 0) > now - days * DAY}
            if len(keep) < len(c):
                before = f.stat().st_size
                tmp = f.with_suffix(".janitor")
                tmp.write_text(json.dumps(keep))
                tmp.replace(f)
                ps.freed += max(0, before - f.stat().st_size)
                ps.deleted.append({"path": "searchpool/cache.json", "mb": round((before - f.stat().st_size) / 1e6, 2),
                                   "why": f"{len(c) - len(keep)} search answers older than {days:g}d"})
        except Exception:
            pass


def caches(root, ps, now, factor=1.0):
    """AI answer cache rows past 7 days x factor. Search answers past SEARCH_CACHE_DAYS x factor."""
    _search_cache(root, ps, now, factor)
    for f in root.rglob("tokensaver.db"):
        days = round(7 * factor, 2)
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


# ------------------------------------------------------------------------------------------------ measure + regulate
CATS = ("databases", "backups", "builds_needed", "builds_dead", "caches", "scratch", "other")
DELETABLE = ("builds_dead", "caches", "scratch")          # the only categories the janitor can shrink


def categorize(db, root):
    """Bytes per category: what is needed vs what could go."""
    root = Path(root)
    out = dict.fromkeys(CATS, 0)
    if not root.exists():
        return out
    needed = {str(Path(d)) for d in needed_builds(db)}
    builds = {str(Path(r["dir"])) for r in db.q("SELECT dir FROM builds WHERE dir IS NOT NULL")}
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        n = f.stat().st_size
        parts, name = f.parts, f.name
        b = next((d for d in builds if str(f).startswith(d + os.sep)), None)
        if b:
            out["builds_needed" if b in needed else "builds_dead"] += n
        elif "backups" in parts:
            out["backups"] += n
        elif name in ("tokensaver.db", "cache.json") or "cache" in parts:
            out["caches"] += n
        elif name.endswith((".tmp", ".part", ".reading")) or "remotion" in parts or name.startswith(("ffmpeg_", "render_tmp")):
            out["scratch"] += n
        elif name.endswith((".db", ".db-wal", ".sqlite")):
            out["databases"] += n
        else:
            out["other"] += n
    return out


def _ensure(db):
    db.x("CREATE TABLE IF NOT EXISTS janitor_usage (ts REAL, category TEXT, bytes REAL)")


def record_usage(db, cats, now):
    _ensure(db)
    for k, v in cats.items():
        db.x("INSERT INTO janitor_usage(ts,category,bytes) VALUES(?,?,?)", (now, k, v))
    db.x("DELETE FROM janitor_usage WHERE ts<?", (now - 180 * DAY,))


def growth(db, now, days=14):
    """Bytes per day per category (least-squares slope over the last `days`), plus 'total'."""
    _ensure(db)
    rows = db.q("SELECT ts, category, bytes FROM janitor_usage WHERE ts>? ORDER BY ts", (now - days * DAY,))
    series = {}
    for r in rows:
        series.setdefault(r["category"], []).append((r["ts"] / DAY, r["bytes"]))
    tot = {}
    for r in rows:
        tot[r["ts"]] = tot.get(r["ts"], 0) + r["bytes"]
    series["total"] = [(t / DAY, b) for t, b in sorted(tot.items())]
    out = {}
    for k, pts in series.items():
        if len(pts) < 2 or pts[-1][0] - pts[0][0] < 0.5:
            out[k] = 0.0
            continue
        mx = sum(x for x, _ in pts) / len(pts)
        my = sum(y for _, y in pts) / len(pts)
        den = sum((x - mx) ** 2 for x, _ in pts)
        out[k] = sum((x - mx) * (y - my) for x, y in pts) / den if den else 0.0
    return out


def plan(used, budget, rates, cats):
    """Pressure level from days until the volume is full, and how hard to shrink each deletable category.
    0 calm (90+ days, or not growing), 1 watch (30-90), 2 tight (10-30), 3 urgent (under 10, or over budget)."""
    rate = rates.get("total", 0.0)
    days_left = (budget - used) / rate if rate > 0 else float("inf")
    if used >= budget or days_left < 10:
        level = 3
    elif days_left < 30:
        level = 2
    elif days_left < 90:
        level = 1
    else:
        level = 0
    base = {0: 1.0, 1: 0.75, 2: 0.5, 3: 0.25}[level]
    # the fastest-growing deletable category gets squeezed hardest; calm days leave everything at defaults
    grow = {k: max(0.0, rates.get(k, 0.0)) for k in DELETABLE}
    top = max(grow, key=grow.get) if any(grow.values()) else None
    factors = {k: (base * (0.5 if k == top and level else 1.0)) for k in DELETABLE}
    needed_rate = max(0.0, rates.get("builds_needed", 0.0)) + max(0.0, rates.get("databases", 0.0))
    return {"level": level, "days_left": None if days_left == float("inf") else round(days_left, 1),
            "factors": factors, "fastest_deletable": top,
            "needed_growth_mb_day": round(needed_rate / 1e6, 2),
            "why": ("calm" if level == 0 else
                    f"full in ~{days_left:.0f} days" if days_left != float("inf") else "over budget")}


def run(db, root=None, now=None, dry=None):
    """Daily: measure, forecast, then clean only as hard as the forecast needs. Returns the report."""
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
    cats = categorize(db, root)
    used = sum(cats.values())
    if not dry:
        record_usage(db, cats, now)
    rates = growth(db, now)
    pl = plan(used, budget, rates, cats)
    f = pl["factors"]
    ps = Pass(dry)
    scratch(root, ps, now, f["scratch"])
    caches(root, ps, now, f["caches"])
    dead_builds(db, ps, now, dead_days * f["builds_dead"])
    compact(db, ps)
    after = sum(categorize(db, root).values()) if root.exists() and not dry else used - ps.freed
    out = {"used_mb": round(used / 1e6, 1), "freed_mb": round(ps.freed / 1e6, 1), "after_mb": round(after / 1e6, 1),
           "budget_mb": round(budget / 1e6), "dry_run": dry,
           "by_category_mb": {k: round(v / 1e6, 1) for k, v in cats.items()},
           "growth_mb_per_day": {k: round(v / 1e6, 2) for k, v in rates.items()},
           "pressure": pl, "deleted": ps.deleted[:50]}
    db.set_setting("janitor_last", {k: v for k, v in out.items() if k != "deleted"} | {"ts": now,
                                                                                       "items": len(ps.deleted)})
    # what to tell the owner: only when the space that is left is still needed
    needed_mb_day = pl["needed_growth_mb_day"]
    if after > budget:
        db.alert("warn", "Disk almost full", f"{after / 1e6:.0f} MB of {budget / 1e6:.0f} MB used after cleanup. "
                                             "Everything left is still needed: grow the Fly volume.")
    elif needed_mb_day > 0 and (budget - after) / (needed_mb_day * 1e6) < 30:
        db.alert("warn", "Disk will fill with needed data",
                 f"Needed data grows {needed_mb_day:.1f} MB/day; about {(budget - after) / (needed_mb_day * 1e6):.0f} "
                 "days left. Cleaning can't help: grow the Fly volume before then.")
    try:
        from . import toolsense
        toolsense.record(db, "engine", "janitor", True, 0, ps.freed / 1e6, variant=f"level{pl['level']}",
                         note=f"{len(ps.deleted)} items")
    except Exception:
        pass
    return out


def forecast(db, root=None, now=None):
    """Read-only: where space goes, how fast, days until full, and what the janitor would squeeze next."""
    now = now or time.time()
    root = Path(root or _data_root())
    try:
        budget = float(config.secret("DATA_BUDGET_MB", 800)) * 1e6
    except (TypeError, ValueError):
        budget = 800e6
    cats = categorize(db, root)
    rates = growth(db, now)
    return {"by_category_mb": {k: round(v / 1e6, 1) for k, v in cats.items()},
            "growth_mb_per_day": {k: round(v / 1e6, 2) for k, v in rates.items()},
            "pressure": plan(sum(cats.values()), budget, rates, cats)}


def usage(root=None):
    """MB per top-level folder of the data volume (biggest first)."""
    root = Path(root or _data_root())
    if not root.exists():
        return {}
    sizes = {p.name: round(_size(p) / 1e6, 1) for p in root.iterdir()}
    return dict(sorted(sizes.items(), key=lambda kv: -kv[1]))
