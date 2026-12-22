"""Self-check: every 15 minutes MIDAS checks the rules selling depends on and puts right whatever is safe to fix.

Each check states a rule that must always hold. When it doesn't:
  fixed   MIDAS corrected it (stock to 0, a book entry, a re-send, a merge) and logged what it did;
  asked   the fix needs a person or a money decision: one Needs-you task, never repeated.

Checks (owner 2026-12-12: "find all flaws, so it autocorrects"):
  orphan_stock      a store shows stock for an item MIDAS no longer sells there -> 0 at that store
  paused_stock      a loss-paused item still shows stock somewhere -> 0
  duplicate_items   the same UPC twice in the item list -> merged into one (the live one kept)
  item_fields       a live item missing its SKU, cost or minimum price -> filled from its own data
  price_floor       a live price under its minimum -> raised (stock.cost_guard)
  order_states      shipped without tracking, ordered without a distributor, placed without a cost
  cogs_books        every placed order's cost in the books exactly once (declined ones taken back out)
  revenue_books     every real, open order's sale in the books (if the store's sales feed missed it)
  stuck_orders      ordered 5+ days with no tracking -> the distributor is asked (email) / the owner is
  store_errors      a store refusing the same stock update 3 runs in a row -> the owner is asked
  repeated_tasks    identical open Needs-you tasks -> one
  store_standards   seller-cancel / late-shipment rate at 75% of a store's limit -> no new listings there, owner told
  failing_jobs      an engine job failing 5+ times in 24 h -> the owner is asked once a day
"""
import json
import time

from .db import one_at_a_time, trim_tasks

RUN_EVERY = 15 * 60


@one_at_a_time
def _task(db, key, title, kind="doctor"):
    tasks = db.get_setting("_human_tasks") or []
    if any(t.get("key") == key for t in tasks[-500:]):
        return False
    tasks.append({"kind": kind, "key": key, "title": title[:160], "minutes": 5, "done": False})
    db.set_setting("_human_tasks", trim_tasks(tasks))
    try:
        from . import notify
        notify.send("MIDAS needs you", title[:200], priority=3, tags=("wrench",))
    except Exception:  # noqa: BLE001
        pass
    return True


class Run:
    def __init__(self, db):
        self.db, self.out = db, {}

    def note(self, check, fixed=0, asked=0, found=0, detail=""):
        r = self.out.setdefault(check, {"found": 0, "fixed": 0, "asked": 0, "detail": []})
        r["found"] += found or (fixed + asked)
        r["fixed"] += fixed
        r["asked"] += asked
        if detail and len(r["detail"]) < 8:
            r["detail"].append(str(detail)[:160])


# ------------------------------------------------------------------ items and stock
def _targets_with_lock(db, fn):
    """Never waits minutes behind a listing job (the self-check runs on the sales thread): 5 s, else next run."""
    from . import restock, stock
    if not restock._LOCK.acquire(timeout=stock.LOCK_WAIT):
        return None
    try:
        q = db.get_setting("restock_targets") or []
        changed = fn(q)
        if changed:
            db.set_setting("restock_targets", q)
        return q
    finally:
        restock._LOCK.release()


def duplicate_items(run):
    rank = {"listed": 0, "error": 1, "queued": 2}

    def fn(q):
        by = {}
        for t in q:
            by.setdefault(str(t.get("upc")), []).append(t)
        dupes = {u: ts for u, ts in by.items() if len(ts) > 1}
        for u, ts in dupes.items():
            ts.sort(key=lambda t: (rank.get(t.get("status"), 3), -(t.get("listed_ts") or 0)))
            keep = ts[0]
            for extra in ts[1:]:                       # carry over any store presence the copy had
                for k in ("ebay_offer", "ebay_listing", "amazon_sku", "asin", "feed_id", "feed_ok"):
                    if extra.get(k) and not keep.get(k):
                        keep[k] = extra[k]
                q.remove(extra)
            run.note("duplicate_items", fixed=1, detail=f"UPC {u}: {len(ts)} copies merged")
        return bool(dupes)
    _targets_with_lock(run.db, fn)


def item_fields(run):
    from . import restock

    def fn(q):
        n = 0
        for t in q:
            if t.get("status") != "listed":
                continue
            fix = []
            if not t.get("sku"):
                t["sku"] = f"rs-{t['upc']}"
                fix.append("SKU")
            if t.get("cost") is None or t.get("ship") is None:
                r = run.db.one("SELECT cost, ship FROM supplier_stock WHERE upc=? ORDER BY cost+ship LIMIT 1", (str(t["upc"]),))
                if r:
                    t.setdefault("cost", float(r["cost"] or 0))
                    t.setdefault("ship", float(r["ship"] or 0))
                    fix.append("cost")
            if "floor" not in t and t.get("cost") is not None:
                mp = float(t.get("min_profit") or restock.MIN_PROFIT)
                mx = max([float(x["map"] or 0) for x in run.db.q("SELECT map FROM supplier_stock WHERE upc=?", (str(t["upc"]),))] or [0])
                t["floor"] = restock.floor_for(t["cost"], t.get("ship") or 0, mp, mx)
                fix.append("minimum price")
            if fix:
                n += 1
                run.note("item_fields", fixed=1, detail=f"{t.get('title', t['upc'])[:40]}: filled {', '.join(fix)}")
        return n > 0
    _targets_with_lock(run.db, fn)


def price_floor(run, stores=None):
    from . import restock, stock
    if not restock._LOCK.acquire(timeout=stock.LOCK_WAIT):     # a listing job holds it: next run (15 min)
        return
    try:
        r = stock.cost_guard(run.db, stores)
    finally:
        restock._LOCK.release()
    if r["raised"]:
        run.note("price_floor", fixed=r["raised"], detail=f"{r['raised']} raised to their minimum")
    low = [t for t in run.db.get_setting("restock_targets") or []
           if t.get("status") == "listed" and t.get("floor") and float(t.get("price") or 0) < float(t["floor"]) - 0.01
           and not stock.is_paused(run.db, t) and not t.get("owner_price")]
    for t in low:                                      # cost_guard only acts on cost changes: catch any other gap
        wm = (stores or {}).get("walmart") if stores is not None else stock._stores().get("walmart")
        try:
            if wm and hasattr(wm, "set_price"):
                wm.set_price(t["sku"], t["floor"])

            def fn(q, upc=t["upc"], floor=t["floor"]):
                for x in q:
                    if str(x.get("upc")) == str(upc):
                        x["price"], x["price_change_ts"] = floor, time.time()
                return True
            _targets_with_lock(run.db, fn)
            restock._push_others(run.db, [dict(t, price=t["floor"])])
            run.note("price_floor", fixed=1, detail=f"{t.get('title', t['upc'])[:40]}: ${t['price']:.2f} -> ${t['floor']:.2f}")
        except Exception as e:  # noqa: BLE001
            run.note("price_floor", found=1, detail=f"{t['upc']}: couldn't raise ({str(e)[:60]})")


def orphan_stock(run, stores=None):
    """Store stock for anything not in today's plan for that store goes to 0 (delisted, dropped, removed, errored)."""
    from . import stock
    stock.ensure(run.db)
    stores = stock._stores(stores)
    planned = {(p["upc"], ch) for p in stock.plan(run.db) for ch in p["want"]}
    paused = {str(t["upc"]) for t in run.db.get_setting("restock_targets") or [] if stock.is_paused(run.db, t)}
    for r in run.db.q("SELECT * FROM store_qty WHERE qty>0"):
        r = dict(r)
        key = (r["upc"], r["channel"])
        if key in planned and r["upc"] not in paused:
            continue
        c = stores.get(r["channel"])
        if not c:
            continue
        try:
            sku = f"rs-{r['upc']}"
            if r["channel"] == "walmart":
                c.set_inventory(sku, 0)
            elif r["channel"] == "amazon":
                from . import restock
                t = {str(x["upc"]): x for x in run.db.get_setting("restock_targets") or []}.get(r["upc"], {})
                c.set_quantity(sku, 0, lead_days=restock.handling(run.db, t))
            else:
                c.set_quantities([{"sku": sku, "quantity": 0}])
            run.db.x("UPDATE store_qty SET qty=0, pushed=?, err='' WHERE upc=? AND channel=?", (time.time(), r["upc"], r["channel"]))
            stock._event(run.db, r["upc"], "fixed", f"{r['channel']} still showed {r['qty']} for an item not sold there; set to 0")
            run.note("paused_stock" if r["upc"] in paused else "orphan_stock", fixed=1, detail=f"{r['channel']} UPC {r['upc']}: {r['qty']} -> 0")
        except Exception as e:  # noqa: BLE001
            run.note("orphan_stock", found=1, detail=f"{r['channel']} UPC {r['upc']}: {str(e)[:60]}")


def store_errors(run):
    from . import stock
    stock.ensure(run.db)
    streak = run.db.get_setting("_store_err_streak") or {}
    now_err = {}
    for r in run.db.q("SELECT upc, channel, err FROM store_qty WHERE err!='' AND err IS NOT NULL"):
        k = f"{r['channel']}:{r['upc']}"
        now_err[k] = streak.get(k, 0) + 1
        if now_err[k] == 3:
            ok = _task(run.db, f"storeerr:{k}", f"{r['channel'].title()} keeps refusing the stock update for UPC {r['upc']}: "
                                                f"{(r['err'] or '')[:90]}. The listing may need a fix in the store.")
            run.note("store_errors", asked=int(ok), found=1, detail=k)
    run.db.set_setting("_store_err_streak", now_err)


# ------------------------------------------------------------------ orders and books
def order_states(run):
    from . import fulfill
    db = run.db
    for o in db.q("SELECT * FROM orders WHERE status IN ('shipped','confirmed') AND (tracking IS NULL OR tracking='') "
                  "AND COALESCE(handled, 0)=0"):
        db.x("UPDATE orders SET status='ordered', next_try=0, note='marked shipped without tracking; looking for it again' WHERE id=?", (o["id"],))
        run.note("order_states", fixed=1, detail=f"NV-{o['id']}: shipped without tracking -> looking again")
    for o in db.q("SELECT * FROM orders WHERE status='ordered' AND (supplier IS NULL OR supplier='')"):
        db.x("UPDATE orders SET status='problem', note='ordered, but which distributor is unknown' WHERE id=?", (o["id"],))
        ok = fulfill._ask(db, dict(o), f"Order NV-{o['id']} ({o['title'][:40]}) shows as ordered but MIDAS doesn't know from "
                                        f"whom. Check before re-sending so it can't ship twice.") is None
        run.note("order_states", asked=1, detail=f"NV-{o['id']}: no distributor on record")
    for o in db.q("SELECT * FROM orders WHERE status IN ('ordered','shipped','confirmed') AND (cost IS NULL OR cost=0) "
                  "AND supplier!='' AND note NOT LIKE 'not confirmed%' AND COALESCE(handled, 0)=0"):
        r = db.one("SELECT cost, ship FROM supplier_stock WHERE upc=? AND supplier=?", (o["upc"], o["supplier"]))
        if r:
            cost = round(float(r["cost"] or 0) * int(o["qty"] or 1) + float(r["ship"] or 0), 2)
            db.x("UPDATE orders SET cost=? WHERE id=?", (cost, o["id"]))
            run.note("order_states", fixed=1, detail=f"NV-{o['id']}: cost ${cost:.2f} filled in")


def cogs_books(run):
    """Books follow the orders: sum of cost entries for NV-<id> == the line's cost if it was placed, else 0."""
    from . import fulfill
    db = run.db
    booked = {}
    for r in db.q("SELECT note, SUM(amount) s FROM ledger WHERE kind='cogs' AND note LIKE 'NV-%' GROUP BY substr(note, 1, instr(note, ' '))"):
        booked[r["note"].split(" ", 1)[0]] = round(float(r["s"] or 0), 2)
    for o in db.q("SELECT * FROM orders"):
        o = dict(o)
        key = f"NV-{o['id']}"
        placed = o["status"] in ("ordered", "shipped", "confirmed") or (o["status"] in ("cancelled", "problem") and o.get("supplier_order"))
        want = round(float(o["cost"] or 0), 2) if placed else 0.0
        have = -booked.get(key, 0.0)                     # costs are booked as money out (negative)
        if abs(want - have) >= 0.01 and not (o["status"] == "ordered" and str(o.get("note") or "").startswith("not confirmed")):
            fulfill._book_cost(db, o, round(want - have, 2), o.get("supplier") or "books fix")
            run.note("cogs_books", fixed=1, detail=f"{key}: books had ${have:.2f}, order says ${want:.2f}")


def revenue_books(run):
    """A real order line the stores handed us (not cancelled) whose sale isn't in the books after an hour -> booked,
    under the same key the sales sync uses, so it can never be counted twice."""
    from . import sales_sync
    db = run.db
    rows = db.q("SELECT channel, order_id, SUM(price) amt, SUM(qty) q, MIN(title) title, MIN(created) c FROM orders "
                "WHERE status!='cancelled' AND simulated=0 AND created>? GROUP BY channel, order_id", (time.time() - 14 * 86400,))
    for r in rows:
        ch, oid = r["channel"], r["order_id"]
        if time.time() - (r["c"] or 0) < 3600 or sales_sync.booked(db, f"{ch}:{ch}-{oid}") or sales_sync.booked(db, f"{ch}:{oid}"):
            continue
        sales_sync.record_sale(db, r["title"] or "", round(float(r["amt"] or 0), 2), int(r["q"] or 1), ch, sale_id=f"{ch}-{oid}")
        run.note("revenue_books", fixed=1, detail=f"{ch} order {oid}: ${float(r['amt'] or 0):.2f} wasn't in the books")


def stuck_orders(run):
    from . import fulfill
    db = run.db
    cutoff = time.time() - 5 * 86400
    for o in db.q("SELECT * FROM orders WHERE status='ordered' AND placed_ts>0 AND placed_ts<?", (cutoff,)):
        o = dict(o)
        sup = {x["name"]: x for x in db.get_setting("suppliers") or []}.get(o["supplier"] or "", {})
        asked = db.get_setting("_stuck_asked") or []
        if o["id"] in asked:
            continue
        sent = False
        if sup.get("order_email"):
            try:
                from . import gmail_composio
                sent, _ = gmail_composio.send(sup["order_email"], f"Tracking for purchase order NV-{o['id']}?", verbatim=True, body=
                                              f"Hello, we haven't received tracking for purchase order NV-{o['id']} "
                                              f"({o['title']}, UPC {o['upc']}, qty {o['qty']}), sent "
                                              f"{time.strftime('%b %d', time.localtime(o['placed_ts']))}. Has it shipped? "
                                              f"Please reply with the tracking number.\n\nThank you,\nNorthvale Supply Co")
            except Exception:  # noqa: BLE001
                sent = False
        if not sent:
            fulfill._ask(db, o, f"NV-{o['id']} ({o['title'][:40]}) was ordered from {o['supplier']} 5+ days ago with no "
                                f"tracking yet. Check with them.")
        db.set_setting("_stuck_asked", (asked + [o["id"]])[-2000:])
        run.note("stuck_orders", fixed=int(sent), asked=int(not sent), detail=f"NV-{o['id']}: no tracking after 5 days")


# Store limits (seller-fulfilled): Walmart cancel <= 2%, late shipment <= 5%; Amazon cancel < 2.5%, late < 4%;
# eBay late shipment kept under 7% and seller cancels (defects) under 2%. MIDAS acts at 75% of a limit.
LIMITS = {"walmart": {"cancel": 0.02, "late": 0.05}, "amazon": {"cancel": 0.025, "late": 0.04},
          "ebay": {"cancel": 0.02, "late": 0.07}}
MIN_ORDERS = 20


def store_standards(run):
    """Each store's seller-cancel and late-shipment rates (30 days). At 75% of the store's limit: no new listings on
    that store until it's back under 50%, and the owner is told once a day."""
    db = run.db
    since = time.time() - 30 * 86400
    hold = db.get_setting("_hold_new") or {}
    day = time.strftime("%Y-%m-%d")
    for ch, lim in LIMITS.items():
        n = dict(db.one("SELECT COUNT(*) n FROM orders WHERE channel=? AND created>? AND simulated=0", (ch, since)))["n"]
        if n < MIN_ORDERS:
            continue
        canc = dict(db.one("SELECT COUNT(*) n FROM orders WHERE channel=? AND created>? AND status='cancelled' AND "
                           "note LIKE 'no supplier stock%'", (ch, since)))["n"]
        shipped = dict(db.one("SELECT COUNT(*) n FROM orders WHERE channel=? AND created>? AND shipped_ts>0", (ch, since)))["n"]
        late = dict(db.one("SELECT COUNT(*) n FROM orders WHERE channel=? AND created>? AND shipped_ts>ship_by AND ship_by>0",
                           (ch, since)))["n"]
        overdue = dict(db.one("SELECT COUNT(*) n FROM orders WHERE channel=? AND created>? AND ship_by>0 AND ship_by<? "
                              "AND COALESCE(shipped_ts,0)=0 AND status IN ('new','placing','ordered','problem')",
                              (ch, since, time.time())))["n"]      # still unshipped past the deadline: late already
        late, shipped = late + overdue, shipped + overdue
        rc, rl = canc / n, (late / shipped if shipped else 0)
        worst = max(rc / lim["cancel"], rl / lim["late"])
        if worst >= 0.75 and ch not in hold:
            hold[ch] = time.time()
            run.note("store_standards", fixed=1, detail=f"{ch}: cancels {rc:.1%}, late {rl:.1%}: new listings paused")
            _task(db, f"standards:{ch}:{day}", f"{ch.title()} account health: seller cancels {rc:.1%} (limit {lim['cancel']:.0%}), "
                                               f"late shipments {rl:.1%} (limit {lim['late']:.0%}). MIDAS paused new "
                                               f"{ch.title()} listings until it's back under half the limit.")
        elif worst < 0.5 and ch in hold:
            hold.pop(ch)
            run.note("store_standards", fixed=1, detail=f"{ch}: back under half the limit; new listings resume")
    db.set_setting("_hold_new", hold)


# ------------------------------------------------------------------ housekeeping
@one_at_a_time
def repeated_tasks(run):
    tasks = run.db.get_setting("_human_tasks") or []
    seen, keep, dropped = set(), [], 0
    for t in tasks:
        k = (t.get("title"), bool(t.get("done")))
        if not t.get("done") and k in seen:
            dropped += 1
            continue
        seen.add(k)
        keep.append(t)
    if dropped:
        run.db.set_setting("_human_tasks", keep)
        run.note("repeated_tasks", fixed=dropped, detail=f"{dropped} duplicate tasks merged")


def failing_jobs(run):
    db = run.db
    try:
        rows = db.q("SELECT name, COUNT(*) n, MAX(note) note FROM ts_calls WHERE kind='engine' AND ok=0 AND ts>? "
                    "GROUP BY name HAVING n>=5", (time.time() - 86400,))
    except Exception:  # noqa: BLE001
        return
    day = time.strftime("%Y-%m-%d")
    for r in rows:
        if _task(db, f"job:{r['name']}:{day}", f"The '{r['name']}' job failed {r['n']} times today: {(r['note'] or '')[:90]}"):
            run.note("failing_jobs", asked=1, detail=f"{r['name']}: {r['n']} failures")


CHECKS = [duplicate_items, item_fields, price_floor, orphan_stock, store_errors, order_states, cogs_books,
          revenue_books, stuck_orders, store_standards, repeated_tasks, failing_jobs]


_RUNNING = __import__("threading").Lock()


def tick(db, stores=None):
    """Run every check; one failing check never stops the others. -> {check: {found, fixed, asked, detail}}
    One run at a time: a run asked for while one is going (the sales thread vs. Settings > Self-check) -> {busy: True}."""
    if not _RUNNING.acquire(blocking=False):
        return {"busy": True}
    try:
        return _tick(db, stores)
    finally:
        _RUNNING.release()


def _tick(db, stores=None):
    from . import fulfill, stock
    fulfill.ensure(db)
    stock.ensure(db)
    run = Run(db)
    for chk in CHECKS:
        try:
            if chk in (price_floor, orphan_stock):
                chk(run, stores)
            else:
                chk(run)
        except Exception as e:  # noqa: BLE001
            run.note(chk.__name__, found=1, detail=f"check error: {type(e).__name__}: {str(e)[:100]}")
            db.log("warn", "doctor", f"{chk.__name__} check failed: {str(e)[:120]}")
    fixed = sum(r["fixed"] for r in run.out.values())
    asked = sum(r["asked"] for r in run.out.values())
    if fixed or asked:
        db.log("warn" if asked else "info", "doctor",
               f"self-check: {fixed} fixed, {asked} need you: " + "; ".join(
                   f"{k} {v['fixed'] + v['asked']}" for k, v in run.out.items() if v["fixed"] or v["asked"]))
    hist = (db.get_setting("_doctor_runs") or [])[-95:]
    hist.append({"ts": time.time(), "fixed": fixed, "asked": asked, "out": run.out})
    db.set_setting("_doctor_runs", hist)
    return run.out


def view(db):
    runs = db.get_setting("_doctor_runs") or []
    last = runs[-1] if runs else None
    day = [r for r in runs if r["ts"] > time.time() - 86400]
    totals = {}
    for r in day:
        for k, v in r["out"].items():
            t = totals.setdefault(k, {"fixed": 0, "asked": 0, "detail": []})
            t["fixed"] += v["fixed"]
            t["asked"] += v["asked"]
            t["detail"] = (v["detail"] + t["detail"])[:6]
    rules = [(c.__name__, (c.__doc__ or "").strip().split("\n")[0]) for c in CHECKS]
    return {"last": last and {"ts": last["ts"], "fixed": last["fixed"], "asked": last["asked"]},
            "day": totals, "checks": [n for n, _ in rules], "runs_24h": len(day), "every_min": RUN_EVERY // 60}
