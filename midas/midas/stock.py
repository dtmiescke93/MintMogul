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

FEED_STALE = 3 * 3600          # a feed not read successfully for this long -> its items count as 0
REFRESH = 15 * 60
CHECK_EVERY = 3600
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
def refresh(db, feeds=None, loader=None):
    """Read every distributor's feed. feeds={name: items} skips the download (tests, restock.sync).
    -> {supplier: {"ok": bool, "items": n, "err": str}}"""
    from . import fulfill, restock
    ensure(db)
    sups = _suppliers(db)
    health = db.get_setting("_feed_health") or {}
    now, out = time.time(), {}
    for name, sup in sups.items():
        if sup.get("paused"):
            continue
        try:
            items = feeds[name] if feeds is not None and name in feeds else (
                None if feeds is not None else (loader or restock.load_feed)(sup))
            if items is None:
                continue
            fulfill.remember_stock(db, {name: items})
            keep = {str(i["upc"]) for i in items if i.get("upc")}
            gone = [r["upc"] for r in db.q("SELECT upc FROM supplier_stock WHERE supplier=? AND stock>0", (name,))
                    if r["upc"] not in keep]
            for upc in gone:                         # dropped from the feed: they can't ship it any more
                db.x("UPDATE supplier_stock SET stock=0, ts=? WHERE upc=? AND supplier=?", (now, upc, name))
                _event(db, upc, "dropped", f"{name} no longer lists it")
            was_bad = health.get(name, {}).get("alerted")
            health[name] = {"ok_ts": now, "items": len(items), "err": "", "alerted": False}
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
    return out


def _alert(db, text):
    tasks = db.get_setting("_human_tasks") or []
    if not any(t.get("title") == text[:160] and not t.get("done") for t in tasks):
        tasks.append({"kind": "stock", "title": text[:160], "minutes": 5, "done": False})
        db.set_setting("_human_tasks", tasks[-500:])
        try:
            from . import notify
            notify.send("MIDAS stock", text[:200], priority=4, tags=("package",))
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ 2. what we can sell
def detail(db, upc, now=None):
    """-> {sellable, reserved, best, suppliers:[{name, stock, usable, fresh, ts}]} for one UPC."""
    ensure(db)
    now = now or time.time()
    sups, health = _suppliers(db), db.get_setting("_feed_health") or {}
    upc = str(upc)
    rows = []
    for r in db.q("SELECT supplier, stock, ts FROM supplier_stock WHERE upc=?", (upc,)):
        r = dict(r)
        conf = sups.get(r["supplier"])
        ok_ts = (health.get(r["supplier"]) or {}).get("ok_ts") or r["ts"] or 0
        fresh = bool(conf) and not conf.get("paused") and now - ok_ts <= FEED_STALE
        # placed after this feed was read: the distributor's number doesn't include it yet
        after = db.one("SELECT COALESCE(SUM(qty),0) n FROM orders WHERE upc=? AND supplier=? AND status IN "
                       "('ordered','shipped','confirmed') AND placed_ts>?", (upc, r["supplier"], r["ts"] or 0))
        usable = max(0, int(r["stock"] or 0) - int(dict(after)["n"])) if fresh else 0
        rows.append({"name": r["supplier"], "stock": int(r["stock"] or 0), "usable": usable, "fresh": fresh,
                     "ts": r["ts"], "why": "" if fresh else ("paused" if conf and conf.get("paused") else
                                                             "removed" if not conf else "feed not updating")})
    pending = int(dict(db.one("SELECT COALESCE(SUM(qty),0) n FROM orders WHERE upc=? AND status='new'", (upc,)))["n"])
    best = max([x["usable"] for x in rows] or [0])
    return {"sellable": max(0, best - pending), "reserved": pending, "best": best,
            "suppliers": sorted(rows, key=lambda x: -x["usable"])}


def allocate(sellable, channels):
    """Split what we can sell between the stores it's listed on; the total never exceeds sellable - BUFFER."""
    min_stock, buffer, cap = _rules()
    chans = [c for c in STORE_ORDER if c in channels]
    if not chans:
        return {}
    if sellable < min_stock:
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
    targets = targets if targets is not None else (db.get_setting("restock_targets") or [])
    upcs = {str(u) for u in upcs} if upcs is not None else None
    out = []
    for t in targets:
        if upcs is not None and str(t.get("upc")) not in upcs:
            continue
        chans = _channels(t)
        if not chans:
            continue
        d = detail(db, t["upc"], now)
        if t.get("loss_paused"):
            want, why = {c: 0 for c in chans}, "paused: last sale lost money"
        else:
            want = allocate(d["sellable"], chans)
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


def push(db, upcs=None, stores=None, force=False):
    """Every store shows exactly what we planned. Only changes are sent, lowering first. -> {"lowered", "raised", "failed"}"""
    from . import restock
    ensure(db)
    with restock._LOCK:                       # one writer of the target list at a time
        return _push(db, upcs, stores, force)


def _push(db, upcs, stores, force):
    ensure(db)
    stores = _stores(stores)
    targets = db.get_setting("restock_targets") or []
    have = {(r["upc"], r["channel"]): dict(r) for r in db.q("SELECT * FROM store_qty")}
    changes = []
    for p in plan(db, targets, upcs):
        for ch, q in p["want"].items():
            if ch not in stores:
                continue
            cur = have.get((p["upc"], ch))
            if force or not cur or cur["qty"] != q or cur.get("err"):
                changes.append((q >= ((cur or {}).get("qty") or 0), p, ch, q))
        p["t"]["qty"] = p["want"].get("walmart", max(p["want"].values() or [0]))   # what restock shows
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
            else:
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
            for _, p, q in ebay_rows:
                _saved(db, p["upc"], "ebay", (have.get((p["upc"], "ebay")) or {}).get("qty"), now, str(e)[:150])
            res["failed"] += len(ebay_rows)
    db.set_setting("restock_targets", targets)
    if res["failed"]:
        db.log("warn", "stock", f"{res['failed']} store stock updates failed; retrying next run")
    elif res["lowered"] or res["raised"]:
        db.log("info", "stock", f"stock updated on the stores: {res['lowered']} lowered, {res['raised']} raised")
    return res


def _saved(db, upc, ch, q, now, err):
    db.x("INSERT INTO store_qty(upc, channel, qty, pushed, err) VALUES (?,?,?,?,?) ON CONFLICT(upc, channel) DO UPDATE "
         "SET qty=excluded.qty, pushed=excluded.pushed, err=excluded.err", (upc, ch, None if q is None else int(q), now, err))


def check(db, stores=None, limit=200):
    """Read each store's real count back (oldest-checked first). More than we set -> fixed now and logged."""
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
        if seen is not None and seen > r["qty"]:
            try:
                if r["channel"] == "walmart":
                    c.set_inventory(f"rs-{r['upc']}", r["qty"])
                elif r["channel"] == "amazon":
                    c.set_quantity(f"rs-{r['upc']}", r["qty"])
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


def tick(db, stores=None, feeds=None, now=None):
    """Engine job every 15 minutes: feeds -> plan -> stores; the hourly read-back check."""
    now = now or time.time()
    out = {"feeds": refresh(db, feeds), "push": push(db, stores=stores)}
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
                      "refresh_min": REFRESH // 60}}
