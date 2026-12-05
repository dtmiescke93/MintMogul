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


def match_product(db, title):
    """Best product for a sale title: exact, then containment, then most shared words (at least 60%)."""
    t = _norm(title)
    if not t:
        return None
    best, best_score = None, 0.0
    tw = set(t.split())
    for p in db.q("SELECT id, name FROM products"):
        n = _norm(p["name"])
        if not n:
            continue
        if n == t:
            return p["id"]
        if n in t or t in n:
            score = .95
        else:
            nw = set(n.split())
            score = len(tw & nw) / max(1, min(len(tw), len(nw)))
        if score > best_score:
            best, best_score = p["id"], score
    return best if best_score >= .6 else None


def record_sale(db, title=None, amount=0.0, qty=1, channel="manual", product_id=None, sale_id=None, note=""):
    """Book one real sale. Returns dict(ok, product_id, duplicate). Idempotent when sale_id is given."""
    try:
        amount, qty = float(amount), max(1, int(qty))
    except (TypeError, ValueError):
        return {"ok": False, "error": "amount and qty must be numbers"}
    if not (0 < amount < 100000):
        return {"ok": False, "error": "amount out of range"}
    seen = db.get_setting(SEEN_KEY) or []
    key = f"{channel}:{sale_id}" if sale_id else None
    if key and key in seen:
        return {"ok": True, "duplicate": True, "product_id": None}
    pid = int(product_id) if product_id else match_product(db, title)
    db.book(pid or 0, "revenue", round(amount, 2), simulated=False,
            note=f"{channel} sale{' x' + str(qty) if qty > 1 else ''}: {(title or '')[:60]}{' - ' + note if note else ''}")
    if pid:
        db.x("UPDATE products SET revenue=revenue+?, orders=orders+? WHERE id=?", (round(amount, 2), qty, pid))
        db.x("""INSERT INTO metrics_daily(day,product_id,orders) VALUES(?,?,?)
                ON CONFLICT(day,product_id) DO UPDATE SET orders=orders+excluded.orders""", (time.strftime("%Y-%m-%d"), pid, qty))
    if key:
        db.set_setting(SEEN_KEY, (seen + [key])[-5000:])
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
            day = time.strftime("%Y-%m-%d", time.gmtime(_since(db, "gumroad") - 86400))
            for s in gum.sales_since(day):
                cents = s.get("price", 0) or 0
                r = record_sale(db, s.get("product_name"), cents / 100, int(s.get("quantity", 1) or 1), "gumroad", sale_id=s.get("id"))
                booked += 0 if r.get("duplicate") or not r.get("ok") else 1
            _mark(db, "gumroad", now)
        except Exception as e:
            db.log("warn", "sales", f"gumroad sales sync failed: {e}")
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
                r = record_sale(db, s["title"], s["amount"], s["qty"], "walmart", sale_id=f"walmart-{s['id']}")
                booked += 0 if r.get("duplicate") or not r.get("ok") else 1
            _mark(db, "walmart", now)
        except Exception as e:
            db.log("warn", "sales", f"walmart sales sync failed: {e}")
    for name, label in (("ebay", "ebay"), ("amazon_sp", "amazon")):
        c = connectors.get(name)
        if c and c.configured():
            try:
                iso = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(_since(db, name) - 3600))
                for s in c.sales_since(iso):
                    r = record_sale(db, s["title"], s["amount"], s["qty"], label, sale_id=f"{label}-{s['id']}")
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


def import_report(db, raw, filename="report.xlsx"):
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
                        "date": next((j for j, c in enumerate(low) if "date" in c), None)}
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
            sid = hashlib.sha1("|".join(r).encode()).hexdigest()[:16]
            res = record_sale(db, r[cols["title"]], amt, qty, "report", sale_id=sid)
            out["duplicates" if res.get("duplicate") else "booked"] += 1 if res.get("ok") else 0
    db.log("info", "sales", f"imported report {filename}: {out}")
    return out
