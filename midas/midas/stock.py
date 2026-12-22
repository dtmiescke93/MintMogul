"""Stock: never sell what a distributor can't ship (owner 2026-12-12).

One source of truth for every item we sell (rs-<UPC> on Walmart, eBay, Amazon):

  supplier stock   each distributor's feed, re-read every 15 minutes. A feed that fails keeps its last numbers for up
                   to FEED_STALE; after that its items count as 0 and the owner is told. An item a distributor drops
                   from its feed goes to 0 for that distributor. Paused or removed distributors count as 0.
  reserved         units already sold that the distributor's feed can't know about yet: orders taken but not placed,
                   and orders placed after the feed was read.
  sellable         the best distributor's stock minus what's reserved. Below MIN_STOCK -> 0 everywhere.
  per store        sellable minus a BUFFER, split between the stores the item is on so the stores together can never
                   sell more than that (each store at most MAX_OFFER_QTY). Example: 12 sellable, 3 stores -> 3/3/3.
  pushed           only what changed, lowering before raising, every run; a failed update is retried next run.
  checked          every hour each store's real count is read back; anything showing more than we set is fixed.

Runs after every order intake (5 min) and after every feed refresh (15 min).
"""
import time

from .db import one_at_a_time, trim_tasks

FEED_STALE = 3 * 3600          # a feed not read successfully for this long -> its items count as 0
REFRESH = 15 * 60              # how often each distributor's feed is re-read
WATCH_REFRESH = 5 * 60         # ...this often when one of our items is sold out or low there
HOT_CAP = 50                   # a fast seller may show up to this many per store (2 days of its sales)
CHECK_EVERY = 3600             # each store's real counts are read back this often
MAX_PUSH = 1000                # store updates per run (lowering always goes first)
STORE_ORDER = ("walmart", "amazon", "ebay")   # who gets the odd unit when stock is split

SCHEMA = """
CREATE TABLE IF NOT EXISTS store_qty (
    upc TEXT, channel TEXT, qty INTEGER, pushed REAL, seen INTEGER, seen_ts REAL, err TEXT,
    PRIMARY KEY (upc, channel)
);
CREATE TABLE IF NOT EXISTS stock_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, upc TEXT, kind TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS stock_events_ts ON stock_events(ts);
CREATE INDEX IF NOT EXISTS orders_upc ON orders(upc, status);
"""


def ensure(db):
    from . import fulfill
    fulfill.ensure(db)
    if not getattr(db, "_stock_ready", False):
        for stmt in SCHEMA.strip().split(";"):
            if stmt.strip():
                db.x(stmt)
        db._stock_ready = True


def _event(db, upc, kind, detail):
    db.x("INSERT INTO stock_events(ts, upc, kind, detail) VALUES (?,?,?,?)", (time.time(), str(upc), kind, str(detail)[:300]))


def _rules():
    from . import restock
    return restock.MIN_STOCK, restock.BUFFER, restock.MAX_OFFER_QTY


def _suppliers(db):
    return {s["name"]: s for s in (db.get_setting("suppliers") or [])}


# ------------------------------------------------------------------ 1. supplier feeds
def watched(db):
    """Items we list that are sold out or low at a distributor: {supplier: {upc}}. Their feeds are re-read every
    5 minutes so a refill is caught right away."""
    min_stock = _rules()[0]
    ours = {str(t["upc"]) for t in (db.get_setting("restock_targets") or []) if _channels(t)}
    out = {}
    for r in db.q("SELECT upc, supplier, stock FROM supplier_stock WHERE stock<?", (min_stock * 2,)):
        if r["upc"] in ours:
            out.setdefault(r["supplier"], set()).add(r["upc"])
    return out


def refresh(db, feeds=None, loader=None, due_only=False):
    """Read every distributor's feed. feeds={name: items} skips the download (tests, restock.sync).
    due_only: skip feeds read recently (every 15 min; every 5 if one of our items is sold out or low there).
    A refill (an item of ours going from under the minimum back above it) is pushed to every store at once.
    -> {supplier: {"ok": bool, "items": n, "err": str}}"""
    from . import fulfill, restock
    ensure(db)
    sups = _suppliers(db)
    health = db.get_setting("_feed_health") or {}
    now, out = time.time(), {}
    watch = watched(db)
    ours = {str(t["upc"]): t for t in (db.get_setting("restock_targets") or []) if _channels(t)}
    min_stock = _rules()[0]
    refilled = []
    for name, sup in sups.items():
        if sup.get("paused"):
            continue
        if due_only and feeds is None:
            every = WATCH_REFRESH if watch.get(name) else REFRESH
            if now - ((health.get(name) or {}).get("try_ts") or 0) < every - 30:
                continue
            health.setdefault(name, {"ok_ts": 0, "items": 0})["try_ts"] = now
        try:
            items = feeds[name] if feeds is not None and name in feeds else (
                None if feeds is not None else (loader or restock.load_feed)(sup))
            if items is None:
                continue
            before = {r["upc"]: int(r["stock"] or 0) for r in db.q("SELECT upc, stock FROM supplier_stock WHERE supplier=?", (name,))
                      if r["upc"] in ours}
            fulfill.remember_stock(db, {name: items})
            for i in items:
                u = str(i.get("upc") or "")
                if u in before and before[u] < min_stock <= int(i.get("stock") or 0):
                    refilled.append((u, name, before[u], int(i.get("stock") or 0)))
            keep = {str(i["upc"]) for i in items if i.get("upc")}
            gone = [r["upc"] for r in db.q("SELECT upc FROM supplier_stock WHERE supplier=? AND stock>0", (name,))
                    if r["upc"] not in keep]
            for upc in gone:                         # dropped from the feed: they can't ship it any more
                db.x("UPDATE supplier_stock SET stock=0, ts=? WHERE upc=? AND supplier=?", (now, upc, name))
                _event(db, upc, "dropped", f"{name} no longer lists it")
            was_bad = health.get(name, {}).get("alerted")
            health[name] = {"ok_ts": now, "items": len(items), "err": "", "alerted": False,
                            "try_ts": (health.get(name) or {}).get("try_ts", now)}
            out[name] = {"ok": True, "items": len(items)}
            if was_bad:
                db.log("info", "stock", f"{name}'s feed is working again")
        except Exception as e:  # noqa: BLE001
            h = health.setdefault(name, {"ok_ts": 0, "items": 0})
            h["err"], h["err_ts"] = f"{type(e).__name__}: {str(e)[:150]}", now
            out[name] = {"ok": False, "err": h["err"]}
            db.log("warn", "stock", f"{name}'s feed didn't load: {h['err']}")
            if now - (h.get("ok_ts") or 0) > FEED_STALE and not h.get("alerted"):
                h["alerted"] = True
                _alert(db, f"{name}'s stock feed hasn't loaded for 3+ hours, so its items are set to 0 on every store "
                           f"until it works again. Check the feed link under Distributors.")
    for gone in set(health) - set(sups):
        health.pop(gone, None)
    db.set_setting("_feed_health", health)
    if refilled:
        _refilled(db, refilled, ours)
    return out


def _refilled(db, refilled, ours):
    """Back in stock: every store goes back up now (no waiting for the next run), stores it couldn't fit on before
    get listed, and the owner hears about the ones that had been selling."""
    upcs = sorted({u for u, *_ in refilled})
    for u, name, was, now_n in refilled:
        _event(db, u, "refill", f"{name} restocked it: {was} -> {now_n}")
    db.log("info", "stock", f"{len(upcs)} item{'s' if len(upcs) != 1 else ''} back in stock at the distributor; stores updated now")
    try:
        push(db, upcs=upcs)
    except Exception as e:  # noqa: BLE001
        db.log("warn", "stock", f"refill push failed: {str(e)[:120]}")
    try:                                      # room for eBay / Amazon again
        from . import restock
        restock.cross_list(db)
    except Exception:  # noqa: BLE001
        pass
    sellers = [u for u in upcs if sold(db, u, 14 * 86400)]
    if sellers:
        try:
            from . import notify
            names = ", ".join((ours.get(u) or {}).get("title", u)[:40] for u in sellers[:3])
            notify.send("Back in stock", f"{names}{' and more' if len(sellers) > 3 else ''}: listed on every store again",
                        priority=2, tags=("package",))
        except Exception:  # noqa: BLE001
            pass


def sold(db, upc, secs):
    """Units of this item sold in the last `secs` seconds, every store."""
    r = db.one("SELECT COALESCE(SUM(qty),0) n FROM orders WHERE upc=? AND created>? AND status!='cancelled'",
               (str(upc), time.time() - secs))
    return int(dict(r)["n"]) if r else 0


def cap_for(db, upc):
    """Per-store limit: normally MAX_OFFER_QTY; a fast seller gets up to 2 days of its sales (max HOT_CAP), so it
    sells as much as it can while the distributor has it instead of running dry on our side between updates."""
    base = _rules()[2]
    return max(base, min(HOT_CAP, sold(db, upc, 86400) * 2))


@one_at_a_time
def _alert(db, text):
    tasks = db.get_setting("_human_tasks") or []
    if not any(t.get("title") == text[:160] and not t.get("done") for t in tasks):
        tasks.append({"kind": "stock", "title": text[:160], "minutes": 5, "done": False})
        db.set_setting("_human_tasks", trim_tasks(tasks))
        try:
            from . import notify
            notify.send("MIDAS stock", text[:200], priority=4, tags=("package",))
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ 2. what we can sell
def allows(conf, channel):
    """A distributor's agreement says which stores its items may be sold on (default: Walmart only)."""
    return channel is None or channel in [m.lower() for m in (conf or {}).get("marketplaces") or ["walmart"]]


def min_for(conf):
    """Units a distributor must have before we offer its item: our minimum, or the supplier's own if higher."""
    try:
        own = int(float((conf or {}).get("min_stock") or 0))
    except (TypeError, ValueError):
        own = 0
    return max(_rules()[0], own)


def detail(db, upc, now=None, channel=None):
    """-> {sellable, reserved, best, suppliers:[{name, stock, usable, fresh, ts, min, why}]} for one UPC.
    channel: count only distributors whose agreement allows that store."""
    ensure(db)
    now = now or time.time()
    sups, health = _suppliers(db), db.get_setting("_feed_health") or {}
    upc = str(upc)
    rows = []
    for r in db.q("SELECT supplier, stock, ts, data_ts FROM supplier_stock WHERE upc=?", (upc,)):
        r = dict(r)
        conf = sups.get(r["supplier"])
        ok_ts = (health.get(r["supplier"]) or {}).get("ok_ts") or r["ts"] or 0
        fresh = bool(conf) and not conf.get("paused") and now - ok_ts <= FEED_STALE
        # placed after this feed was read: the distributor's number doesn't include it yet
        after = db.one("SELECT COALESCE(SUM(qty),0) n FROM orders WHERE upc=? AND supplier=? AND status IN "
                       "('ordered','shipped','confirmed') AND placed_ts>?", (upc, r["supplier"], r.get("data_ts") or r["ts"] or 0))
        usable = max(0, int(r["stock"] or 0) - int(dict(after)["n"])) if fresh else 0
        why = "" if fresh else ("paused" if conf and conf.get("paused") else "removed" if not conf else "feed not updating")
        if fresh and not allows(conf, channel):
            usable, why = 0, f"not allowed on {channel}"
        rows.append({"name": r["supplier"], "stock": int(r["stock"] or 0), "usable": usable, "fresh": fresh,
                     "ts": r["ts"], "min": min_for(conf), "why": why})
    pending = int(dict(db.one("SELECT COALESCE(SUM(qty),0) n FROM orders WHERE upc=? AND status IN ('new','placing')", (upc,)))["n"])
    best = max([x["usable"] for x in rows if x["usable"] - pending >= x["min"]] or [0])
    return {"sellable": max(0, best - pending), "reserved": pending, "best": best,
            "suppliers": sorted(rows, key=lambda x: -x["usable"])}


def shares(db, upc, chans, cap=None, now=None):
    """What each store may show: the total split across the stores whose distributor agreement allows them, each
    store also limited by its own allowed stock. The stores together never exceed sellable - BUFFER."""
    d = detail(db, upc, now)
    per = {c: detail(db, upc, now, c)["sellable"] for c in chans}
    ok = [c for c in chans if per[c] > 0]
    want = {c: 0 for c in chans}
    if ok:
        want.update(allocate(d["sellable"], ok, cap))
        for c in ok:
            want[c] = min(want[c], max(0, per[c] - _rules()[1]))
    return want, d


def allocate(sellable, channels, cap=None):
    """Split what we can sell between the stores it's listed on; the total never exceeds sellable - BUFFER."""
    min_stock, buffer, cap0 = _rules()
    cap = cap or cap0
    chans = [c for c in STORE_ORDER if c in channels]
    if not chans:
        return {}
    if sellable < min_stock:          # (each distributor's own higher minimum is applied in detail)
        return {c: 0 for c in chans}
    budget = max(0, sellable - buffer)
    base, extra = divmod(budget, len(chans))
    return {c: min(cap, base + (1 if i < extra else 0)) for i, c in enumerate(chans)}


def _channels(t):
    ch = []
    if t.get("status") == "listed":
        ch.append("walmart")
    if t.get("ebay_offer"):
        ch.append("ebay")
    if t.get("amazon_sku"):
        ch.append("amazon")
    return ch


def plan(db, targets=None, upcs=None, now=None):
    """-> [{upc, sku, title, want:{channel: qty}, d:detail, why}] for every listed item (or just `upcs`)."""
    from . import restock
    targets = targets if targets is not None else (db.get_setting("restock_targets") or [])
    upcs = {str(u) for u in upcs} if upcs is not None else None
    out = []
    paused = set(db.get_setting(PENDING_PAUSE) or [])
    for t in targets:
        if upcs is not None and str(t.get("upc")) not in upcs:
            continue
        chans = _channels(t)
        if not chans:
            continue
        want, d = shares(db, t["upc"], chans, cap_for(db, t["upc"]), now)
        if restock.blocked(db, t):
            want, why = {c: 0 for c in chans}, "restricted item: not sold without the owner's approval"
        elif t.get("loss_paused") or str(t["upc"]) in paused:
            want, why = {c: 0 for c in chans}, "paused: last sale lost money"
        else:
            why = "" if any(want.values()) else ("no distributor stock" if not d["best"] else
                                                 f"under {_rules()[0]} units at the distributor")
        out.append({"upc": str(t["upc"]), "sku": t.get("sku") or f"rs-{t['upc']}", "title": t.get("title", ""),
                    "want": want, "d": d, "why": why, "t": t})
    return out


# ------------------------------------------------------------------ 3. stores
def _stores(stores=None):
    from . import connectors
    if stores is not None:
        return stores
    out = {}
    for ch, name in (("walmart", "walmart"), ("ebay", "ebay"), ("amazon", "amazon_sp")):
        c = connectors.get(name)
        if c and c.configured():
            out[ch] = c
    return out


LOCK_WAIT = 5            # seconds the sales jobs wait for the target-list lock (listing jobs can hold it for minutes)
PENDING_PAUSE = "_loss_pause_pending"   # UPCs paused for a loss, not yet written into the target list


def pause_for_loss(db, upc):
    """Stop selling an item now (its last sale lost money). Takes effect at once in every plan, even while a slow
    listing job holds the target list; the flag goes into the list as soon as the lock is free."""
    with db.lock:
        p = db.get_setting(PENDING_PAUSE) or []
        if str(upc) not in p:
            db.set_setting(PENDING_PAUSE, p + [str(upc)])
    with_targets(db, lambda t: None)


def with_targets(db, fn, wait=LOCK_WAIT):
    """Change the target list under its lock, waiting at most `wait` seconds (never minutes behind a listing job).
    Pending loss pauses are written in on the way. -> True if done, False if the lock stayed busy."""
    from . import restock
    if not restock._LOCK.acquire(timeout=wait):
        return False
    try:
        targets = db.get_setting("restock_targets") or []
        with db.lock:
            pend = set(db.get_setting(PENDING_PAUSE) or [])
            for t in targets:
                if str(t.get("upc")) in pend:
                    t["loss_paused"] = True
            fn(targets)
            db.set_setting("restock_targets", targets)
            if pend:
                db.set_setting(PENDING_PAUSE, [u for u in (db.get_setting(PENDING_PAUSE) or []) if u not in pend])
        return True
    finally:
        restock._LOCK.release()


_PUSH = __import__("threading").RLock()   # one push at a time: an older plan's raise can never land after a newer lowering


def is_paused(db, t):
    """Kept at 0 for a loss: flagged in the list, or paused moments ago and not written in yet."""
    return bool(t.get("loss_paused")) or str(t.get("upc")) in set(db.get_setting(PENDING_PAUSE) or [])


def unpause(db, upc):
    """The owner put it back on sale: drop a pending loss pause too (call while holding the target-list lock)."""
    with db.lock:
        db.set_setting(PENDING_PAUSE, [u for u in (db.get_setting(PENDING_PAUSE) or []) if u != str(upc)])


def push(db, upcs=None, stores=None, force=False, only_lower=False):
    """Every store shows exactly what we planned. Only changes are sent, lowering first. -> {"lowered", "raised", "failed"}
    Never waits behind a listing job: the stores are updated without the target-list lock; only the shown quantity is
    written back to the list, and that is skipped (next push) if the lock is busy."""
    ensure(db)
    with _PUSH:                                # only store calls happen under it (no listing job ever holds it)
        return _push(db, upcs, stores, force, only_lower)


def _push(db, upcs, stores, force, only_lower=False):
    from . import restock
    ensure(db)
    stores = _stores(stores)
    targets = db.get_setting("restock_targets") or []
    have = {(r["upc"], r["channel"]): dict(r) for r in db.q("SELECT * FROM store_qty")}
    changes, shown = [], {}
    for p in plan(db, targets, upcs):
        for ch, q in p["want"].items():
            if ch not in stores:
                continue
            cur = have.get((p["upc"], ch))
            if force or not cur or cur["qty"] != q or cur.get("err"):
                changes.append((q >= ((cur or {}).get("qty") or 0), p, ch, q))
        shown[p["upc"]] = p["want"].get("walmart", max(p["want"].values() or [0]))   # what restock shows
    if only_lower:
        changes = [c for c in changes if not c[0]]
    changes.sort(key=lambda c: c[0])                   # lowering (False) before raising
    res, now = {"lowered": 0, "raised": 0, "failed": 0}, time.time()
    ebay_rows = []
    for up, p, ch, q in changes[:MAX_PUSH]:
        if ch == "ebay":
            ebay_rows.append((up, p, q))
            continue
        try:
            if ch == "walmart":
                stores[ch].set_inventory(p["sku"], q)
            else:                             # Amazon: the handling time goes with every update (else it resets)
                try:
                    stores[ch].set_quantity(p["sku"], q, lead_days=restock.handling(db, p["t"]))
                except TypeError:
                    stores[ch].set_quantity(p["sku"], q)
            _saved(db, p["upc"], ch, q, now, "")
            res["raised" if up else "lowered"] += 1
        except Exception as e:  # noqa: BLE001
            _saved(db, p["upc"], ch, (have.get((p["upc"], ch)) or {}).get("qty"), now, str(e)[:150])
            res["failed"] += 1
    if ebay_rows:
        try:
            stores["ebay"].set_quantities([{"sku": p["sku"], "offer_id": p["t"].get("ebay_offer"), "quantity": q}
                                           for _, p, q in ebay_rows])
            for up, p, q in ebay_rows:
                _saved(db, p["upc"], "ebay", q, now, "")
                res["raised" if up else "lowered"] += 1
        except Exception as e:  # noqa: BLE001
            bad = getattr(e, "failed", None)           # eBay names the ones it refused; the others went through
            good = [(u, p, q) for u, p, q in ebay_rows if bad is not None and p["sku"] not in bad]
            for up, p, q in good:
                _saved(db, p["upc"], "ebay", q, now, "")
                res["raised" if up else "lowered"] += 1
            ebay_rows = [x for x in ebay_rows if x not in good]
            for _, p, q in ebay_rows:
                _saved(db, p["upc"], "ebay", (have.get((p["upc"], "ebay")) or {}).get("qty"), now, str(e)[:150])
            res["failed"] += len(ebay_rows)
    def _shown(ts):
        for t in ts:
            if str(t.get("upc")) in shown:
                t["qty"] = shown[str(t.get("upc"))]
    with_targets(db, _shown)
    if res["failed"]:
        db.log("warn", "stock", f"{res['failed']} store stock updates failed; retrying next run")
    elif res["lowered"] or res["raised"]:
        db.log("info", "stock", f"stock updated on the stores: {res['lowered']} lowered, {res['raised']} raised")
    return res


def _saved(db, upc, ch, q, now, err):
    db.x("INSERT INTO store_qty(upc, channel, qty, pushed, err) VALUES (?,?,?,?,?) ON CONFLICT(upc, channel) DO UPDATE "
         "SET qty=excluded.qty, pushed=excluded.pushed, err=excluded.err", (upc, ch, None if q is None else int(q), now, err))


def check(db, stores=None, limit=200):
    """Read each store's real count back (oldest-checked first). More than we set -> fixed now and logged.
    Less than we set (it sold some) -> recorded, and the next push tops it back up."""
    ensure(db)
    stores = _stores(stores)
    readers = {"walmart": "get_inventory", "ebay": "get_quantity", "amazon": "get_quantity"}
    rows = db.q("SELECT * FROM store_qty WHERE qty IS NOT NULL ORDER BY COALESCE(seen_ts, 0) LIMIT ?", (limit,))
    fixed = checked = 0
    now = time.time()
    for r in rows:
        r = dict(r)
        c = stores.get(r["channel"])
        if not c or not hasattr(c, readers[r["channel"]]):
            continue
        try:
            seen = getattr(c, readers[r["channel"]])(f"rs-{r['upc']}")
        except Exception as e:  # noqa: BLE001
            db.x("UPDATE store_qty SET err=? WHERE upc=? AND channel=?", (f"check: {str(e)[:140]}", r["upc"], r["channel"]))
            continue
        checked += 1
        db.x("UPDATE store_qty SET seen=?, seen_ts=? WHERE upc=? AND channel=?", (seen, now, r["upc"], r["channel"]))
        if seen is not None and seen < r["qty"]:
            # The store lowered its own count on sales (stores do). Record what it really shows, so the next push
            # tops it back up to the planned share; otherwise a steady seller drains to 0 and stops selling.
            db.x("UPDATE store_qty SET qty=? WHERE upc=? AND channel=?", (int(seen), r["upc"], r["channel"]))
        if seen is not None and seen > r["qty"]:
            try:
                if r["channel"] == "walmart":
                    c.set_inventory(f"rs-{r['upc']}", r["qty"])
                elif r["channel"] == "amazon":
                    from . import restock
                    t = {str(x["upc"]): x for x in db.get_setting("restock_targets") or []}.get(r["upc"], {})
                    c.set_quantity(f"rs-{r['upc']}", r["qty"], lead_days=restock.handling(db, t))
                else:
                    t = {str(x["upc"]): x for x in db.get_setting("restock_targets") or []}.get(r["upc"], {})
                    c.set_quantities([{"sku": f"rs-{r['upc']}", "offer_id": t.get("ebay_offer"), "quantity": r["qty"]}])
                db.x("UPDATE store_qty SET seen=? WHERE upc=? AND channel=?", (r["qty"], r["upc"], r["channel"]))
                fixed += 1
                _event(db, r["upc"], "fixed", f"{r['channel']} showed {seen}, set back to {r['qty']}")
            except Exception as e:  # noqa: BLE001
                db.x("UPDATE store_qty SET err=? WHERE upc=? AND channel=?", (f"fix: {str(e)[:140]}", r["upc"], r["channel"]))
    if fixed:
        db.log("warn", "stock", f"{fixed} store counts were higher than our stock and were corrected")
    return {"checked": checked, "fixed": fixed}


def out_of_stock(db, upc, supplier, why=""):
    """A distributor said no (order refused / out of stock): their count is 0 now and every store follows at once."""
    ensure(db)
    db.x("UPDATE supplier_stock SET stock=0 WHERE upc=? AND supplier=?", (str(upc), supplier))
    _event(db, upc, "out", f"{supplier}: {why}"[:300])
    try:
        push(db, upcs=[upc])
    except Exception as e:  # noqa: BLE001
        db.log("warn", "stock", f"couldn't lower {upc} after {supplier} ran out: {str(e)[:100]}")


def cost_guard(db, stores=None):
    """A distributor's cost went up (or the cheapest one ran out and orders now go to a dearer one): every listing's
    profit floor follows the cost it will really be bought at, and a price under its new floor goes up now, on every
    store, without waiting for the once-a-day repricing limit. Selling at a loss is never allowed to wait."""
    from . import restock
    targets = db.get_setting("restock_targets") or []
    sups = _suppliers(db)
    raised, changed = [], False
    wm = (stores or {}).get("walmart") if stores is not None else _stores().get("walmart")
    for t in targets:
        if not _channels(t) or "floor" not in t:       # also what sells on eBay/Amazon while Walmart's approval waits
            continue
        d = detail(db, t["upc"], channel="walmart")
        ok = [x for x in d["suppliers"] if x["usable"] - d["reserved"] >= x["min"]]
        if not ok:
            continue                                   # nobody can ship it: its stock is 0 anyway
        r = db.one("SELECT cost, ship, map FROM supplier_stock WHERE upc=? AND supplier IN (%s) ORDER BY cost+ship LIMIT 1"
                   % ",".join("?" * len(ok)), (str(t["upc"]), *[x["name"] for x in ok]))
        cost, ship = float(r["cost"] or 0), float(r["ship"] if r["ship"] is not None else 0)
        mp = float(t.get("min_profit") or restock.MIN_PROFIT)
        mx = max([float(x["map"] or 0) for x in db.q("SELECT map FROM supplier_stock WHERE upc=?", (str(t["upc"]),))] or [0])
        floor = restock.floor_for(cost, ship, mp, mx)      # profit minimum, and never under any distributor's MAP
        if abs(floor - float(t.get("floor") or 0)) < 0.01 and abs(cost - float(t.get("cost") or 0)) < 0.01:
            continue
        t.update(floor=floor, cost=cost, ship=ship)
        changed = True
        if float(t.get("price") or 0) < floor and t.get("owner_price"):     # the owner's own price: told, not overruled
            _event(db, t["upc"], "price", f"cost now ${cost + ship:.2f}: your price ${float(t['price']):.2f} is under the "
                                          f"${floor:.2f} floor; left as you set it")
        elif float(t.get("price") or 0) < floor:
            old = t["price"]
            try:
                if wm and hasattr(wm, "set_price") and t.get("status") == "listed":
                    wm.set_price(t["sku"], floor)
                t["price"], t["price_change_ts"] = floor, time.time()
                raised.append(t)
                _event(db, t["upc"], "price", f"cost now ${cost + ship:.2f}: price ${old:.2f} -> ${floor:.2f} to keep the profit")
            except Exception as e:  # noqa: BLE001
                t["loss_paused"] = True                 # can't raise it: stop selling it until it can be
                _event(db, t["upc"], "paused", f"cost rose and the price couldn't be raised ({str(e)[:80]})")
        t["profit"] = round(float(t["price"]) * (1 - restock.REFERRAL) - cost - ship, 2)
    if changed:
        db.set_setting("restock_targets", targets)
    if raised:
        restock._push_others(db, raised)
        db.log("warn", "stock", f"{len(raised)} price{'s' if len(raised) != 1 else ''} raised because the distributor's cost went up")
    return {"raised": len(raised)}


def tick(db, stores=None, feeds=None, now=None):
    """Engine job every 5 minutes: due feeds (15 min, 5 when watching a sold-out item) -> plan -> stores; hourly check."""
    now = now or time.time()
    out = {"feeds": refresh(db, feeds, due_only=True)}
    from . import restock
    if restock._LOCK.acquire(timeout=LOCK_WAIT):
        try:
            out["prices"] = cost_guard(db, stores)      # before stock goes up: never sell under the new cost
        finally:
            restock._LOCK.release()
    else:
        out["prices"] = {"skipped": "a listing job is busy; next pass"}
    out["push"] = push(db, stores=stores, only_lower="skipped" in out["prices"])     # costs unchecked: stock only goes down
    if now - float(db.get_setting("_stock_check_ts") or 0) >= CHECK_EVERY:
        out["check"] = check(db, stores)
        db.set_setting("_stock_check_ts", now)
    db.x("DELETE FROM stock_events WHERE ts<?", (now - 30 * 86400,))
    return out


# ------------------------------------------------------------------ 4. the console
def view(db, limit=300):
    """Every item we sell: distributor stock, reserved, sellable, what each store shows, and anything off."""
    ensure(db)
    now = time.time()
    shown = {}
    for r in db.q("SELECT * FROM store_qty"):
        shown.setdefault(r["upc"], {})[r["channel"]] = dict(r)
    items, counts = [], {"items": 0, "selling": 0, "out": 0, "low": 0, "problem": 0}
    min_stock = _rules()[0]
    for p in plan(db, now=now):
        st = shown.get(p["upc"], {})
        stores = {}
        problem = ""
        for ch, q in p["want"].items():
            s = st.get(ch) or {}
            stores[ch] = {"want": q, "set": s.get("qty"), "seen": s.get("seen"), "seen_ts": s.get("seen_ts"),
                          "err": s.get("err") or ""}
            if s.get("err"):
                problem = f"{ch}: {s['err'][:80]}"
            elif s.get("qty") is None:
                problem = problem or f"{ch}: not sent yet"
            elif s.get("qty") != q:
                problem = problem or f"{ch}: update waiting"
        if any(not x["fresh"] and x["stock"] for x in p["d"]["suppliers"]):
            problem = problem or "a distributor feed isn't updating (counted as 0)"
        total = sum(p["want"].values())
        state = "problem" if problem else "out" if not total else "low" if p["d"]["sellable"] < min_stock * 2 else "selling"
        counts["items"] += 1
        counts[state] += 1
        items.append({"upc": p["upc"], "sku": p["sku"], "title": p["title"], "state": state, "why": problem or p["why"],
                      "sellable": p["d"]["sellable"], "reserved": p["d"]["reserved"], "suppliers": p["d"]["suppliers"],
                      "stores": stores, "total": total})
    order = {"problem": 0, "out": 1, "low": 2, "selling": 3}
    items.sort(key=lambda x: (order[x["state"]], x["sellable"]))
    health = db.get_setting("_feed_health") or {}
    feeds = [{"name": n, "ok": not h.get("err") or (h.get("ok_ts") or 0) > (h.get("err_ts") or 0),
              "ok_ts": h.get("ok_ts"), "items": h.get("items", 0), "err": h.get("err", ""),
              "stale": now - (h.get("ok_ts") or 0) > FEED_STALE} for n, h in health.items()]
    ev = [dict(r) for r in db.q("SELECT ts, upc, kind, detail FROM stock_events ORDER BY id DESC LIMIT 40")]
    return {"counts": counts, "items": items[:limit], "feeds": feeds, "events": ev,
            "rules": {"min_stock": min_stock, "buffer": _rules()[1], "max_per_store": _rules()[2],
                      "refresh_min": REFRESH // 60, "watch_min": WATCH_REFRESH // 60, "hot_cap": HOT_CAP}}
