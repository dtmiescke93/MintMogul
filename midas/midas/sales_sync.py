"""Closes the loop: real sales from every channel flow back into the ledger and the learning brain.

Before this, live mode only learned from ad-platform numbers (Meta insights). With the organic-first plan ($0 ads)
that meant MIDAS never saw a real sale. Now:
  * Shopify and Gumroad sales are pulled automatically every cycle (deduplicated by order/sale id)
  * KDP, Etsy payouts, Lulu, TPT... anything without a sales API: the owner taps "record sale" in the dashboard
    (POST /api/sale) or tells the agent, and it is booked exactly the same way
Each sale is matched to the product it belongs to (by listing title), booked as REAL revenue, and counted as an
order, so the Bayesian decisions, the Board's first-dollar sprint and the brain all learn from real money.
"""
import re
import time
import uuid

from . import connectors

SEEN_KEY = "_sales_seen"
SINCE_KEY = "_sales_since"


def _norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def _candidates(db):
    """(name, product_id) pairs: product names plus the title each product is listed under on its store."""
    import json
    out = []
    for p in db.q("SELECT id, name, data FROM products"):
        out.append((p["name"], p["id"]))
        try:
            d = json.loads(p["data"] or "{}") or {}
        except (TypeError, ValueError):
            d = {}
        for lt in (d.get("listing_title"), (d.get("listing") or {}).get("title") if isinstance(d.get("listing"), dict) else None):
            if lt:
                out.append((lt, p["id"]))
    return out


def match_by_link(db, *needles):
    """Product whose saved store link contains one of the needles (a Gumroad permalink or product id)."""
    import json
    needles = [str(n).lower() for n in needles if n and len(str(n)) >= 3]
    if not needles:
        return None
    for p in db.q("SELECT id, listing_url, data FROM products"):
        try:
            d = json.loads(p["data"] or "{}") or {}
        except (TypeError, ValueError):
            d = {}
        for url in (p["listing_url"], d.get("shop_url"), d.get("gumroad_url"), d.get("payhip_url"), d.get("etsy_url")):
            u = str(url or "").lower().rstrip("/")
            if u and any(u.endswith("/" + n) or u.endswith("/l/" + n) or f"/l/{n}?" in u or u.endswith("/b/" + n) for n in needles):
                return p["id"]
    return None


def match_product(db, title):
    """Best product for a sale title: exact, then containment, then most shared words (at least 60%)."""
    t = _norm(title)
    if not t:
        return None
    best, best_score = None, 0.0
    tw = set(t.split())
    for name, pid in _candidates(db):
        n = _norm(name)
        if not n:
            continue
        if n == t:
            return pid
        nw = set(n.split())
        if min(len(tw), len(nw)) < 2:                 # one word in common proves nothing ("Lens" / "Camera Lens Kit")
            continue
        if f" {n} " in f" {t} " or f" {t} " in f" {n} ":
            score = .95
        else:
            score = len(tw & nw) / min(len(tw), len(nw)) if len(tw & nw) >= 2 else 0
        if score > best_score:
            best, best_score = pid, score
    return best if best_score >= .6 else None


def _seen_table(db):
    """Every booked sale key, kept for good (a list in settings used to drop old keys past 5,000, which would let an
    old sale be booked again at scale). The old list is copied in once."""
    if getattr(db, "_sales_seen_ready", False):
        return
    db.x("CREATE TABLE IF NOT EXISTS sales_seen (key TEXT PRIMARY KEY, ts REAL)")
    old = db.get_setting(SEEN_KEY) or []
    if old:
        with db.lock:
            db.conn.executemany("INSERT OR IGNORE INTO sales_seen(key, ts) VALUES (?, ?)", [(k, time.time()) for k in old])
            db.conn.commit()
    db._sales_seen_ready = True


def booked(db, key):
    """Was this sale key booked already?"""
    _seen_table(db)
    return bool(db.one("SELECT 1 FROM sales_seen WHERE key=?", (key,)))


def _lines_table(db):
    db.x("CREATE TABLE IF NOT EXISTS sales_lines (key TEXT PRIMARY KEY, amount REAL, reversed INTEGER DEFAULT 0)")


def book_lines(db, key, lines):
    """What each line of a booked sale was booked at ({line_id: amount}), so a later cancel of one line takes
    exactly that back out, and a line that was never booked takes nothing out."""
    _lines_table(db)
    for ln, amt in (lines or {}).items():
        db.x("INSERT OR IGNORE INTO sales_lines(key, amount) VALUES (?, ?)", (f"{key}#{ln}", float(amt or 0)))


def line_booked(db, key, line_id):
    """-> the amount this line was booked at (not yet reversed); 0.0 if the sale's lines are known and this one isn't
    among them; None if the sale has no line detail (older bookings, Amazon: whole-order amounts only)."""
    _lines_table(db)
    r = db.one("SELECT amount, reversed FROM sales_lines WHERE key=?", (f"{key}#{line_id}",))
    if r:
        return 0.0 if r["reversed"] else float(r["amount"] or 0)
    return 0.0 if db.one("SELECT 1 FROM sales_lines WHERE key LIKE ? AND key<>?", (f"{key}#%", f"{key}#total")) else None


def line_reversed(db, key, line_id):
    _lines_table(db)
    db.x("UPDATE sales_lines SET reversed=1 WHERE key=?", (f"{key}#{line_id}",))


def _remember(db, key):
    _seen_table(db)
    db.x("INSERT OR IGNORE INTO sales_seen(key, ts) VALUES (?, ?)", (key, time.time()))
    db.set_setting(SEEN_KEY, ((db.get_setting(SEEN_KEY) or []) + [key])[-500:])   # recent ones, for older readers


def record_sale(db, title=None, amount=0.0, qty=1, channel="manual", product_id=None, sale_id=None, note="",
                skus=None):
    """Book one real sale. Returns dict(ok, product_id, duplicate). Idempotent when sale_id is given."""
    try:
        amount, qty = float(amount), max(1, int(qty))
    except (TypeError, ValueError):
        return {"ok": False, "error": "amount and qty must be numbers"}
    if not (0 < amount < 100000):
        return {"ok": False, "error": "amount out of range"}
    key = f"{channel}:{sale_id}" if sale_id else None
    if key and booked(db, key):
        return {"ok": True, "duplicate": True, "product_id": None}
    ours = [s for s in skus or [] if s]
    if ours and all(str(s).startswith("rs-") for s in ours):       # a distributor item: never one of our own products
        pid = None
    else:
        pid = int(product_id) if product_id else match_product(db, title)
    db.book(pid or 0, "revenue", round(amount, 2), simulated=False,
            note=f"{channel} sale{' x' + str(qty) if qty > 1 else ''}: {(title or '')[:60]}{' - ' + note if note else ''}")
    if pid:
        db.x("UPDATE products SET revenue=revenue+?, orders=orders+? WHERE id=?", (round(amount, 2), qty, pid))
        db.x("""INSERT INTO metrics_daily(day,product_id,orders) VALUES(?,?,?)
                ON CONFLICT(day,product_id) DO UPDATE SET orders=orders+excluded.orders""", (time.strftime("%Y-%m-%d"), pid, qty))
    if key:
        _remember(db, key)
        _lines_table(db)
        db.x("INSERT OR IGNORE INTO sales_lines(key, amount) VALUES (?, ?)", (f"{key}#total", round(amount, 2)))
    # Prefer Goldloop's durable outbox so the event is recorded before notifications/n8n.
    # The legacy direct relay remains a fallback for standalone MIDAS deployments where
    # the repository-level HQ package or shared outbox is unavailable.
    try:
        try:
            from hq import bus
        except ModuleNotFoundError as exc:
            if exc.name != "hq":
                raise
            import sys
            from pathlib import Path
            repo_root = str(Path(__file__).resolve().parents[2])
            if repo_root not in sys.path:
                sys.path.insert(0, repo_root)
            from hq import bus
        event_key = (
            f"midas:sale:{channel}:{sale_id}"
            if sale_id else f"midas:sale:manual:{uuid.uuid4().hex}"
        )
        bus.announce_sale("MIDAS", amount, title or f"product #{pid}", event_key=event_key)
    except Exception:
        try:
            from . import notify
            notify.send(f"Sale! ${amount:.2f} on {channel}", f"{(title or 'product #' + str(pid))[:80]}", 4, ("moneybag", "tada"))
            from . import n8n
            n8n.emit("sale", {"title": title, "amount": amount, "qty": qty, "channel": channel, "product_id": pid})
        except Exception:
            pass
    db.log("win", "sales", f"REAL sale ${amount:.2f} on {channel}: {(title or 'product #' + str(pid))[:60]}"
           + ("" if pid else " (no matching product; booked to the business)"))
    return {"ok": True, "product_id": pid, "duplicate": False}


def apply_refund(db, key, total, label, title=""):
    """The store has refunded `total` so far on this booked sale: take out what isn't out yet, never more than was booked
    (a refund can include shipping and tax we never counted). -> the amount taken out now"""
    if not booked(db, key) or not total or total <= 0:
        return 0.0
    db.x("CREATE TABLE IF NOT EXISTS sale_refunds (key TEXT PRIMARY KEY, amount REAL, ts REAL)")
    _lines_table(db)
    full = db.one("SELECT amount, reversed FROM sales_lines WHERE key=?", (f"{key}#total",))
    if not full:
        return 0.0
    gone = db.one("SELECT COALESCE(SUM(amount),0) s FROM sales_lines WHERE key LIKE ? AND key<>? AND reversed=1", (f"{key}#%", f"{key}#total"))["s"]
    had = float((db.one("SELECT amount FROM sale_refunds WHERE key=?", (key,)) or {"amount": 0})["amount"])
    now_out = round(min(float(total), max(0.0, float(full["amount"]) - float(gone))), 2)      # cancelled lines are out already
    delta = round(now_out - had, 2)
    if delta < 0.01:
        return 0.0
    pid = match_product(db, title)
    db.book(pid or 0, "revenue", -delta, simulated=False, note=f"{label} refund: {(title or '')[:60]}")
    if pid:
        db.x("UPDATE products SET revenue=revenue-? WHERE id=?", (delta, pid))
    db.x("INSERT INTO sale_refunds(key, amount, ts) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET amount=excluded.amount, ts=excluded.ts", (key, now_out, time.time()))
    db.log("warn", "sales", f"{label} refunded ${delta:.2f}: {(title or '')[:60]}")
    return delta


def _since(db, name, default_days=3):
    s = (db.get_setting(SINCE_KEY) or {}).get(name)
    return s or time.time() - default_days * 86400


def _mark(db, name, ts):
    s = db.get_setting(SINCE_KEY) or {}
    s[name] = ts
    db.set_setting(SINCE_KEY, s)


def sync(db):
    """Pull new sales from every connected store. Safe to call every cycle; never double-books."""
    booked = 0
    now = time.time()
    shop = connectors.get("shopify")
    if shop and shop.configured():
        try:
            iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_since(db, "shopify") - 3600))
            for o in shop.sales_since(iso):
                amt = float(o["totalPriceSet"]["shopMoney"]["amount"])
                items = o.get("lineItems", {}).get("nodes", [])
                title = items[0]["title"] if items else ""
                from .syndicate import site_from_source
                site = site_from_source(o.get("sourceName"))       # Amazon/Walmart/eBay orders arrive via Marketplace Connect
                r = record_sale(db, title, amt, sum(int(i.get("quantity", 1)) for i in items) or 1,
                                "shopify" if site == "Shopify" else f"shopify:{site}", sale_id=o["id"])
                booked += 0 if r.get("duplicate") or not r.get("ok") else 1
            _mark(db, "shopify", now)
        except Exception as e:
            db.log("warn", "sales", f"shopify sales sync failed: {e}")
    gum = connectors.get("gumroad")
    if gum and gum.configured():
        try:
            booked += sync_gumroad(db, gum.sales_since(time.strftime("%Y-%m-%d", time.gmtime(now - 35 * 86400))))
            _mark(db, "gumroad", now)
        except Exception as e:
            db.log("warn", "sales", f"gumroad sales sync failed: {e}")
    from . import polar
    if polar.configured():
        try:
            booked += polar.sync_sales(db)
            _mark(db, "polar", now)
        except Exception as e:
            db.log("warn", "sales", f"polar sales sync failed: {e}")
    etsy = connectors.get("etsy")
    if etsy and etsy.configured():
        try:
            for s in etsy.sales_since(_since(db, "etsy") - 3600):
                r = record_sale(db, s["title"], s["amount"], s["qty"], "etsy", sale_id=f"etsy-{s['receipt_id']}")
                booked += 0 if r.get("duplicate") or not r.get("ok") else 1
            _mark(db, "etsy", now)
        except Exception as e:
            db.log("warn", "sales", f"etsy sales sync failed: {e}")
    wm = connectors.get("walmart")
    if wm and wm.configured():
        try:
            iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_since(db, "walmart") - 3600))
            for s in wm.sales_since(iso):
                r = record_sale(db, s["title"], s["amount"], s["qty"], "walmart", sale_id=f"walmart-{s['id']}", skus=s.get("skus"))
                if r.get("ok") and not r.get("duplicate"):
                    book_lines(db, f"walmart:walmart-{s['id']}", s.get("lines"))
                booked += 0 if r.get("duplicate") or not r.get("ok") else 1
                apply_refund(db, f"walmart:walmart-{s['id']}", s.get("refunded") or 0, "walmart", s["title"])
            if now - (db.get_setting("_wm_refunds_ts") or 0) > 12 * 3600:      # returns come weeks later: twice a day, 60 days back
                for s in wm.sales_since(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60 * 86400))):
                    apply_refund(db, f"walmart:walmart-{s['id']}", s.get("refunded") or 0, "walmart", s["title"])
                db.set_setting("_wm_refunds_ts", now)
            _mark(db, "walmart", now)
        except Exception as e:
            db.log("warn", "sales", f"walmart sales sync failed: {e}")
    for name, label in (("ebay", "ebay"), ("amazon_sp", "amazon")):
        c = connectors.get(name)
        if c and c.configured():
            try:
                iso = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(_since(db, name) - 3600))
                for s in c.sales_since(iso):
                    r = record_sale(db, s["title"], s["amount"], s["qty"], label, sale_id=f"{label}-{s['id']}", skus=s.get("skus"))
                    if r.get("ok") and not r.get("duplicate"):
                        book_lines(db, f"{label}:{label}-{s['id']}", s.get("lines"))
                    apply_refund(db, f"{label}:{label}-{s['id']}", s.get("refunded") or 0, label, s["title"])
                    booked += 0 if r.get("duplicate") or not r.get("ok") else 1
                _mark(db, name, now)
            except Exception as e:
                db.log("warn", "sales", f"{name} sales sync failed: {e}")
    try:                                     # affiliate commissions from every API network (approved ones only)
        from . import commissions
        res = commissions.pull_all(db)
        booked += sum(r.get("booked", 0) for r in res.values() if isinstance(r, dict))
    except Exception as e:  # noqa: BLE001
        db.log("warn", "sales", f"commission sync failed: {e}")
    # Report-only networks (Amazon Associates, eBay Partner Network, Walmart Creator...) come in through
    # commissions.import_report. Everything else (KDP, TikTok Shop, Payhip, freelance) arrives via
    # n8n workflow 1 (sales emails), the /sales hook, or an uploaded report (import_report): same ledger, same learning.
    return booked


REVERSED_KEY = "_sales_reversed"


def reverse_sale(db, channel, sale_id, amount, title):
    """A booked sale was refunded or charged back: book it back out once."""
    rev = db.get_setting(REVERSED_KEY) or []
    key = f"{channel}:{sale_id}"
    if key in rev or not booked(db, key):
        return False
    pid = match_product(db, title)
    db.book(pid or 0, "revenue", -round(amount, 2), simulated=False, note=f"{channel} reversed: {(title or '')[:60]}")
    if pid:
        db.x("UPDATE products SET revenue=revenue-?, orders=MAX(0, orders-1) WHERE id=?", (round(amount, 2), pid))
    db.set_setting(REVERSED_KEY, (rev + [key])[-5000:])
    db.log("warn", "sales", f"{channel} refund/chargeback: -${amount:.2f} for {(title or '')[:60]}")
    return True


def sync_gumroad(db, sales):
    """Book new Gumroad sales; skip test, refunded, charged-back and disputed ones; take refunds back out."""
    booked = 0
    for s in sales or []:
        sid, title = s.get("id"), s.get("product_name") or ""
        if not sid or s.get("test") or s.get("is_test_purchase"):
            continue
        amount = (s.get("price", 0) or 0) / 100
        bad = s.get("refunded") or s.get("chargedback") or s.get("chargebacked")
        if bad:
            reverse_sale(db, "gumroad", sid, amount, title)
            continue
        if s.get("disputed"):
            continue                                   # money is on hold; booked if Gumroad settles it for us
        pid = match_by_link(db, s.get("product_permalink"), s.get("permalink"), s.get("product_id")) or None
        r = record_sale(db, title, amount, int(s.get("quantity", 1) or 1), "gumroad", product_id=pid, sale_id=sid)
        booked += 0 if r.get("duplicate") or not r.get("ok") else 1
    return booked


def import_report(db, raw, filename="report.xlsx", store=None):
    """KDP (or any store) royalty/sales report -> real sales. Reads .xlsx or .csv; finds the header row with a
    title column and a royalty/earnings column; one booking per row; re-importing the same report never double-books.
    Non-USD rows are skipped and counted (no guessed exchange rates)."""
    import csv
    import hashlib
    import io
    rows = []
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows.append([["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)])
    else:
        text = raw.decode("utf-8-sig", "replace")
        rows.append([[c.strip() for c in r] for r in csv.reader(io.StringIO(text))])
    out = {"booked": 0, "duplicates": 0, "skipped_currency": 0, "rows": 0}
    flat = " ".join(" ".join(r).lower() for sheet in rows for r in sheet[:30])
    channel = (store or ("kdp" if ("asin" in flat or "royalty" in flat or "kdp" in filename.lower()) else "report")).lower()
    done = db.get_setting("_report_rows") or {}
    for sheet in rows:
        hdr_i, cols = None, {}
        for i, r in enumerate(sheet[:30]):
            low = [c.lower() for c in r]
            t = next((j for j, c in enumerate(low) if c in ("title", "product", "product name", "item")), None)
            m = next((j for j, c in enumerate(low) if c in ("royalty", "royalties", "earnings", "net earnings", "amount", "net amount")), None)
            if t is not None and m is not None:
                hdr_i = i
                cols = {"title": t, "money": m,
                        "qty": next((j for j, c in enumerate(low) if c in ("net units sold", "units sold", "quantity", "units")), None),
                        "cur": next((j for j, c in enumerate(low) if c == "currency"), None),
                        "date": next((j for j, c in enumerate(low) if "date" in c), None),
                        "mkt": next((j for j, c in enumerate(low) if c in ("marketplace", "store", "format", "asin")), None)}
                break
        if hdr_i is None:
            continue
        for r in sheet[hdr_i + 1:]:
            if len(r) <= max(v for v in cols.values() if v is not None) or not r[cols["title"]]:
                continue
            try:
                amt = float(str(r[cols["money"]]).replace("$", "").replace(",", ""))
            except ValueError:
                continue
            if amt <= 0:
                continue
            out["rows"] += 1
            if cols["cur"] is not None and r[cols["cur"]] and r[cols["cur"]].upper() not in ("USD", "$"):
                out["skipped_currency"] += 1
                continue
            qty = 1
            if cols["qty"] is not None:
                try:
                    qty = max(1, int(float(r[cols["qty"]] or 1)))
                except ValueError:
                    pass
            if cols["date"] is not None and r[cols["date"]]:
                # A dated row (title + date + marketplace) can be re-exported with updated numbers: book only the change
                rk = hashlib.sha1("|".join([channel, r[cols["title"]], r[cols["date"]],
                                            r[cols["mkt"]] if cols["mkt"] is not None else ""]).encode()).hexdigest()[:16]
                prev = float(done.get(rk, 0))
                delta = round(amt - prev, 2)
                if delta <= 0:
                    out["duplicates"] += 1
                    continue
                res = record_sale(db, r[cols["title"]], delta, qty if not prev else 1, channel, sale_id=f"{rk}-{amt:.2f}")
                if res.get("ok") and not res.get("duplicate"):
                    done[rk] = amt
            else:
                sid = hashlib.sha1("|".join(r).encode()).hexdigest()[:16]
                res = record_sale(db, r[cols["title"]], amt, qty, channel, sale_id=sid)
            out["duplicates" if res.get("duplicate") else "booked"] += 1 if res.get("ok") else 0
    db.set_setting("_report_rows", done)
    out["store"] = channel
    db.log("info", "sales", f"imported {channel} report {filename}: {out}")
    return out
