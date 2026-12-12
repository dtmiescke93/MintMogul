"""Orders, start to finish, with nobody touching them (owner 2026-12-12: "do it all").

A buyer pays on Walmart / eBay / Amazon. Every few minutes MIDAS:
  1. intake    reads each store's open orders (every page), saves each line once (idempotent), acknowledges Walmart's
  2. route     finds the item's suppliers (UPC match in the latest supplier stock), cheapest one that has enough
               stock first, the next one if the first can't
  3. place     orders it from that supplier, shipped blind to the buyer: the supplier's order API when it has one,
               otherwise a purchase-order email from the owner's Gmail (Composio). Never twice: one reference per line
  4. track     gets the tracking number: the supplier's status API, or the supplier's reply in Gmail (UPS / USPS /
               FedEx / DHL numbers are recognised), or the owner pastes it in the console
  5. confirm   sends carrier + tracking to the store, which emails the buyer
  6. books     the item's cost against the sale, so profit on the dashboard is real
  7. protects  stock: after every order the same item's quantity goes down on every store (no overselling);
               a sale that loses money pauses that listing; nobody has it -> the line is cancelled before the
               ship-by deadline (a late shipment hurts the account more), and the owner is told

Built to scale: per-run caps, retries with back-off, one row per order line with a unique key, indexes.
"""
import json
import re
import time

STATES = ("new", "ordered", "shipped", "confirmed", "cancelled", "problem")
RETRY = (300, 900, 1800, 3600, 7200, 14400)       # seconds between attempts
MAX_PER_RUN = 300
CANCEL_WINDOW = 12 * 3600      # no distributor can ship and the ship-by is this close: cancel the line (Walmart) / ask
LATE_ALERT = 6 * 3600          # ship-by this close with no tracking: Needs you + phone alert
TRACK_LOOKBACK_DAYS = 21       # how far back the distributor's tracking emails are searched
DEFAULT_SHIP_BY = 2 * 86400    # when a store gives no ship-by date
CARRIERS = [("UPS", re.compile(r"\b1Z[0-9A-Z]{16}\b")),
            ("USPS", re.compile(r"\b(9[2-5]\d{20,24}|E[A-Z]\d{9}US)\b")),
            ("FedEx", re.compile(r"\b(\d{12}|\d{15}|\d{20}|\d{22})\b")),
            ("DHL", re.compile(r"\b\d{10}\b"))]
TRACK_URL = {"UPS": "https://www.ups.com/track?tracknum={}", "USPS": "https://tools.usps.com/go/TrackConfirmAction?tLabels={}",
             "FedEx": "https://www.fedex.com/fedextrack/?trknbr={}", "DHL": "https://www.dhl.com/us-en/home/tracking.html?tracking-id={}"}
CHANNELS = {"walmart": "walmart", "ebay": "ebay", "amazon": "amazon_sp"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT, order_id TEXT, line_id TEXT, sku TEXT, upc TEXT, title TEXT, qty INTEGER, price REAL,
    ship_to TEXT, ship_by REAL, method TEXT,
    status TEXT DEFAULT 'new', supplier TEXT, supplier_order TEXT, cost REAL DEFAULT 0,
    carrier TEXT, tracking TEXT, note TEXT, attempts INTEGER DEFAULT 0, next_try REAL DEFAULT 0,
    created REAL, updated REAL, simulated INTEGER DEFAULT 0, placed_ts REAL DEFAULT 0,
    UNIQUE(channel, order_id, line_id)
);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status, next_try);
CREATE TABLE IF NOT EXISTS supplier_stock (
    upc TEXT, supplier TEXT, sku TEXT, stock INTEGER, cost REAL, ship REAL, ts REAL,
    PRIMARY KEY (upc, supplier)
);
"""


def ensure(db):
    if not getattr(db, "_orders_ready", False):
        for stmt in SCHEMA.strip().split(";"):
            if stmt.strip():
                db.x(stmt)
        cols = {dict(r)["name"] for r in db.q("PRAGMA table_info(orders)")}
        if "placed_ts" not in cols:                 # older databases
            db.x("ALTER TABLE orders ADD COLUMN placed_ts REAL DEFAULT 0")
        db._orders_ready = True


def _ts(v):
    """ISO date, epoch seconds or epoch ms -> epoch seconds (None if unknown)."""
    if v in (None, ""):
        return None
    try:
        f = float(v)
        return f / 1000 if f > 1e11 else f
    except (TypeError, ValueError):
        pass
    import datetime as dt
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def upc_of(db, sku):
    """Our SKUs: rs-<UPC> (restock matches, every store), ml-<product id> (own listings)."""
    sku = str(sku or "")
    if sku.startswith("rs-"):
        return sku[3:]
    if sku.startswith("ml-") and sku[3:].isdigit():
        r = db.one("SELECT data FROM products WHERE id=?", (int(sku[3:]),))
        d = json.loads(dict(r)["data"] or "{}") if r else {}
        return str(d.get("upc") or d.get("gtin") or "")
    return ""


# ------------------------------------------------------------------ supplier stock (kept by restock.sync)
def remember_stock(db, feeds):
    """feeds: {supplier: [{upc, sku?, stock, cost, ship}]} -> one row per (upc, supplier)."""
    ensure(db)
    now = time.time()
    rows = [(str(i["upc"]), name, str(i.get("sku") or i.get("supplier_sku") or i["upc"]), int(i.get("stock") or 0),
             float(i.get("cost") or 0), float(i.get("ship") or 0), now) for name, items in feeds.items() for i in items if i.get("upc")]
    with db.lock:
        db.conn.executemany("INSERT OR REPLACE INTO supplier_stock(upc, supplier, sku, stock, cost, ship, ts) VALUES (?,?,?,?,?,?,?)", rows)
        db.conn.commit()
    return len(rows)


def sources(db, upc, qty=1, channel=None):
    """Distributors that can ship this item now, cheapest landed cost first. Uses the same numbers the stores are
    shown (stock.detail): feed fresh, not paused, minus units already ordered since their feed was read."""
    from . import stock
    ensure(db)
    sups = {s["name"]: s for s in (db.get_setting("suppliers") or [])}
    usable = {x["name"]: x["usable"] for x in stock.detail(db, upc, channel=channel)["suppliers"]}   # allowed there
    rows = db.q("SELECT * FROM supplier_stock WHERE upc=? ORDER BY cost+ship", (str(upc),))
    return [dict(dict(r), stock=usable.get(r["supplier"], 0), conf=sups[r["supplier"]]) for r in rows
            if usable.get(r["supplier"], 0) >= int(qty)]


# ------------------------------------------------------------------ 1. intake
def intake(db, stores=None, since_days=14):
    """Every open order line from every connected store, saved once. Walmart lines are acknowledged."""
    from . import connectors, sellsites
    ensure(db)
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - since_days * 86400))
    added, errors = 0, []
    for ch, cname in CHANNELS.items():
        c = (stores or {}).get(ch) if stores is not None else connectors.get(cname)
        if not c or (stores is None and (not c.configured() or not sellsites.on(ch, db))) or not hasattr(c, "open_orders"):
            continue
        try:
            lines = c.open_orders(since)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{ch}: {str(e)[:120]}")
            continue
        acked = set()
        for ln in lines:
            if not ln.get("order_id") or not ln.get("line_id"):
                continue
            if db.one("SELECT id FROM orders WHERE channel=? AND order_id=? AND line_id=?", (ch, str(ln["order_id"]), str(ln["line_id"]))):
                continue
            now = time.time()
            db.x("""INSERT OR IGNORE INTO orders(channel, order_id, line_id, sku, upc, title, qty, price, ship_to, ship_by, method,
                    status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'new', ?, ?)""",
                 (ch, str(ln["order_id"]), str(ln["line_id"]), ln.get("sku"), upc_of(db, ln.get("sku")), (ln.get("title") or "")[:200],
                  int(ln.get("qty") or 1), float(ln.get("price") or 0), json.dumps(ln.get("ship_to") or {}),
                  _ts(ln.get("ship_by")) or now + DEFAULT_SHIP_BY, ln.get("method") or "Standard", now, now))
            added += 1
            if ch == "walmart" and ln.get("status_at_store") == "Created" and ln["order_id"] not in acked and hasattr(c, "acknowledge"):
                try:
                    c.acknowledge(ln["order_id"])
                    acked.add(ln["order_id"])
                except Exception as e:  # noqa: BLE001
                    errors.append(f"walmart acknowledge {ln['order_id']}: {str(e)[:80]}")
    if added:
        db.log("info", "orders", f"{added} new order line{'s' if added != 1 else ''} in")
    for e in errors:
        db.log("warn", "orders", e)
    return {"added": added, "errors": errors}


# ------------------------------------------------------------------ 2 + 3. route and place
def _po_text(o, sup, ref, ship):
    a = ship
    return (f"Purchase order {ref}\n\nPlease ship (blind / no invoice or prices in the box) to:\n{a.get('name', '')}\n{a.get('address1', '')}"
            f"{chr(10) + a['address2'] if a.get('address2') else ''}\n{a.get('city', '')}, {a.get('state', '')} {a.get('zip', '')}\n"
            f"{a.get('country', '')}{chr(10) + 'Phone: ' + a['phone'] if a.get('phone') else ''}\n\nItem: {o['title']}\nUPC: {o['upc']}\n"
            f"Your SKU: {sup.get('sku', '')}\nQuantity: {o['qty']}\nShipping: {o['method']} (must ship by "
            f"{time.strftime('%b %d', time.localtime(o['ship_by']))})\n\nPlease reply to this email with the carrier and tracking "
            f"number, quoting {ref}. Thank you,\nNorthvale Supply Co")


def _place_one(db, o, src, http=None, mail=None):
    """Order one line from one supplier. Returns (ok, supplier_order_id or error)."""
    conf, ref = src["conf"], f"NV-{o['id']}"
    ship = json.loads(o["ship_to"] or "{}")
    if not ship.get("address1") or not ship.get("zip"):
        return False, "no shipping address on the order"
    if conf.get("order_url"):                                   # the supplier's own order API
        from . import config
        from .connectors import _req
        h = {"Authorization": f"Bearer {config.secret(conf['auth_secret'])}"} if conf.get("auth_secret") else {}
        body = {"reference": ref, "po_number": ref, "blind_ship": True, "shipping_method": o["method"],
                "ship_to": ship, "items": [{"sku": src["sku"], "upc": o["upc"], "quantity": int(o["qty"])}]}
        r = (http or _req)("POST", conf["order_url"], h, body)
        oid = r.get("order_id") or r.get("orderId") or r.get("id") or r.get("order_number") or r.get("orderNumber") or ref
        return True, str(oid)
    if conf.get("order_email"):                                 # a purchase order by email from the owner's Gmail
        from . import gmail_composio
        ok, detail = (mail or gmail_composio.send)(conf["order_email"], f"Purchase order {ref} - blind ship", _po_text(o, src, ref, ship))
        return (True, ref) if ok else (False, f"email not sent: {str(detail)[:120]}")
    return False, f"{src['supplier']} has no order_url or order_email in Settings > Suppliers"


def place(db, http=None, mail=None, stores=None):
    """Every new line: cheapest supplier with stock; if one fails, the next. Nobody can -> cancel or ask the owner."""
    ensure(db)
    now, placed, problems = time.time(), 0, 0
    for o in db.q("SELECT * FROM orders WHERE status='new' AND next_try<=? ORDER BY ship_by LIMIT ?", (now, MAX_PER_RUN)):
        o = dict(o)
        if not o["upc"]:
            o["upc"] = upc_of(db, o["sku"])
        srcs = sources(db, o["upc"], o["qty"], o["channel"]) if o["upc"] else []
        err = "no supplier has it in stock" if o["upc"] else f"unknown item (sku {o['sku']})"
        for src in srcs:
            try:
                ok, res = _place_one(db, o, src, http, mail)
            except Exception as e:  # noqa: BLE001
                ok, res = False, f"{type(e).__name__}: {str(e)[:120]}"
            if ok:
                cost = round((src["cost"] + src["ship"]) * o["qty"], 2)
                db.x("UPDATE orders SET status='ordered', supplier=?, supplier_order=?, cost=?, upc=?, note='', updated=?, "
                     "placed_ts=? WHERE id=?", (src["supplier"], res, cost, o["upc"], now, now, o["id"]))
                _book_cost(db, o, cost, src["supplier"])
                _guard_profit(db, o, cost, stores)
                placed += 1
                break
            err = f"{src['supplier']}: {res}"
            if any(w in str(res).lower() for w in ("stock", "unavailable", "discontinued", "backorder", "not available")):
                from . import stock
                stock.out_of_stock(db, o["upc"], src["supplier"], str(res)[:120])   # every store follows now
        else:
            problems += 1
            _problem(db, o, err, stores)
    if placed or problems:
        db.log("info" if not problems else "warn", "orders", f"ordered {placed} from suppliers" + (f", {problems} need attention" if problems else ""))
    sync_after_orders(db, stores)
    return {"placed": placed, "problems": problems}


def _problem(db, o, err, stores=None):
    """Retry with back-off; close to the ship-by time with nobody able to ship -> cancel (Walmart) or ask the owner."""
    now, att = time.time(), int(o["attempts"] or 0) + 1
    left = (o["ship_by"] or now) - now
    if left < CANCEL_WINDOW and "stock" in err:
        if o["channel"] == "walmart" and _cancel(db, o, stores):
            return
        _ask(db, o, f"Can't fill {o['channel']} order {o['order_id']} ({o['title'][:40]}): {err}. Cancel it in Seller Hub or find stock.")
        db.x("UPDATE orders SET status='problem', note=?, attempts=?, updated=? WHERE id=?", (err[:300], att, now, o["id"]))
        return
    db.x("UPDATE orders SET note=?, attempts=?, next_try=?, updated=? WHERE id=?",
         (err[:300], att, now + RETRY[min(att - 1, len(RETRY) - 1)], now, o["id"]))
    if att == 3:
        _ask(db, o, f"Order {o['order_id']} on {o['channel']} ({o['title'][:40]}) can't be placed yet: {err}")


def _cancel(db, o, stores=None):
    from . import connectors
    c = (stores or {}).get(o["channel"]) if stores is not None else connectors.get(CHANNELS[o["channel"]])
    try:
        c.cancel(o["order_id"], [o["line_id"]])
        db.x("UPDATE orders SET status='cancelled', note='no supplier stock before the ship-by time', updated=? WHERE id=?", (time.time(), o["id"]))
        db.log("warn", "orders", f"cancelled {o['channel']} {o['order_id']} line {o['line_id']}: nobody had it in stock")
        _ask(db, o, f"Cancelled {o['title'][:40]} on {o['channel']} (no supplier stock). The buyer was refunded by the store.", minutes=1)
        return True
    except Exception as e:  # noqa: BLE001
        db.log("warn", "orders", f"cancel failed for {o['order_id']}: {str(e)[:120]}")
        return False


def _ask(db, o, title, minutes=5):
    tasks = db.get_setting("_human_tasks") or []
    if any(t.get("order") == o["id"] and not t.get("done") and t.get("title") == title[:160] for t in tasks):
        return
    tasks.append({"kind": "order", "order": o["id"], "title": title[:160], "minutes": minutes, "done": False})
    db.set_setting("_human_tasks", tasks[-500:])
    try:
        from . import notify
        notify.send("MIDAS order needs you", title[:200], priority=4, tags=("package",))
    except Exception:  # noqa: BLE001
        pass


def _book_cost(db, o, cost, supplier):
    if cost > 0:
        pid = None
        if str(o["sku"] or "").startswith("ml-") and o["sku"][3:].isdigit():
            pid = int(o["sku"][3:])
        db.insert("ledger", ts=time.time(), product_id=pid, kind="cogs", amount=cost, simulated=0,
                  note=f"{supplier} for {o['channel']} order {o['order_id']} ({o['title'][:40]})")


def _guard_profit(db, o, cost, stores=None):
    """Sold for less than it costs (fees included): pause that item on every store until the price is fixed."""
    from . import hub
    fee = hub.FEES.get({"walmart": "Walmart", "ebay": "eBay", "amazon": "Amazon"}[o["channel"]], (0.15, 0))
    proceeds = o["price"] - o["price"] * fee[0] - fee[1]
    if proceeds < cost:
        from . import restock
        with restock._LOCK:
            q = db.get_setting("restock_targets") or []
            for t in q:
                if str(t.get("upc")) == str(o["upc"]):
                    t["loss_paused"] = True                 # stock sync keeps it at 0 until the owner fixes the price
            db.set_setting("restock_targets", q)
        set_everywhere(db, o["upc"], 0, stores)
        db.log("warn", "orders", f"{o['title'][:40]} sold at a loss (${proceeds:.2f} in, ${cost:.2f} out): paused on every store")
        _ask(db, o, f"{o['title'][:40]} lost ${cost - proceeds:.2f} on order {o['order_id']}; it's paused everywhere. Raise its price or drop it.")


# ------------------------------------------------------------------ 4. tracking
def find_tracking(text):
    """(carrier, number) from any text (an email, an API answer), or (None, None)."""
    t = str(text or "")
    for carrier, rx in CARRIERS:
        m = rx.search(t)
        if m and (carrier != "DHL" or "dhl" in t.lower()) and (carrier != "FedEx" or "fedex" in t.lower()):
            return carrier, m.group(0)
    return None, None


def track(db, http=None, search=None):
    """Ordered lines -> tracking from the supplier's API or its Gmail reply."""
    ensure(db)
    sups = {s["name"]: s for s in (db.get_setting("suppliers") or [])}
    got = 0
    for o in db.q("SELECT * FROM orders WHERE status='ordered' AND next_try<=? LIMIT ?", (time.time(), MAX_PER_RUN)):
        o, conf = dict(o), sups.get(o["supplier"], {})
        carrier = num = None
        try:
            if conf.get("status_url"):
                from . import config
                from .connectors import _req
                h = {"Authorization": f"Bearer {config.secret(conf['auth_secret'])}"} if conf.get("auth_secret") else {}
                r = (http or _req)("GET", conf["status_url"].replace("{order_id}", str(o["supplier_order"])).replace("{reference}", f"NV-{o['id']}"), h, None)
                num = r.get("tracking_number") or r.get("trackingNumber") or (r.get("tracking") or {}).get("number")
                carrier = r.get("carrier") or (r.get("tracking") or {}).get("carrier")
                if not num:
                    carrier, num = find_tracking(json.dumps(r))
            elif conf.get("order_email"):
                from . import gmail_composio
                ok, res = (search or gmail_composio.execute)("GMAIL_FETCH_EMAILS", {"query": f'"NV-{o["id"]}" newer_than:{TRACK_LOOKBACK_DAYS}d', "max_results": 5})
                if ok:
                    carrier, num = find_tracking(json.dumps(res))
        except Exception as e:  # noqa: BLE001
            db.x("UPDATE orders SET note=?, next_try=? WHERE id=?", (f"tracking check: {str(e)[:120]}", time.time() + 1800, o["id"]))
            continue
        if num:
            add_tracking(db, o["id"], carrier or "Other", num)
            got += 1
        else:
            db.x("UPDATE orders SET next_try=? WHERE id=?", (time.time() + 1800, o["id"]))
    return {"tracking": got}


def add_tracking(db, order_row_id, carrier, number):
    """The owner (console) or a supplier gave a tracking number."""
    ensure(db)
    carrier = {"ups": "UPS", "usps": "USPS", "fedex": "FedEx", "dhl": "DHL"}.get(str(carrier).lower(), carrier)
    db.x("UPDATE orders SET status='shipped', carrier=?, tracking=?, next_try=0, updated=? WHERE id=? AND status IN ('ordered','problem','new')",
         (carrier, str(number).strip(), time.time(), int(order_row_id)))
    return {"ok": True}


# ------------------------------------------------------------------ 5. confirm to the store
def confirm(db, stores=None):
    from . import connectors
    ensure(db)
    done = 0
    rows = [dict(r) for r in db.q("SELECT * FROM orders WHERE status='shipped' AND next_try<=? LIMIT ?", (time.time(), MAX_PER_RUN))]
    by_order = {}
    for o in rows:
        by_order.setdefault((o["channel"], o["order_id"], o["carrier"], o["tracking"]), []).append(o)
    for (ch, oid, carrier, num), lines in by_order.items():
        c = (stores or {}).get(ch) if stores is not None else connectors.get(CHANNELS[ch])
        try:
            c.ship(oid, [l["line_id"] for l in lines], carrier, num, qty_by_line={l["line_id"]: l["qty"] for l in lines},
                   method=lines[0]["method"], url=TRACK_URL.get(carrier, "").format(num) or None)
            for l in lines:
                db.x("UPDATE orders SET status='confirmed', updated=? WHERE id=?", (time.time(), l["id"]))
            done += len(lines)
        except Exception as e:  # noqa: BLE001
            for l in lines:
                att = int(l["attempts"] or 0) + 1
                db.x("UPDATE orders SET note=?, attempts=?, next_try=? WHERE id=?",
                     (f"tracking upload: {str(e)[:120]}", att, time.time() + RETRY[min(att - 1, len(RETRY) - 1)], l["id"]))
    if done:
        db.log("info", "orders", f"{done} shipment{'s' if done != 1 else ''} confirmed with tracking")
    return {"confirmed": done}


# ------------------------------------------------------------------ 7. stock on every store
def _tmap(db):
    return {str(t.get("upc")): t for t in (db.get_setting("restock_targets") or [])}


def set_everywhere(db, upc, qty, stores=None, tmap=None):
    """One item's sellable quantity on every store it's listed on (rs-<UPC> SKUs). tmap: the targets, read once."""
    from . import connectors
    sku, n = f"rs-{upc}", 0
    t = (tmap if tmap is not None else _tmap(db)).get(str(upc)) or {}
    for ch, cname in CHANNELS.items():
        c = (stores or {}).get(ch) if stores is not None else connectors.get(cname)
        if not c or (stores is None and not c.configured()):
            continue
        try:
            if ch == "walmart" and t.get("status") in ("listed", "live") and hasattr(c, "set_inventory"):
                c.set_inventory(sku, qty); n += 1
            elif ch == "ebay" and t.get("ebay_offer") and hasattr(c, "set_quantities"):
                c.set_quantities([{"sku": sku, "offer_id": t["ebay_offer"], "quantity": qty}]); n += 1
            elif ch == "amazon" and t.get("amazon_sku") and hasattr(c, "set_quantity"):
                c.set_quantity(sku, qty); n += 1
        except Exception as e:  # noqa: BLE001
            db.log("warn", "orders", f"stock update on {ch} for {upc} failed: {str(e)[:100]}")
    return n


def sync_after_orders(db, stores=None):
    """Items sold or ordered since the last run: every store's count follows right away (stock.push)."""
    from . import stock
    last = float(db.get_setting("_orders_stock_ts") or 0)
    now = time.time()
    upcs = [r["upc"] for r in db.q("SELECT DISTINCT upc FROM orders WHERE updated>? AND upc!=''", (last,))]
    if upcs:
        stock.push(db, upcs=upcs, stores=stores)
    db.set_setting("_orders_stock_ts", now)


# ------------------------------------------------------------------ the loop + the console
def tick(db, stores=None, http=None, mail=None, search=None):
    """One pass. Cheap when there's nothing to do (a few indexed queries)."""
    ensure(db)
    out = {"intake": intake(db, stores)}
    out["place"] = place(db, http, mail, stores)
    out["track"] = track(db, http, search)
    out["confirm"] = confirm(db, stores)
    late = db.q("SELECT id, channel, order_id, title, ship_by FROM orders WHERE status IN ('new','ordered') AND ship_by<?",
                (time.time() + LATE_ALERT,))
    for o in late:
        _ask(db, dict(o, attempts=0), f"{o['channel']} order {o['order_id']} ({o['title'][:40]}) must ship within {LATE_ALERT // 3600} hours and has no tracking yet")
    return out


def board(db, limit=200):
    """For the console: every order line, newest first, plus counts by stage."""
    ensure(db)
    rows = [dict(r) for r in db.q("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (int(limit),))]
    for r in rows:
        a = json.loads(r.pop("ship_to") or "{}")
        r["ship_to"] = f"{a.get('name') or ''}, {a.get('city') or ''} {a.get('state') or ''}".strip(", ")
        r["track_url"] = TRACK_URL.get(r.get("carrier") or "", "").format(r["tracking"]) if r.get("tracking") else ""
        r["late"] = r["status"] in ("new", "ordered") and (r["ship_by"] or 0) < time.time()
    counts = {s: 0 for s in STATES}
    for r in db.q("SELECT status, COUNT(*) n FROM orders GROUP BY status"):
        counts[r["status"]] = r["n"]
    return {"orders": rows, "counts": counts, "ts": time.time()}
