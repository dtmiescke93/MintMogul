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

from .db import trim_tasks

STATES = ("new", "placing", "ordered", "shipped", "confirmed", "cancelled", "problem")
RETRY = (300, 900, 1800, 3600, 7200, 14400)       # seconds between attempts
MAX_PER_RUN = 300
CANCEL_WINDOW = 12 * 3600      # no distributor can ship and the ship-by is this close: cancel the line (Walmart) / ask
LATE_ALERT = 6 * 3600          # ship-by this close with no tracking: Needs you + phone alert
TRACK_LOOKBACK_DAYS = 21       # how far back the distributor's tracking emails are searched
BATCH_DAYS = 3                 # one shared Gmail search covers replies this recent
DEFAULT_SHIP_BY = 2 * 86400    # when a store gives no ship-by date
EMAIL_DAILY_MAX = 400          # purchase orders by email per day (Gmail's sending limit is 500/day; 2,000 on Workspace)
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
    created REAL, updated REAL, simulated INTEGER DEFAULT 0, placed_ts REAL DEFAULT 0, tried TEXT DEFAULT '',
    shipped_ts REAL DEFAULT 0,
    UNIQUE(channel, order_id, line_id)
);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status, next_try);
CREATE TABLE IF NOT EXISTS supplier_stock (
    upc TEXT, supplier TEXT, sku TEXT, stock INTEGER, cost REAL, ship REAL, ts REAL, map REAL DEFAULT 0,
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
        scols = {dict(r)["name"] for r in db.q("PRAGMA table_info(supplier_stock)")}
        if "map" not in scols:                      # brand's minimum advertised price, from the feed
            db.x("ALTER TABLE supplier_stock ADD COLUMN map REAL DEFAULT 0")
        if not db.get_setting("_cogs_sign_fixed"):  # once: order costs were booked as + (profit went up); now money out
            db.x("UPDATE ledger SET amount=-amount WHERE kind='cogs' AND note LIKE 'NV-%'")
            db.set_setting("_cogs_sign_fixed", True)
        if "data_ts" not in {r["name"] for r in db.q("PRAGMA table_info(supplier_stock)")}:
            db.x("ALTER TABLE supplier_stock ADD COLUMN data_ts REAL DEFAULT 0")
        if "handled" not in cols:                   # the owner dealt with it by hand: the self-check leaves it alone
            db.x("ALTER TABLE orders ADD COLUMN handled INTEGER DEFAULT 0")
        if "sending" not in cols:                   # the distributor a send is in flight to (survives a crash)
            db.x("ALTER TABLE orders ADD COLUMN sending TEXT DEFAULT ''")
        if "shipped_ts" not in cols:                # when the tracking came in (late-shipment rate)
            db.x("ALTER TABLE orders ADD COLUMN shipped_ts REAL DEFAULT 0")
        if "tried" not in cols:                     # distributors that refused this line (never asked again)
            db.x("ALTER TABLE orders ADD COLUMN tried TEXT DEFAULT ''")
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
             float(i.get("cost") or 0), float(i.get("ship") or 0), now, float(i.get("map") or 0))
            for name, items in feeds.items() for i in items if i.get("upc")]
    with db.lock:
        # ts = when we read it (freshness); data_ts = when their number last changed. Orders placed after data_ts are
        # held back from the count, so re-reading an unchanged file never brings back units we already sold.
        db.conn.executemany("""INSERT INTO supplier_stock(upc, supplier, sku, stock, cost, ship, ts, map, data_ts)
                               VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(upc, supplier) DO UPDATE SET sku=excluded.sku,
                               cost=excluded.cost, ship=excluded.ship, ts=excluded.ts, map=excluded.map,
                               data_ts=CASE WHEN supplier_stock.stock=excluded.stock AND supplier_stock.data_ts>0
                                            THEN supplier_stock.data_ts ELSE excluded.ts END,
                               stock=excluded.stock""", [r + (r[6],) for r in rows])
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
    oldest = (db.one("SELECT MIN(created) m FROM orders WHERE status IN ('new','placing','ordered','problem')") or {})["m"]
    start = time.time() - since_days * 86400
    if oldest:                                  # still open after 14 days: keep watching it (a cancel must be seen)
        start = max(min(start, float(oldest) - 3600), time.time() - 90 * 86400)
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start))
    added, errors, cancelled = 0, [], 0
    for ch, cname in CHANNELS.items():
        c = (stores or {}).get(ch) if stores is not None else connectors.get(cname)
        if not c or (stores is None and (not c.configured() or not sellsites.on(ch, db))) or not hasattr(c, "open_orders"):
            continue
        try:
            if ch == "amazon":                  # saved orders aren't fetched again (Amazon's tight per-order limits)
                known = {}
                for r in db.q("SELECT order_id, line_id, status FROM orders WHERE channel='amazon' AND created>?",
                              (time.time() - 100 * 86400,)):
                    lines_ = known.setdefault(r["order_id"], [])      # known even when every line is done
                    if r["status"] not in ("confirmed", "shipped", "cancelled"):
                        lines_.append(r["line_id"])                   # only open lines come back for re-checks
                lines = c.open_orders(since, known=known)
            else:
                lines = c.open_orders(since)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{ch}: {str(e)[:120]}")
            continue
        acked = set()
        for ln in lines:
            if not ln.get("order_id") or not ln.get("line_id"):
                continue
            have = db.one("SELECT * FROM orders WHERE channel=? AND order_id=? AND line_id=?", (ch, str(ln["order_id"]), str(ln["line_id"])))
            if ln.get("cancelled"):
                if have:
                    cancelled += _store_cancelled(db, dict(have))
                continue                              # a cancelled line never becomes an order
            if ln.get("cancel_requested"):                # the buyer asked to cancel; the store hasn't decided yet
                if not have:
                    now = time.time()
                    db.x("""INSERT OR IGNORE INTO orders(channel, order_id, line_id, sku, upc, title, qty, price, ship_to, ship_by,
                            method, status, created, updated, next_try) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'new', ?, ?, ?)""",
                         (ch, str(ln["order_id"]), str(ln["line_id"]), ln.get("sku"), upc_of(db, ln.get("sku")),
                          (ln.get("title") or "")[:200], int(ln.get("qty") or 1), float(ln.get("price") or 0),
                          json.dumps(ln.get("ship_to") or {}), _ts(ln.get("ship_by")) or now + DEFAULT_SHIP_BY,
                          ln.get("method") or "Standard", now, now, now + 6 * 3600))
                    have = db.one("SELECT * FROM orders WHERE channel=? AND order_id=? AND line_id=?",
                                  (ch, str(ln["order_id"]), str(ln["line_id"])))
                    _store_sold(db, ch, ln)
                h = dict(have)
                if h["status"] == "new":
                    db.x("UPDATE orders SET next_try=? WHERE id=?", (time.time() + 6 * 3600, h["id"]))   # not ordered meanwhile
                _ask(db, h, f"The buyer asked to cancel {ch} order {ln['order_id']} ({h['title'][:40]}). Accept the cancel "
                            f"request on {ch.title()}" + (" (it isn't ordered yet, so nothing ships)." if h["status"] == "new"
                                                          else f"; MIDAS will tell {h.get('supplier')} once it's cancelled."))
                continue
            if have:
                h = dict(have)
                nq = int(ln.get("qty") or h["qty"] or 1)
                if 0 < nq < int(h["qty"] or 1) and h["status"] not in ("cancelled", "shipped", "confirmed"):
                    db.x("UPDATE orders SET qty=?, updated=? WHERE id=?", (nq, time.time(), h["id"]))
                    if h["status"] in ("ordered", "placing", "problem"):
                        _ask(db, h, f"{ch} lowered order {ln['order_id']} ({h['title'][:40]}) from quantity {h['qty']} to {nq}. "
                                    f"Tell {h.get('supplier') or 'the distributor'} to ship {nq} on NV-{h['id']}.")
                    h["qty"] = nq
                rt = db.get_setting("_retrack") or {}
                if h["status"] == "confirmed" and h["tracking"] and time.time() - (h["updated"] or 0) > 2 * 3600 \
                        and rt.get(str(h["id"]), 0) >= 3:
                    _ask(db, h, f"{ch} order {h['order_id']} still shows unshipped after 3 tracking uploads. "
                                f"Add {h['carrier']} {h['tracking']} in the store yourself.")
                elif h["status"] == "confirmed" and h["tracking"] and time.time() - (h["updated"] or 0) > 2 * 3600:
                    # we sent tracking 2+ hours ago but the store still lists it as unshipped: send it again
                    rt[str(h["id"])] = rt.get(str(h["id"]), 0) + 1
                    db.set_setting("_retrack", dict(list(rt.items())[-2000:]))
                    db.x("UPDATE orders SET status='shipped', attempts=0, next_try=0, note=?, updated=? WHERE id=?",
                         ("the store didn't take the tracking; sending it again", time.time(), h["id"]))
                    db.log("warn", "orders", f"{ch} order {h['order_id']} still shows unshipped; re-sending tracking")
                if ch == "walmart" and ln.get("status_at_store") == "Created" and ln["order_id"] not in acked \
                        and hasattr(c, "acknowledge"):          # an earlier acknowledge didn't take: Walmart needs it
                    try:
                        c.acknowledge(ln["order_id"])
                        acked.add(ln["order_id"])
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"walmart acknowledge {ln['order_id']}: {str(e)[:80]}")
                continue
            now = time.time()
            db.x("""INSERT OR IGNORE INTO orders(channel, order_id, line_id, sku, upc, title, qty, price, ship_to, ship_by, method,
                    status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'new', ?, ?)""",
                 (ch, str(ln["order_id"]), str(ln["line_id"]), ln.get("sku"), upc_of(db, ln.get("sku")), (ln.get("title") or "")[:200],
                  int(ln.get("qty") or 1), float(ln.get("price") or 0), json.dumps(ln.get("ship_to") or {}),
                  _ts(ln.get("ship_by")) or now + DEFAULT_SHIP_BY, ln.get("method") or "Standard", now, now))
            added += 1
            _store_sold(db, ch, ln)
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
    return {"added": added, "errors": errors, "cancelled": cancelled}


def _store_sold(db, ch, ln):
    """The store lowered its own count on this sale: mirror it so the next push tops it back up."""
    u = upc_of(db, ln.get("sku"))
    if u:
        try:
            from . import stock
            stock.ensure(db)
            db.x("UPDATE store_qty SET qty=MAX(0, qty-?) WHERE upc=? AND channel=? AND qty IS NOT NULL",
                 (int(ln.get("qty") or 1), str(u), ch))
        except Exception:  # noqa: BLE001
            pass


def _store_cancelled(db, o):
    """The buyer (or the store) cancelled a line. Not ordered yet: it never is. Ordered, not shipped: the distributor
    is told to cancel (email) or the owner is (order API). Revenue booked for it comes back out. Shipped: nothing to
    stop (that's a return). -> 1 if handled now."""
    if o["status"] in ("cancelled", "shipped", "confirmed"):
        return 0
    now = time.time()
    note = "cancelled on the store before it was ordered"
    if o["status"] in ("ordered",) or (o["status"] in ("problem", "placing") and (o.get("supplier_order") or o.get("sending"))):
        who = o.get("supplier") or o.get("sending") or ""
        sup = {x["name"]: x for x in (db.get_setting("suppliers") or [])}.get(who, {})
        o = dict(o, supplier=who)
        ref = f"NV-{o['id']}"
        sent = False
        if sup.get("order_email"):
            try:
                from . import gmail_composio
                sent, _ = gmail_composio.send(sup["order_email"], f"CANCEL purchase order {ref}", verbatim=True, body=
                                              f"Please cancel purchase order {ref} (your order {o.get('supplier_order') or ref}): "
                                              f"{o['title']}, UPC {o['upc']}, quantity {o['qty']}. The buyer cancelled. "
                                              f"Please do not ship it, and reply to confirm.\n\nThank you,\nNorthvale Supply Co")
            except Exception:  # noqa: BLE001
                sent = False
        note = (f"buyer cancelled after it was ordered: cancel request emailed to {o['supplier']}" if sent else
                f"buyer cancelled after it was ordered from {o.get('supplier')}")
        if not sent:
            _ask(db, o, f"Buyer cancelled {o['channel']} order {o['order_id']} ({o['title'][:40]}) after MIDAS ordered it. "
                        f"Cancel {ref} with {o.get('supplier')} so it doesn't ship.")
    db.x("UPDATE orders SET status='cancelled', note=?, updated=? WHERE id=?", (note, now, o["id"]))
    _reverse_revenue(db, o)
    db.log("warn", "orders", f"{o['channel']} order {o['order_id']} line {o['line_id']}: {note}")
    return 1


def _reverse_revenue(db, o):
    """Take a cancelled line back out of revenue, once, at the amount it was booked at, and only if it was booked
    (a line the store had already dropped before the sale was synced was never counted)."""
    from . import sales_sync
    ch, oid = o["channel"], o["order_id"]
    key = next((k for k in (f"{ch}:{ch}-{oid}", f"{ch}:{oid}") if sales_sync.booked(db, k)), None)   # "<store>:<store>-<order>"
    if not key:
        return
    done = db.get_setting("_lines_reversed") or []
    mark = f"{o['channel']}:{o['order_id']}:{o['line_id']}"
    if mark in done:
        return
    amt = sales_sync.line_booked(db, key, o["line_id"])
    if amt is None:                                   # no per-line detail for this sale: its list price
        amt = round(float(o["price"] or 0), 2)
    if amt <= 0:
        return
    pid = sales_sync.match_product(db, o["title"])
    db.book(pid or 0, "revenue", -round(amt, 2), simulated=False, note=f"{o['channel']} cancelled: {(o['title'] or '')[:60]}")
    if pid:
        db.x("UPDATE products SET revenue=revenue-?, orders=MAX(0, orders-?) WHERE id=?", (round(amt, 2), int(o["qty"] or 1), pid))
    sales_sync.line_reversed(db, key, o["line_id"])
    db.set_setting("_lines_reversed", (done + [mark])[-5000:])


# ------------------------------------------------------------------ 2 + 3. route and place
SELLER = "Northvale Supply Co"


def _central_day(ts):
    """A deadline as a calendar day that is never later than the store's: the day of (deadline - 1 s) in US Pacific,
    the latest US zone (Amazon's 07:59:59Z = 11:59:59 pm Pacific the day before)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(float(ts) - 1, ZoneInfo("America/Los_Angeles")).strftime("%b %d")


def _po_text(o, sup, ref, ship):
    """A purchase order that keeps every store's drop-ship rules: we are the only seller of record (Walmart, Amazon,
    eBay), nothing in or on the box names the distributor or shows its prices or promotions, tracking only once the
    carrier has the package, and the ship-by date the store gave us."""
    a = ship
    return (f"Purchase order {ref}\n\n"
            f"Please ship to:\n{a.get('name', '')}\n{a.get('address1', '')}"
            f"{chr(10) + a['address2'] if a.get('address2') else ''}\n{a.get('city', '')}, {a.get('state', '')} {a.get('zip', '')}\n"
            f"{a.get('country', '')}{chr(10) + 'Phone: ' + a['phone'] if a.get('phone') else ''}\n\n"
            f"Item: {o['title']}\nUPC: {o['upc']}\nYour SKU: {sup.get('sku', '')}\nQuantity: {o['qty']}\n"
            f"Shipping: {o['method']}, must be handed to the carrier by {_central_day(o['ship_by'])}\n\n"
            f"Please blind drop-ship:\n"
            f"- {SELLER} is the seller. If you include a packing slip it must show {SELLER} as the seller, or no seller.\n"
            f"- No invoices, prices, your company name or logo, inserts or promotional material in or on the box.\n"
            f"- Plain or manufacturer packaging only (no other retailer's boxes or slips).\n\n"
            f"Please reply to this email with the carrier and tracking number once the carrier has the package, quoting "
            f"{ref}. If you can't ship it by that date, reply right away so we can tell the buyer.\n\nThank you,\n{SELLER}")


class Unsure(Exception):
    """The order request may or may not have reached the distributor (timeout, server error). Never re-sent or sent to
    another distributor automatically: that could ship it twice."""


def _place_one(db, o, src, http=None, mail=None):
    """Order one line from one supplier. Returns (ok, supplier_order_id or error)."""
    conf, ref = src["conf"], f"NV-{o['id']}"
    ship = json.loads(o["ship_to"] or "{}")
    if not ship.get("address1") or not ship.get("zip"):
        return False, "no shipping address on the order"
    if conf.get("order_url"):                                   # the supplier's own order API
        import urllib.error
        from . import config
        from .connectors import _req
        h = {"Authorization": f"Bearer {config.secret(conf['auth_secret'])}"} if conf.get("auth_secret") else {}
        h["Idempotency-Key"] = ref                              # a repeat of the same PO is the same order
        body = {"reference": ref, "po_number": ref, "blind_ship": True, "shipping_method": o["method"],
                "ship_to": ship, "items": [{"sku": src["sku"], "upc": o["upc"], "quantity": int(o["qty"])}]}
        try:
            r = (http or _req)("POST", conf["order_url"], h, body)
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code not in (408, 409, 425, 429):
                try:
                    why = e.read().decode()[:200]
                except Exception:  # noqa: BLE001
                    why = ""
                return False, f"refused ({e.code}) {why}"
            raise Unsure(f"order request got HTTP {e.code}")
        except Exception as e:  # noqa: BLE001  (timeout, connection reset: it may or may not have been placed)
            raise Unsure(f"{type(e).__name__}: {str(e)[:100]}")
        r = r if isinstance(r, dict) else {}
        status = str(r.get("status") or r.get("state") or "").lower()
        if r.get("error") or r.get("errors") or r.get("success") is False or status in (
                "failed", "rejected", "error", "declined", "cancelled", "canceled", "out_of_stock", "backordered"):
            return False, f"refused: {json.dumps(r)[:200]}"
        oid = r.get("order_id") or r.get("orderId") or r.get("id") or r.get("order_number") or r.get("orderNumber") or ref
        return True, str(oid)
    if conf.get("order_email"):                                 # a purchase order by email from the owner's Gmail
        from . import gmail_composio
        day0 = time.time() - 86400                          # Gmail's limit is a rolling 24 hours, not a calendar day
        sent_today = dict(db.one("SELECT COUNT(*) n FROM orders WHERE placed_ts>=? AND supplier_order LIKE 'NV-%'", (day0,)))["n"]
        if sent_today >= EMAIL_DAILY_MAX:
            return False, f"today's {EMAIL_DAILY_MAX} order emails are sent (Gmail's daily limit); it goes out tomorrow"
        try:
            send = mail or (lambda to, subj, body: gmail_composio.send(to, subj, body, verbatim=True))
            ok, detail = send(conf["order_email"], f"Purchase order {ref} - blind ship", _po_text(o, src, ref, ship))
        except Exception as e:  # noqa: BLE001
            raise Unsure(f"email {type(e).__name__}: {str(e)[:100]}")
        if not ok and re.search(r"timed? ?out|reset by|closed|disconnect|incomplete ?read|HTTP Error 5\d\d|broken pipe", str(detail), re.I):
            raise Unsure(f"email: {str(detail)[:100]}")      # it may have gone out before the connection dropped
        return (True, ref) if ok else (False, f"email not sent: {str(detail)[:120]}")
    return False, f"{src['supplier']} has no order_url or order_email in Settings > Suppliers"


def place(db, http=None, mail=None, stores=None):
    """Every new line: cheapest supplier with stock; if one fails, the next. Nobody can -> cancel or ask the owner."""
    ensure(db)
    now, placed, problems = time.time(), 0, 0
    for o in db.q("SELECT * FROM orders WHERE status='placing' AND updated<?", (now - 600,)):   # a pass died mid-order
        o = dict(o)
        db.x("UPDATE orders SET status='problem', supplier=COALESCE(NULLIF(sending,''), supplier), note=?, updated=? WHERE id=?",
             ("MIDAS stopped while placing this" + (f" with {o['sending']}" if o.get("sending") else "")
              + "; it may or may not have reached the distributor", now, o["id"]))
        _ask(db, o, f"Order NV-{o['id']} ({o['title'][:40]}) was interrupted while being placed. Check with the distributor "
                    f"before re-sending (Orders > Try again), so it can't ship twice.")
    for o in db.q("SELECT * FROM orders WHERE status='new' AND next_try<=? ORDER BY ship_by LIMIT ?", (now, MAX_PER_RUN)):
        o = dict(o)
        with db.lock:                                 # claim it: a line is only ever being placed by one pass
            cur = db.conn.execute("UPDATE orders SET status='placing', updated=? WHERE id=? AND status='new'", (now, o["id"]))
            db.conn.commit()
        if cur.rowcount != 1:
            continue
        if not o["upc"]:
            o["upc"] = upc_of(db, o["sku"])
        tried = [x for x in (o.get("tried") or "").split("|") if x]
        srcs = [x for x in (sources(db, o["upc"], o["qty"], o["channel"]) if o["upc"] else []) if x["supplier"] not in tried]
        err = "no supplier has it in stock" if o["upc"] else f"unknown item (sku {o['sku']})"
        unsure = False
        for src in srcs:
            db.x("UPDATE orders SET sending=? WHERE id=?", (src["supplier"], o["id"]))   # survives a crash mid-send
            try:
                ok, res = _place_one(db, o, src, http, mail)
            except Unsure as e:
                db.x("UPDATE orders SET status='ordered', supplier=?, supplier_order=?, placed_ts=?, updated=?, note=? WHERE id=?",
                     (src["supplier"], f"NV-{o['id']}", now, now, f"not confirmed: {e}. MIDAS is checking with {src['supplier']}",
                      o["id"]))
                _ask(db, o, f"Order NV-{o['id']} to {src['supplier']} may not have gone through ({e}). Check with them; "
                            f"MIDAS won't re-send it, so it can't ship twice.")
                unsure = True
                break
            except Exception as e:  # noqa: BLE001
                ok, res = False, f"{type(e).__name__}: {str(e)[:120]}"
            if ok:
                cost = round(src["cost"] * o["qty"] + src["ship"], 2)        # their shipping: once per package
                db.x("UPDATE orders SET status='ordered', supplier=?, supplier_order=?, cost=?, upc=?, note='', updated=?, "
                     "placed_ts=?, sending='' WHERE id=?", (src["supplier"], res, cost, o["upc"], now, now, o["id"]))
                _book_cost(db, o, cost, src["supplier"])
                _guard_profit(db, o, cost, stores)
                placed += 1
                break
            err = f"{src['supplier']}: {res}"
            tried.append(src["supplier"])
            db.x("UPDATE orders SET tried=?, sending='' WHERE id=?", ("|".join(tried), o["id"]))   # a clear no
            if any(w in str(res).lower() for w in ("stock", "unavailable", "discontinued", "backorder", "not available")):
                from . import stock
                stock.out_of_stock(db, o["upc"], src["supplier"], str(res)[:120])   # every store follows now
        else:
            if not unsure:
                problems += 1
                _problem(db, o, err, stores)
        db.x("UPDATE orders SET status='new' WHERE id=? AND status='placing'", (o["id"],))   # not placed: waits for a retry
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
        c.cancel(o["order_id"], [o["line_id"]], qty_by_line={o["line_id"]: int(o["qty"] or 1)})
        db.x("UPDATE orders SET status='cancelled', note='no supplier stock before the ship-by time', updated=? WHERE id=?", (time.time(), o["id"]))
        _reverse_revenue(db, o)
        db.log("warn", "orders", f"cancelled {o['channel']} {o['order_id']} line {o['line_id']}: nobody had it in stock")
        _ask(db, o, f"Cancelled {o['title'][:40]} on {o['channel']} (no supplier stock). The buyer was refunded by the store.", minutes=1)
        return True
    except Exception as e:  # noqa: BLE001
        db.log("warn", "orders", f"cancel failed for {o['order_id']}: {str(e)[:120]}")
        return False


def _ask(db, o, title, minutes=5):
    with db.lock:                                     # read-modify-write of the task list: threads can't lose one
        tasks = db.get_setting("_human_tasks") or []
        if any(t.get("order") == o["id"] and t.get("title") == title[:160] for t in tasks[-500:]):
            return                                    # asked once already (open or marked done): no repeats
        tasks.append({"kind": "order", "order": o["id"], "title": title[:160], "minutes": minutes, "done": False})
        db.set_setting("_human_tasks", trim_tasks(tasks))
    try:
        from . import notify
        notify.send("MIDAS order needs you", title[:200], priority=4, tags=("package",))
    except Exception:  # noqa: BLE001
        pass


def _book_cost(db, o, cost, supplier):
    if cost:                                          # negative: an order the distributor declined, taken back out
        pid = None
        if str(o["sku"] or "").startswith("ml-") and o["sku"][3:].isdigit():
            pid = int(o["sku"][3:])
        db.insert("ledger", ts=time.time(), product_id=pid, kind="cogs", amount=-cost, simulated=0,   # money out
                  note=f"NV-{o['id']} {supplier} for {o['channel']} order {o['order_id']} ({o['title'][:40]})")


def _guard_profit(db, o, cost, stores=None):
    """Sold for less than it costs (fees included): pause that item on every store until the price is fixed."""
    from . import hub
    fee = hub.FEES.get({"walmart": "Walmart", "ebay": "eBay", "amazon": "Amazon"}[o["channel"]], (0.15, 0))
    proceeds = o["price"] - o["price"] * fee[0] - fee[1]
    t0 = next((t for t in db.get_setting("restock_targets") or [] if str(t.get("upc")) == str(o["upc"])), {})
    if proceeds < cost and t0.get("owner_price"):          # the owner chose this price knowingly: told, not overruled
        _ask(db, o, f"{o['title'][:40]} sold at your price and lost ${cost - proceeds:.2f} on order {o['order_id']}.")
        return
    if proceeds < cost:
        from . import stock
        stock.pause_for_loss(db, o["upc"])                  # kept at 0 everywhere until the owner fixes the price
        set_everywhere(db, o["upc"], 0, stores)
        db.log("warn", "orders", f"{o['title'][:40]} sold at a loss (${proceeds:.2f} in, ${cost:.2f} out): paused on every store")
        _ask(db, o, f"{o['title'][:40]} lost ${cost - proceeds:.2f} on order {o['order_id']}; it's paused everywhere. Raise its price or drop it.")


# ------------------------------------------------------------------ 4. tracking
def _usps_ok(n):
    """USPS IMpb (20-22 digits, starts 92-95): MOD 10 check digit. Weeds out other long numbers."""
    if not n.isdigit():
        return True                                   # E?#########US form: no digit check
    body, check = n[:-1], int(n[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _quoted_out(t):
    """Only the new part of an email reply: drops quoted lines and everything after 'On ... wrote:'."""
    keep = []
    for line in t.splitlines():
        low = line.strip().lower()
        if low.startswith(">") or (low.startswith("on ") and low.endswith("wrote:")) or low.startswith("-----original message"):
            if low.startswith(">"):
                continue
            break
        keep.append(line)
    return "\n".join(keep)


def find_tracking(text, exclude=()):
    """(carrier, number) from any text (an email, an API answer), or (None, None). Numbers in `exclude` (the item's
    UPC, the order and PO numbers, phone and ZIP) are never taken. Number-only formats need the carrier's name or
    the word tracking right before them; a USPS number must pass its check digit or follow those words."""
    t = str(text or "")
    bad = {str(x) for x in exclude if x}
    low = t.lower()
    for carrier, rx in CARRIERS:
        for m in rx.finditer(t):
            n = m.group(0)
            if n in bad or any(n in b or b in n for b in bad if len(b) >= 8):
                continue
            near = low[max(0, m.start() - 60):m.start()]
            if carrier == "USPS" and not _usps_ok(n) and not any(w in near for w in ("usps", "tracking", "postal")):
                continue
            if carrier == "FedEx" and not ("fedex" in near or ("tracking" in near and "fedex" in low)):
                continue
            if carrier == "DHL" and "dhl" not in near:
                continue
            return carrier, n
    return None, None


# A clear "we won't ship this": the line goes to the next distributor (after asking this one to cancel).
DECLINE = ("out of stock", "discontinued", "unable to fulfill", "cannot fulfill", "can't fulfill", "unable to fill",
           "no longer available", "no longer carry", "order cancelled", "order canceled", "we cancelled", "we canceled",
           "sold out", "cannot accept this order", "can't accept this order")
# "It's coming, later": never rerouted (that could ship twice); the owner is told once, with their words.
DELAY = ("backorder", "back order", "back-order", "backordered", "delayed")


def _reply_texts(res):
    """The distributor's replies from a Gmail search result: subject + body of each message (ours left out)."""
    return [r["text"] for r in _replies(res)]


def _when(x):
    """A message's time (epoch seconds) from the fields Gmail results carry, or None."""
    v = x.get("messageTimestamp") or x.get("internalDate") or x.get("date")
    if v in (None, ""):
        return None
    try:
        v = float(v)
        return v / 1000 if v > 1e11 else v
    except (TypeError, ValueError):
        pass
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(str(v)).timestamp()
        except (TypeError, ValueError):
            return None


def _addr(v):
    m = re.search(r"[\w.+-]+@[\w.-]+", str(v or ""))
    return m.group(0).lower() if m else ""


FREEMAIL = ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com")


def _from_supplier(sender, order_email):
    """Is this sender the distributor the line is with now? Same address, or same company domain."""
    a, b = _addr(sender), _addr(order_email)
    if not a or not b:
        return True                                   # not known: can't rule it out
    da, db_ = a.split("@")[1], b.split("@")[1]
    return a == b or (da == db_ and da not in FREEMAIL)


def _replies(res):
    """[{text, sender, ts}] for each received message in a Gmail search result."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            if any(k in x for k in ("messageText", "messageId", "snippet", "preview")):
                labels = [str(l).upper() for l in (x.get("labelIds") or [])]
                if "SENT" not in labels:
                    body = x.get("messageText") or (x.get("preview") or {}).get("body") or x.get("snippet") or ""
                    out.append({"text": f"{x.get('subject') or ''}\n{_quoted_out(str(body))}",
                                "sender": x.get("sender") or x.get("from") or "", "ts": _when(x)})
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(res)
    return out                                    # an answer in an unknown shape gives nothing, never a guess


def _exclude_for(o):
    ship = json.loads(o.get("ship_to") or "{}")
    return [o.get("upc"), o.get("order_id"), o.get("supplier_order"), f"{o['id']}", ship.get("zip"),
            "".join(ch for ch in str(ship.get("phone") or "") if ch.isdigit())]


def _declined(db, o, why, mail=None, cancel=True):
    """The distributor said it can't ship this line: they're asked to cancel it (so it can never ship from two
    places), then it goes back to 'new' for the next distributor, their stock to 0. If the cancel can't be sent, it is
    NOT sent elsewhere: it becomes a problem and the owner is asked (a second order could ship twice).
    cancel=False: their own system already shows it cancelled/rejected."""
    from . import stock
    sup = {x["name"]: x for x in (db.get_setting("suppliers") or [])}.get(o.get("supplier") or "", {})
    if cancel:
        ok = False
        if sup.get("order_email"):
            try:
                from . import gmail_composio
                send = mail or (lambda to, subj, body: gmail_composio.send(to, subj, body, verbatim=True))
                ok, _ = send(sup["order_email"], f"CANCEL purchase order NV-{o['id']}",
                             f"Thank you for letting us know. Please cancel purchase order NV-{o['id']} ({o['title']}, UPC "
                             f"{o['upc']}, quantity {o['qty']}) and do not ship it; we're filling it elsewhere. Please reply "
                             f"to confirm.\n\nThank you,\n{SELLER}")
            except Exception:  # noqa: BLE001
                ok = False
        if not ok:
            stock.out_of_stock(db, o["upc"], o["supplier"], why[:120])
            tried = [x for x in (o.get("tried") or "").split("|") if x] + [o["supplier"]]   # Try again skips them
            db.x("UPDATE orders SET status='problem', tried=?, note=?, updated=? WHERE id=?",
                 ("|".join(tried), f"{o['supplier']} can't ship it ({why[:60]}); the cancel to them didn't send",
                  time.time(), o["id"]))
            _ask(db, o, f"{o['supplier']} can't ship NV-{o['id']} ({why[:50]}) and MIDAS couldn't send them a cancel. "
                        f"Cancel it with them, then press Try again on the order to send it to the next distributor.")
            return
    tried = [x for x in (o.get("tried") or "").split("|") if x] + [o["supplier"]]
    stock.out_of_stock(db, o["upc"], o["supplier"], why[:120])
    db.x("UPDATE orders SET status='new', supplier=NULL, supplier_order=NULL, cost=0, placed_ts=0, tried=?, next_try=0, note=?, "
         "updated=? WHERE id=?",
         ("|".join(tried), f"{o['supplier']} can't ship it ({why[:80]}); trying the next distributor", time.time(), o["id"]))
    if o.get("cost"):
        _book_cost(db, o, -float(o["cost"]), o["supplier"])          # that order won't be paid for
    db.log("warn", "orders", f"{o['supplier']} declined NV-{o['id']} ({why[:60]}); rerouting")


def _mine(texts, oid):
    """The parts of the distributor's emails that are about order NV-<oid> alone. An email about only this order:
    all of it. An email listing several orders: only the lines naming this order and no other. Anything that can't be
    tied to exactly one order is left out (a tracking number must never land on the wrong order)."""
    ref = re.compile(r"\bNV-(\d+)\b")
    out = []
    for txt in texts:
        refs = set(ref.findall(txt))
        if refs == {str(oid)}:
            out.append(txt)
        elif str(oid) in refs:
            out.extend(line for line in txt.splitlines() if set(ref.findall(line)) == {str(oid)})
    return out


def track(db, http=None, search=None, mail=None):
    """Ordered lines -> tracking from the supplier's API or its Gmail reply."""
    ensure(db)
    sups = {s["name"]: s for s in (db.get_setting("suppliers") or [])}
    got = declined = 0
    due = [dict(o) for o in db.q("SELECT * FROM orders WHERE status='ordered' AND next_try<=? LIMIT ?", (time.time(), MAX_PER_RUN))]
    # One Gmail search a pass for every recent reply (not one per order): fast and well inside Gmail's limits at scale.
    batch, batch_ok, batch_full = {}, False, False
    if any(sups.get(o["supplier"], {}).get("order_email") and not sups.get(o["supplier"], {}).get("status_url") for o in due):
        try:
            from . import gmail_composio
            ok, res = (search or gmail_composio.execute)("GMAIL_FETCH_EMAILS", {
                "query": f'"NV-" -from:me -in:sent newer_than:{BATCH_DAYS}d', "max_results": 200})
            if ok:
                batch_ok = True
                found = _replies(res)
                batch_full = len(found) >= 200       # the cap was hit: orders not in it get their own search
                for m in found:
                    for ref in set(re.findall(r"\bNV-(\d+)\b", m["text"])):
                        batch.setdefault(int(ref), []).append(m)
        except Exception as e:  # noqa: BLE001
            db.log("warn", "orders", f"tracking search: {str(e)[:100]}")
    for o in due:
        conf = sups.get(o["supplier"], {})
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
                    carrier, num = find_tracking(json.dumps(r), _exclude_for(o))
                st = str(r.get("status") or r.get("state") or "").lower()
                if not num and st in ("backordered", "back_ordered", "delayed"):
                    _ask(db, o, f"NV-{o['id']} is on back order at {o['supplier']} (their system says {st}). It stays with them; "
                                f"cancel it at the store if the buyer can't wait.")
                    db.x("UPDATE orders SET next_try=? WHERE id=?", (time.time() + 6 * 3600, o["id"]))
                    continue
                if not num and st in ("cancelled", "canceled", "rejected", "out_of_stock", "failed"):
                    _declined(db, o, f"their system says {st}", mail, cancel=False)   # dead in their own system
                    declined += 1
                    continue
            elif conf.get("order_email"):
                from . import gmail_composio
                recent = time.time() - (o.get("placed_ts") or 0) < (BATCH_DAYS - 0.5) * 86400
                if batch_ok and recent and (o["id"] in batch or not batch_full):
                    ok, texts = True, batch.get(o["id"], [])
                else:                                   # older orders: their own search, further back
                    ok, res = (search or gmail_composio.execute)("GMAIL_FETCH_EMAILS", {
                        "query": f'"NV-{o["id"]}" -from:me -in:sent newer_than:{TRACK_LOOKBACK_DAYS}d', "max_results": 10})
                    texts = _replies(res) if ok else []
                # only replies from the distributor it's with now, sent after it was ordered from them: an old
                # "out of stock" from the first distributor must never cancel the next one
                texts = _mine([m["text"] for m in texts
                               if _from_supplier(m["sender"], conf["order_email"])
                               and (m["ts"] is None or m["ts"] >= float(o.get("placed_ts") or 0) - 300)], o["id"])
                if ok:
                    for txt in texts:
                        carrier, num = find_tracking(txt, _exclude_for(o))
                        if num:
                            break
                    if not num:
                        said = next((w for txt in texts for w in DECLINE if w in txt.lower()), None)
                        late = next((w for txt in texts for w in DELAY if w in txt.lower()), None)
                        if late:                       # "back order / ships Thursday" is not a no: never sent elsewhere
                            _ask(db, o, f"NV-{o['id']}: {o['supplier']} replied \"{late.strip()}\". It stays with them; "
                                        f"cancel it at the store if the buyer can't wait.")
                            db.x("UPDATE orders SET next_try=? WHERE id=?", (time.time() + 3600, o["id"]))
                            continue
                        if said:
                            _declined(db, o, f'they replied "{said}"', mail)
                            declined += 1
                            continue
        except Exception as e:  # noqa: BLE001
            db.x("UPDATE orders SET note=?, next_try=? WHERE id=?", (f"tracking check: {str(e)[:120]}", time.time() + 1800, o["id"]))
            continue
        if num:
            add_tracking(db, o["id"], carrier or "Other", num)
            got += 1
        else:
            db.x("UPDATE orders SET next_try=? WHERE id=?", (time.time() + 1800, o["id"]))
    return {"tracking": got, "declined": declined}


def owner_action(db, oid, act, tracking="", carrier=""):
    """The owner's (or the assistant's) hand on one order. The one place these rules live, so the app and the
    assistant can never differ: retry only re-sends a line that was never ordered (new / problem); anything ordered,
    shipped, confirmed or cancelled is refused, so a line can never be bought twice."""
    ensure(db)
    o = db.one("SELECT * FROM orders WHERE id=?", (int(oid),))
    if not o:
        return {"error": "no such order"}
    if act == "tracking":
        num = str(tracking or "").strip()
        if len(num) < 8:
            return {"error": "that tracking number looks too short"}
        return add_tracking(db, int(oid), carrier or find_tracking(num)[0] or "Other", num)
    if act == "retry":
        if o["status"] not in ("problem", "new"):
            return {"error": f"NV-{oid} is {o['status']}: only a line that was never ordered can be retried"}
        db.x("UPDATE orders SET status='new', next_try=0, attempts=0, note='' WHERE id=? AND status IN ('problem','new')", (int(oid),))
        return {"ok": True}
    if act == "handled":
        if o["status"] == "placing":
            return {"error": f"NV-{oid} is being sent to the distributor right now; try again in a minute"}
        if o["status"] == "cancelled":
            return {"error": f"NV-{oid} was cancelled; there's nothing to mark handled"}
        with db.lock:                                 # the same lock place() claims under: no PO can slip in between
            cur = db.conn.execute("UPDATE orders SET status='confirmed', handled=1, note='handled by the owner', updated=? "
                                  "WHERE id=? AND status NOT IN ('placing','cancelled')", (time.time(), int(oid)))
            db.conn.commit()
        return {"ok": True} if cur.rowcount == 1 else {"error": f"NV-{oid} changed just now; look again and retry"}
    return {"error": "action: tracking | retry | handled"}


def add_tracking(db, order_row_id, carrier, number):
    """The owner (console) or a supplier gave a tracking number."""
    ensure(db)
    carrier = {"ups": "UPS", "usps": "USPS", "fedex": "FedEx", "dhl": "DHL"}.get(str(carrier).lower(), carrier)
    db.x("UPDATE orders SET status='shipped', carrier=?, tracking=?, next_try=0, attempts=0, updated=?, shipped_ts=? "
         "WHERE id=? AND status IN ('ordered','problem','new')", (carrier, str(number).strip(), time.time(), time.time(), int(order_row_id)))
    o = db.one("SELECT * FROM orders WHERE id=?", (int(order_row_id),))
    if o and not (o["cost"] or 0) and o["supplier"]:          # an unconfirmed order turned out placed: book its cost
        r = db.one("SELECT cost, ship FROM supplier_stock WHERE upc=? AND supplier=?", (o["upc"], o["supplier"]))
        if r:
            cost = round((float(r["cost"] or 0) + float(r["ship"] or 0)) * int(o["qty"] or 1), 2)
            db.x("UPDATE orders SET cost=? WHERE id=?", (cost, o["id"]))
            _book_cost(db, dict(o), cost, o["supplier"])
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
            body = ""
            try:
                body = e.read().decode()[:300] if hasattr(e, "read") else ""
            except Exception:  # noqa: BLE001
                pass
            msg = f"{e} {body}".lower()
            if "already" in msg and ("ship" in msg or "fulfill" in msg):      # an earlier upload did get through
                for l in lines:
                    db.x("UPDATE orders SET status='confirmed', note='', updated=? WHERE id=?", (time.time(), l["id"]))
                done += len(lines)
                continue
            for l in lines:
                att = int(l["attempts"] or 0) + 1
                db.x("UPDATE orders SET note=?, attempts=?, next_try=? WHERE id=?",
                     (f"tracking upload: {str(e)[:120]}", att, time.time() + RETRY[min(att - 1, len(RETRY) - 1)], l["id"]))
                if att == 4:
                    _ask(db, l, f"Tracking for {ch} order {oid} won't upload ({str(e)[:80]}). Add it in the store: {carrier} {num}")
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
                from . import restock
                c.set_quantity(sku, qty, lead_days=restock.handling(db, t)); n += 1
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
_PASS = __import__("threading").Lock()


def tick(db, stores=None, http=None, mail=None, search=None):
    """One pass. Cheap when there's nothing to do (a few indexed queries). Only one pass at a time (the engine's
    5-minute pass and an owner's 'run now' can't both place the same order)."""
    if not _PASS.acquire(blocking=False):
        return {"busy": "an order pass is already running"}
    try:
        return _tick(db, stores, http, mail, search)
    finally:
        _PASS.release()


def _tick(db, stores=None, http=None, mail=None, search=None):
    ensure(db)
    out = {"intake": intake(db, stores)}
    out["place"] = place(db, http, mail, stores)
    out["track"] = track(db, http, search, mail)
    if out["track"].get("declined"):                  # a distributor said no: the next one is asked right away
        out["reroute"] = place(db, http, mail, stores)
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
