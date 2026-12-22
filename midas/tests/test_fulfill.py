"""Orders ship themselves: store -> supplier (blind) -> tracking -> store, with fallbacks, guards and scale."""
import json
import time

from midas import db as dbm, fulfill


class Store:
    def __init__(self, lines):
        self.lines, self.acked, self.shipped, self.cancelled, self.qty = lines, [], [], [], {}

    def open_orders(self, since):
        return [l for l in self.lines if not any(l["order_id"] == s[0] for s in self.shipped + self.cancelled)]

    def acknowledge(self, po):
        self.acked.append(po)

    def ship(self, oid, lines, carrier, tracking, **_):
        self.shipped.append((oid, tuple(lines), carrier, tracking))

    def cancel(self, oid, lines, **_):
        self.cancelled.append((oid, tuple(lines)))

    def set_inventory(self, sku, q):
        self.qty[sku] = q


def line(n, upc="012345678905", price=30.0, ship_by=None, **k):
    return dict({"channel": "walmart", "order_id": f"PO{n}", "line_id": "1", "sku": f"rs-{upc}", "title": f"Mug {n}", "qty": 1,
                 "price": price, "ship_by": ship_by or time.time() + 2 * 86400, "method": "Standard", "status_at_store": "Created",
                 "ship_to": {"name": "Ann Buyer", "address1": "1 Main St", "city": "Mayville", "state": "WI", "zip": "53050"}}, **k)


def setup(tmp_path, sups):
    db = dbm.DB(str(tmp_path / "f.db"))
    db.set_setting("suppliers", sups)
    db.set_setting("restock_targets", [{"upc": "012345678905", "sku": "rs-012345678905", "status": "listed", "title": "Mug", "price": 30, "qty": 5}])
    return db


def test_an_order_ships_by_itself_through_the_cheapest_supplier_and_tracking_reaches_the_store(tmp_path, monkeypatch):
    db = setup(tmp_path, [{"name": "Cheap", "order_url": "https://cheap.example/orders", "status_url": "https://cheap.example/orders/{order_id}"},
                          {"name": "Pricey", "order_email": "po@pricey.example"}])
    fulfill.remember_stock(db, {"Cheap": [{"upc": "012345678905", "stock": 40, "cost": 10, "ship": 4}],
                                "Pricey": [{"upc": "012345678905", "stock": 40, "cost": 14, "ship": 4}]})
    wm = Store([line(1)])
    calls = []

    def http(method, url, h, body):
        calls.append((method, url, body))
        return {"order_id": "C-77"} if method == "POST" else {"tracking_number": "1Z999AA10123456784", "carrier": "UPS"}
    out = fulfill.tick(db, stores={"walmart": wm}, http=http, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert out["intake"]["added"] == 1 and wm.acked == ["PO1"]
    assert calls[0][1] == "https://cheap.example/orders" and calls[0][2]["blind_ship"] and calls[0][2]["ship_to"]["zip"] == "53050"
    assert wm.shipped == [("PO1", ("1",), "UPS", "1Z999AA10123456784")]           # same run: ordered, tracked, confirmed
    o = dict(db.one("SELECT * FROM orders"))
    assert o["status"] == "confirmed" and o["supplier"] == "Cheap" and o["cost"] == 14.0
    assert db.one("SELECT amount FROM ledger WHERE kind='cogs'")["amount"] == -14.0    # money out: real profit on the dashboard
    from midas import restock
    assert wm.qty["rs-012345678905"] == min(restock.MAX_OFFER_QTY, 39 - restock.BUFFER)   # what's left, on every store
    fulfill.tick(db, stores={"walmart": wm}, http=http)
    assert db.one("SELECT COUNT(*) n FROM orders")["n"] == 1 and len(calls) == 2      # never ordered twice


def test_email_supplier_po_then_tracking_from_their_reply(tmp_path):
    db = setup(tmp_path, [{"name": "Mail Co", "order_email": "po@mail.example"}])
    fulfill.remember_stock(db, {"Mail Co": [{"upc": "012345678905", "stock": 9, "cost": 8, "ship": 3}]})
    wm, sent = Store([line(2)]), []
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda to, subj, body: (sent.append((to, subj, body)) or (True, "ok")),
                 search=lambda slug, a: (True, {"messages": []}))
    assert sent[0][0] == "po@mail.example" and "NV-1" in sent[0][1] and "blind" in sent[0][2] and "Mayville, WI 53050" in sent[0][2]
    assert db.one("SELECT status FROM orders")["status"] == "ordered"
    db.x("UPDATE orders SET next_try=0")
    reply = {"messages": [{"snippet": "NV-1 shipped via USPS tracking 9400111899223397650018"}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda slug, a: (True, reply))
    assert wm.shipped and wm.shipped[0][2:] == ("USPS", "9400111899223397650018")


def test_nobody_has_it_close_to_the_deadline_cancels_and_tells_the_owner(tmp_path):
    db = setup(tmp_path, [{"name": "Empty", "order_email": "po@e.example"}])
    fulfill.remember_stock(db, {"Empty": [{"upc": "012345678905", "stock": 0, "cost": 8, "ship": 3}]})
    wm = Store([line(3, ship_by=time.time() + 3600)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert wm.cancelled == [("PO3", ("1",))] and db.one("SELECT status FROM orders")["status"] == "cancelled"
    assert any(t.get("kind") == "order" for t in db.get_setting("_human_tasks"))


def test_far_deadline_retries_later_and_a_losing_sale_pauses_the_item(tmp_path):
    db = setup(tmp_path, [{"name": "Co", "order_email": "po@c.example"}])
    wm = Store([line(4, price=12.0)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    o = dict(db.one("SELECT * FROM orders"))
    assert o["status"] == "new" and o["next_try"] > time.time() and "stock" in o["note"]
    fulfill.remember_stock(db, {"Co": [{"upc": "012345678905", "stock": 20, "cost": 15, "ship": 4}]})
    db.x("UPDATE orders SET next_try=0")
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert db.one("SELECT status FROM orders")["status"] == "ordered" and wm.qty["rs-012345678905"] == 0   # sold at a loss: paused


def test_owner_tracking_and_tracking_patterns():
    assert fulfill.find_tracking("UPS 1Z999AA10123456784") == ("UPS", "1Z999AA10123456784")
    assert fulfill.find_tracking("FedEx #123456789012 on its way")[0] == "FedEx"
    assert fulfill.find_tracking("order 123456789012 confirmed") == (None, None)                    # bare numbers aren't guessed


def test_hundreds_of_orders_in_one_run(tmp_path):
    db = setup(tmp_path, [{"name": "Big", "order_url": "https://big.example/o"}])
    fulfill.remember_stock(db, {"Big": [{"upc": "012345678905", "stock": 5000, "cost": 5, "ship": 2}]})
    wm = Store([line(i) for i in range(250)])
    t = time.time()
    fulfill.tick(db, stores={"walmart": wm}, http=lambda m, u, h, b: {"id": "x"} if m == "POST" else {})
    assert db.one("SELECT COUNT(*) n FROM orders WHERE status='ordered'")["n"] == 250 and time.time() - t < 20
    assert len(fulfill.board(db)["orders"]) == 200 and fulfill.board(db)["counts"]["ordered"] == 250


def test_walmart_feed_is_verified_then_the_offer_goes_on_ebay_and_amazon_too(tmp_path, monkeypatch):
    from midas import restock, sellsites
    db = dbm.DB(str(tmp_path / "x.db"))
    monkeypatch.setattr(sellsites, "on", lambda name, db=None: True)
    db.set_setting("suppliers", [{"name": "S", "marketplaces": ["walmart", "ebay", "amazon"]}])
    fulfill.remember_stock(db, {"S": [{"upc": "1", "stock": 60}, {"upc": "2", "stock": 60}]})
    db.set_setting("restock_targets", [
        {"upc": "1", "sku": "rs-1", "status": "listed", "feed_id": "F1", "title": "LAMP-DESK BLK",
         "walmart_title": "Mainstays 18 inch Black Metal Desk Lamp with Flexible Neck", "description": "Distributor text.",
         "price": 20, "qty": 5},
        {"upc": "2", "sku": "rs-2", "status": "listed", "feed_id": "F2", "title": "Bad", "price": 20, "qty": 5}])

    class WM:
        def configured(self): return True
        def feed_status(self, fid):
            return {"feedStatus": "PROCESSED", "itemsFailed": 0} if fid == "F1" else \
                {"feedStatus": "PROCESSED", "itemsFailed": 1, "itemDetails": {"itemIngestionStatus": [{"ingestionErrors": {"ingestionError": [{"description": "brand not approved"}]}}]}}

    class EB:
        def configured(self): return True
        sent = {}

        def list_by_upc(self, sku, upc, title, price, qty, image=None, description="", **kw):
            self.sent[upc] = {"title": title, "description": description}
            return {"offer_id": "O1", "listing_id": "L1"}

    class AM:
        def configured(self): return True
        def asin_for_upc(self, upc): return "B00X"
        def create_offer(self, sku, asin, price, qty, **kw): return {}
    assert restock.verify(db, WM()) == {"accepted": 1, "rejected": 1}
    t = {x["upc"]: x for x in db.get_setting("restock_targets")}
    assert t["2"]["status"] == "approval" and "brand not approved" in t["2"]["error"]
    eb = EB()
    assert restock.cross_list(db, eb=eb, am=AM()) == {"ebay": 2, "amazon": 2}   # Walmart wanting approval for #2 never holds up the others
    # Walmart's exact name (cut at a word to eBay's 80), the distributor's own description: nothing made up
    assert eb.sent["1"] == {"title": "Mainstays 18 inch Black Metal Desk Lamp with Flexible Neck", "description": "Distributor text."}
    t = {x["upc"]: x for x in db.get_setting("restock_targets")}
    assert t["1"]["ebay_offer"] == "O1" and t["1"]["asin"] == "B00X" and t["2"]["ebay_offer"]


def test_owner_adds_edits_tests_pauses_and_removes_a_supplier(tmp_path, monkeypatch):
    from midas import hub, restock
    db = dbm.DB(str(tmp_path / "s.db"))
    assert hub.supplier_action(db, "save", {"name": "Kole", "order_email": "po@kole.example", "ship": "5.99"})["ok"]
    assert hub.supplier_action(db, "save", {"name": "Kole", "feed_url": "https://kole.example/f.csv"})["supplier"]["order_email"] == "po@kole.example"
    assert hub.supplier_action(db, "save", {"name": "X", "order_email": "nope"}).get("error")
    assert hub.supplier_action(db, "save", {"name": "X", "feed_url": "http://plain"}).get("error")
    monkeypatch.setattr(restock, "load_feed", lambda sup: [{"upc": "1", "stock": 4, "cost": 2, "ship": 1, "title": "A"}])
    r = hub.supplier_action(db, "test", {"name": "Kole"})
    assert r["items"] == 1 and r["in_stock"] == 1
    v = hub.suppliers_view(db)["suppliers"][0]
    assert v["ordering"] == "email" and v["items"] == 1 and v["ship"] == 5.99
    assert hub.supplier_action(db, "pause", {"name": "Kole"})["supplier"]["paused"] is True
    assert fulfill.sources(db, "1") == []                                          # paused suppliers get no orders
    assert hub.supplier_action(db, "delete", {"name": "Kole"})["ok"] and hub.suppliers_view(db)["suppliers"] == []


def test_listing_text_is_the_real_products_never_invented(tmp_path):
    from midas import creative, restock
    long = "Brand X Stainless Steel Insulated Water Bottle with Straw Lid and Carry Handle, 40 oz, Midnight Blue Color"
    cut = restock.fit_title(long)
    assert len(cut) <= 80 and long.startswith(cut) and long[len(cut)] in " ,"
    assert restock.source_text({"title": "DIST NAME", "walmart_title": "Walmart Name"})[0] == "Walmart Name"
    assert restock.source_text({"title": "DIST NAME", "walmart_title": ""}) == ("DIST NAME", "DIST NAME")
    assert restock._plain("<p>Keeps drinks cold&nbsp;24 hours.</p><ul><li>BPA free</li></ul>") == \
        "Keeps drinks cold 24 hours. BPA free"
    p = {"name": "Mainstays Desk Lamp", "avenue": "dropshipping", "niche": "walmart_gap",
         "data": {"walmart_gap": {"title": "Mainstays Desk Lamp", "description": "Walmart's description."}}}
    out = creative.listing_copy(p, offline=False)          # no LLM call for goods made by someone else
    assert out["title"] == "Mainstays Desk Lamp" and out["description"] == "Walmart's description."


def test_ideas_without_a_real_product_are_not_listed(tmp_path):
    from midas.engine import Engine
    db = dbm.DB(str(tmp_path / "x.db"))
    e = Engine(db, lab=True)
    oid = db.insert("opportunities", title="Ergonomic Posture Corrector Pro", avenue="dropshipping", niche="health",
                    status="queued", est_price=30, est_cost=8, score=0.9)
    assert e.launch(dict(db.one("SELECT * FROM opportunities WHERE id=?", (oid,)))) is None
    o = db.one("SELECT status, reason FROM opportunities WHERE id=?", (oid,))
    assert o["status"] == "skipped" and "real UPC" in o["reason"]
    assert db.one("SELECT COUNT(*) n FROM products")["n"] == 0
