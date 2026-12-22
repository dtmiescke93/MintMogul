"""(helper for test_e2e.py, not collected) End-to-end dry run of the whole selling cycle with fake stores, a fake distributor and fake Gmail.
Prints every place where the system's own rules don't hold."""
import json
import os
import sys
import tempfile
import time

from midas import db as dbm, doctor, fulfill, params, restock, sales_sync, sellsites, stock  # noqa: E402

PROBLEMS = []


def check(cond, msg):
    if not cond:
        PROBLEMS.append(msg)
        print("  FLAW:", msg)


UPCS = {"012345678905": ("Mainstays Desk Lamp", 6.0, 60, 0), "036000291452": ("Scotch Tape 6 Rolls", 9.0, 15, 24.99),
        "070847811169": ("Rubbermaid Set 10pc", 12.0, 200, 0)}


class Walmart:
    def __init__(self):
        self.inv, self.price, self.lag, self.feeds, self.orders, self.shipped, self.cancelled, self.acked = {}, {}, {}, {}, [], [], [], []

    def configured(self): return True
    def offer_match(self, sku, gtin, price, quantity=5, **k):
        self.price[sku] = price; fid = f"F{len(self.feeds)}"; self.feeds[fid] = sku; return {"feed_id": fid}
    def feed_status(self, fid): return {"feedStatus": "PROCESSED", "itemsFailed": 0}
    def set_inventory(self, sku, q): self.inv[sku] = q
    def get_inventory(self, sku): return self.inv.get(sku)
    def set_price(self, sku, p): self.price[sku] = p
    def set_lag_time(self, sku, d): self.lag[sku] = d
    def open_orders(self, since): return [dict(x) for x in self.orders]
    def acknowledge(self, po): self.acked.append(po)
    def ship(self, po, lines, carrier, num, qty_by_line=None, **k): self.shipped.append((po, lines, carrier, num, qty_by_line))
    def cancel(self, po, lines, qty_by_line=None, **k): self.cancelled.append((po, lines, qty_by_line))
    def sales_since(self, *a, **k): return []


class EBay:
    def __init__(self):
        self.qty, self.listed, self.orders, self.shipped = {}, {}, [], []

    def configured(self): return True
    def ensure_location(self, sup): return "nv-k" if sup.get("ship_from_zip") else None
    def policy_for_handling(self, d): return f"P{d}"
    def list_by_upc(self, sku, upc, title, price, qty, image=None, description="", **kw):
        self.listed[sku] = dict(title=title, price=price, qty=qty, image=image, **kw); self.qty[sku] = qty
        return {"offer_id": "O" + upc, "listing_id": "L" + upc}
    def set_quantities(self, rows):
        for r in rows:
            self.qty[r["sku"]] = r["quantity"]
            if r.get("price"):
                self.listed.setdefault(r["sku"], {})["price"] = r["price"]
    def get_quantity(self, sku): return self.qty.get(sku)
    def open_orders(self, since): return [dict(x) for x in self.orders]
    def ship(self, oid, lines, carrier, num, qty_by_line=None, **k): self.shipped.append((oid, lines, num, qty_by_line))
    def sales_since(self, *a, **k): return []


class Amazon:
    def __init__(self):
        self.qty, self.lead, self.price, self.orders, self.shipped = {}, {}, {}, [], []

    def configured(self): return True
    def asin_for_upc(self, upc): return "B" + upc[:9]
    def create_offer(self, sku, asin, price, qty, lead_days=None, **k):
        self.qty[sku], self.lead[sku], self.price[sku] = qty, lead_days, price; return {}
    def set_quantity(self, sku, q, price=None, lead_days=None):
        self.qty[sku] = q
        if lead_days is not None:
            self.lead[sku] = lead_days
        else:
            self.lead[sku] = "RESET"
        if price:
            self.price[sku] = price
    def get_quantity(self, sku): return self.qty.get(sku)
    def open_orders(self, since, known=None):      # like the real one: saved orders only come back if cancelled
        known = known or {}
        return [dict(x) if x["order_id"] not in known else {"channel": "amazon", "order_id": x["order_id"],
                "line_id": x["line_id"], "cancelled": bool(x.get("cancelled"))} for x in self.orders]
    def ship(self, oid, lines, carrier, num, qty_by_line=None, **k): self.shipped.append((oid, lines, num, qty_by_line))
    def sales_since(self, *a, **k): return []


class WIO:
    def configured(self): return True
    def lookup(self, upc):
        return {"found": True, "in_stock": False, "item_id": "W" + upc, "price": 34.99, "stock": "Out of stock", "reviews": 900, "rating": 4.6,
                "title": UPCS[upc][0] + " (Walmart title)", "description": "Walmart text", "image": "https://i5.walmartimages.com/a.jpg"}


def feed(cost_bump=0.0, stock_over=None):
    out = []
    for u, (t, c, n, m) in UPCS.items():
        out.append({"upc": u, "title": t, "stock": (stock_over or {}).get(u, n), "cost": c + cost_bump, "ship": 4.0,
                    "map": m, "image": f"https://dist.example/{u}.jpg", "supplier": "K", "description": "Distributor text"})
    return {"K": out}


mails = []
replies = {}


def mail(to, subj, body):
    mails.append((to, subj, body)); return True, "ok"



def search(tool, args):
    ref = args["query"].split('"')[1]
    return (True, {"messages": [{"subject": f"Re: {ref}", "messageText": replies[ref]}]}) if ref in replies else (False, None)


def addr():
    return {"name": "Ann Buyer", "address1": "1 Main St", "city": "Mayville", "state": "WI", "zip": "53050", "country": "USA"}


def run():
    d = tempfile.mkdtemp()
    db = dbm.DB(os.path.join(d, "e2e.db"))
    params.apply(db)
    db.set_setting("suppliers", [{"name": "K", "feed_url": "https://dist.example/feed.csv", "order_email": "po@dist.example",
                                  "returns": True, "marketplaces": ["walmart", "ebay", "amazon"], "handling_days": 1,
                                  "ship_from_city": "Ontario", "ship_from_state": "CA", "ship_from_zip": "91761"}])
    wm, eb, am = Walmart(), EBay(), Amazon()
    stores = {"walmart": wm, "ebay": eb, "amazon": am}

    print("1. scan + list on Walmart")
    restock.tick(db, wm=wm, feeds=feed(), wio=WIO())
    q = db.get_setting("restock_targets")
    check(len(q) == 3, f"expected 3 targets, got {len(q)}: {[t.get('status') for t in q]}")
    for t in q:
        check(t["status"] == "listed", f"{t['upc']} not listed: {t.get('status')} {t.get('error') or t.get('why')}")
        check(t["price"] >= t["floor"], f"{t['upc']} price {t['price']} under floor {t['floor']}")
        m = UPCS[t["upc"]][3]
        check(t["price"] >= m, f"{t['upc']} price {t['price']} under MAP {m}")
        check(wm.lag.get(t["sku"]) == 1, f"{t['upc']} Walmart lag time not set")
        check(t["price"] <= 34.99 - 2 or t["price"] == t["floor"] or t["price"] >= m, f"{t['upc']} not $2 under: {t['price']}")

    print("2. Walmart accepts, stock sync, cross-list")
    restock.verify(db, wm)
    stock.refresh(db, feed())
    stock.push(db, stores=stores)
    restock.cross_list(db, eb=eb, am=am)
    stock.push(db, stores=stores)
    q = db.get_setting("restock_targets")
    for t in q:
        sku = t["sku"]
        check(t.get("ebay_offer") or t["upc"] == "036000291452", f"{t['upc']} not on eBay: {t.get('ebay_error')}")
        if sku in eb.listed:
            L = eb.listed[sku]
            check(L.get("location_key") == "nv-k" and L.get("fulfillment_policy") == "P1", f"eBay {sku} location/policy wrong {L}")
            check(not L.get("image") or "walmartimages" not in L["image"], f"eBay {sku} uses Walmart's image")
            check("(Walmart title)" in L["title"], f"eBay {sku} title isn't Walmart's: {L['title']}")
        if sku in am.lead:
            check(am.lead[sku] == 1, f"Amazon {sku} lead time {am.lead[sku]}")
    for u, (t, c, n, m) in UPCS.items():
        sku = f"rs-{u}"
        tot = (wm.inv.get(sku) or 0) + (eb.qty.get(sku) or 0) + (am.qty.get(sku) or 0)
        check(tot <= max(0, n - restock.BUFFER), f"{sku}: stores show {tot} total, distributor has {n}")
        if n < restock.MIN_STOCK:
            check(tot == 0, f"{sku}: under min stock but stores show {tot}")

    print("3. orders: Walmart x2 units, eBay unpaid (filtered by connector), Amazon 1")
    lamp = "012345678905"
    wm.orders = [{"order_id": "PO1", "line_id": "1", "sku": f"rs-{lamp}", "title": "Lamp", "qty": 2, "price": 60.0,
                  "ship_by": (time.time() + 2 * 86400) * 1000, "method": "Standard", "ship_to": addr(), "status_at_store": "Created"}]
    am.orders = [{"order_id": "113-1", "line_id": "A1", "sku": f"rs-{lamp}", "title": "Lamp", "qty": 1, "price": 30.0,
                  "ship_by": time.time() + 2 * 86400, "method": "Standard", "ship_to": addr()}]
    before = {c: s.qty.get(f"rs-{lamp}") if c != "walmart" else s.inv.get(f"rs-{lamp}") for c, s in stores.items()}
    fulfill.tick(db, stores=stores, mail=mail, search=search)
    o = {r["order_id"]: dict(r) for r in db.q("SELECT * FROM orders")}
    check(o["PO1"]["status"] == "ordered" and o["113-1"]["status"] == "ordered", f"orders not placed: {[(k, v['status'], v['note']) for k, v in o.items()]}")
    check("PO1" in wm.acked, "Walmart order not acknowledged")
    check(len(mails) == 2 and all("Northvale Supply Co as the seller" in m[2] for m in mails), f"PO emails wrong: {len(mails)}")
    check(any("Quantity: 2" in m[2] for m in mails), "PO quantity 2 missing")
    after = {c: s.qty.get(f"rs-{lamp}") if c != "walmart" else s.inv.get(f"rs-{lamp}") for c, s in stores.items()}
    check(sum(v or 0 for v in after.values()) <= 60 - 3 - 3, f"stores didn't drop after 3 units sold: {before} -> {after}")
    check(am.lead.get(f"rs-{lamp}") != "RESET", "Amazon lead time reset by a stock update")
    cogs = db.one("SELECT SUM(amount) s FROM ledger WHERE kind='cogs'")["s"]
    check(round(cogs or 0, 2) == -round((6 * 2 + 4) + (6 + 4), 2), f"cogs {cogs}, expected -26 (money out; shipping once per package)")

    print("4. tracking reply for PO1; Amazon buyer cancels")
    replies[f"NV-{o['PO1']['id']}"] = "Shipped today via UPS 1Z999AA10123456784. UPC " + lamp
    am.orders = [dict(am.orders[0], cancelled=True)]
    db.x("UPDATE orders SET next_try=0")                      # 30 minutes later
    fulfill.tick(db, stores=stores, mail=mail, search=search)
    o = {r["order_id"]: dict(r) for r in db.q("SELECT * FROM orders")}
    check(o["PO1"]["status"] == "confirmed", f"PO1 not confirmed: {o['PO1']['status']} {o['PO1']['note']}")
    check(wm.shipped and wm.shipped[-1][4] == {"1": 2}, f"Walmart ship qty wrong: {wm.shipped}")
    check(wm.shipped and wm.shipped[-1][3] == "1Z999AA10123456784", "wrong tracking")
    check(o["113-1"]["status"] == "cancelled", f"Amazon cancel not handled: {o['113-1']['status']}")

    print("5. distributor cost goes up $10 on the lamp; self-check")
    f2 = feed()
    for it in f2["K"]:
        if it["upc"] == lamp:
            it["cost"] += 10
    stock.refresh(db, f2)
    stock.tick(db, stores=stores, feeds=f2)
    t = next(x for x in db.get_setting("restock_targets") if x["upc"] == lamp)
    check(t["price"] >= t["floor"] and wm.price.get(t["sku"]) == t["price"], f"price not raised: {t['price']} floor {t['floor']} wm {wm.price.get(t['sku'])}")
    check(eb.listed.get(t["sku"], {}).get("price") == t["price"], f"eBay price not raised {eb.listed.get(t['sku'], {}).get('price')}")
    check(am.price.get(t["sku"]) == t["price"], f"Amazon price not raised {am.price.get(t['sku'])}")
    out = doctor.tick(db, stores=stores)
    fixes = {k: v for k, v in out.items() if v["fixed"] or v["asked"]}
    check(not fixes or set(fixes) <= {"revenue_books"}, f"self-check had to fix things after a clean run: {json.dumps(fixes)[:400]}")

    print("6. distributor runs out of the tape (24 -> 2) and the lamp feed fails for 4 h")
    stock.refresh(db, feed(stock_over={"036000291452": 2}))
    stock.push(db, stores=stores)
    tape = "rs-036000291452"
    check((wm.inv.get(tape) or 0) + (eb.qty.get(tape) or 0) + (am.qty.get(tape) or 0) == 0, "tape still on sale")
    h = db.get_setting("_feed_health"); h["K"]["ok_ts"] = time.time() - 4 * 3600; db.set_setting("_feed_health", h)
    stock.refresh(db, loader=lambda s: (_ for _ in ()).throw(OSError("500")))
    stock.push(db, stores=stores)
    tot = sum((s.qty if c != "walmart" else s.inv).get(f"rs-{lamp}") or 0 for c, s in stores.items())
    check(tot == 0, f"lamp still on sale with a dead feed: {tot}")

    print("\nRESULT:", "no flaws found" if not PROBLEMS else f"{len(PROBLEMS)} flaws")
    return PROBLEMS


