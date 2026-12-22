"""No sales problems: cancelled orders never ship, unpaid orders are never taken, an order is never placed twice,
wrong numbers never become tracking, a distributor's 'no' moves the order on, and the books follow cancellations."""
import json
import time
import urllib.error

from midas import connectors, db as dbm, fulfill, sales_sync
from test_fulfill import Store, line, setup

UPC = "012345678905"


def run(db, wm, **k):
    k.setdefault("mail", lambda *a: (True, "x"))
    k.setdefault("search", lambda *a: (False, None))
    return fulfill.tick(db, stores={"walmart": wm}, **k)


def test_a_line_cancelled_before_ordering_never_ships_and_its_revenue_comes_out(tmp_path):
    db = setup(tmp_path, [{"name": "S", "order_email": "po@s.com"}])         # no stock: stays 'new'
    wm = Store([line(1)])
    run(db, wm)
    sales_sync.record_sale(db, "Mug 1", 30.0, 1, "walmart", sale_id="walmart-PO1")   # exactly as sales_sync books it
    wm.lines = [line(1, cancelled=True, status_at_store="Cancelled")]
    sent = []
    fulfill.remember_stock(db, {"S": [{"upc": UPC, "stock": 50, "cost": 8, "ship": 3}]})
    run(db, wm, mail=lambda *a: (sent.append(a) or (True, "x")))
    assert db.one("SELECT status FROM orders")["status"] == "cancelled" and sent == []     # never ordered
    rev = db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]
    assert rev == 0.0                                          # booked 30, the cancelled line's 30 back out
    run(db, wm)
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"] == 0.0    # once only


def test_a_line_cancelled_after_ordering_tells_the_distributor(tmp_path, monkeypatch):
    db = setup(tmp_path, [{"name": "S", "order_email": "po@s.com"}])
    fulfill.remember_stock(db, {"S": [{"upc": UPC, "stock": 50, "cost": 8, "ship": 3}]})
    wm = Store([line(2)])
    run(db, wm)
    assert db.one("SELECT status FROM orders")["status"] == "ordered"
    from midas import gmail_composio
    mails = []
    monkeypatch.setattr(gmail_composio, "send", lambda to, subj, body="", **k: (mails.append((to, subj)) or (True, "ok")))
    wm.lines = [line(2, cancelled=True, status_at_store="Cancelled")]
    run(db, wm)
    assert mails == [("po@s.com", "CANCEL purchase order NV-1")]
    assert db.one("SELECT status FROM orders")["status"] == "cancelled"


def test_an_order_that_may_have_gone_through_is_never_sent_again(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_url": "https://a/orders"}, {"name": "B", "order_email": "po@b.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}],
                                "B": [{"upc": UPC, "stock": 50, "cost": 9, "ship": 3}]})
    calls, mails = [], []

    def http(method, url, h, body):
        calls.append(h.get("Idempotency-Key"))
        raise TimeoutError("read timed out")
    wm = Store([line(3)])
    run(db, wm, http=http, mail=lambda *a: (mails.append(a) or (True, "x")))
    run(db, wm, http=http, mail=lambda *a: (mails.append(a) or (True, "x")))
    o = dict(db.one("SELECT * FROM orders"))
    assert calls == ["NV-1"] and mails == []                   # once, with an idempotency key; B never asked
    assert o["status"] == "ordered" and "not confirmed" in o["note"]
    assert any("can't ship twice" in t["title"] for t in db.get_setting("_human_tasks"))


def test_a_refusal_in_the_answer_moves_on_to_the_next_distributor(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_url": "https://a/orders"}, {"name": "B", "order_email": "po@b.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}],
                                "B": [{"upc": UPC, "stock": 50, "cost": 9, "ship": 3}]})
    mails = []
    run(db, Store([line(4)]), http=lambda *a: {"status": "rejected", "message": "out of stock"},
        mail=lambda *a: (mails.append(a) or (True, "x")))
    o = dict(db.one("SELECT * FROM orders"))
    assert o["status"] == "ordered" and o["supplier"] == "B" and o["tried"] == "A" and len(mails) == 1
    assert db.one("SELECT stock FROM supplier_stock WHERE supplier='A'")["stock"] == 0


def test_numbers_that_arent_tracking_are_never_sent_and_a_no_reroutes(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}, {"name": "B", "order_email": "po@b.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}],
                                "B": [{"upc": UPC, "stock": 50, "cost": 9, "ship": 3}]})
    wm = Store([line(5)])
    run(db, wm)
    db.x("UPDATE orders SET next_try=0")
    quoted = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText":
              f"Thanks, we'll ship by FedEx soon. Call 9205551234.\n\nOn Mon, Dec 12, Northvale wrote:\n> UPC: {UPC}"}]}
    run(db, wm, search=lambda *a: (True, quoted))
    assert db.one("SELECT status FROM orders")["status"] == "ordered" and not wm.shipped     # UPC/phone not taken
    db.x("UPDATE orders SET next_try=0")
    no = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "Sorry, this item is out of stock."}]}
    mails = []
    run(db, wm, search=lambda *a: (True, no), mail=lambda *a: (mails.append(a[0]) or (True, "x")))
    o = dict(db.one("SELECT * FROM orders"))
    assert o["supplier"] == "B" and o["tried"] == "A" and mails == ["po@a.com", "po@b.com"]   # A told to cancel, then B
    cogs = db.one("SELECT SUM(amount) s FROM ledger WHERE kind='cogs'")["s"]
    assert round(cogs, 2) == -12.0                               # A's cost taken back out, B's booked
    assert fulfill.find_tracking("Shipped USPS 9400111899223397650018", [UPC]) == ("USPS", "9400111899223397650018")
    assert fulfill.find_tracking("ref 9400111899223397650011 order", []) == (None, None)   # bad check digit, no context


def test_an_upload_that_already_went_through_counts_as_done(tmp_path):
    db = setup(tmp_path, [{"name": "S", "order_email": "po@s.com"}])
    fulfill.remember_stock(db, {"S": [{"upc": UPC, "stock": 50, "cost": 8, "ship": 3}]})
    wm = Store([line(6)])
    run(db, wm)
    fulfill.add_tracking(db, 1, "UPS", "1Z999AA10123456784")

    def dup(*a, **k):
        raise RuntimeError("HTTP Error 400: line already shipped")
    wm.ship = dup
    run(db, wm)
    assert db.one("SELECT status FROM orders")["status"] == "confirmed"


def test_stores_only_hand_over_paid_open_unshipped_units(monkeypatch):
    def fake(method, url, h=None, body=None, **k):
        if "sell/fulfillment" in url and "lastmodifieddate" not in url:
            return {"total": 3, "orders": [
                {"orderId": "E1", "orderPaymentStatus": "PENDING", "lineItems": [{"lineItemId": "a", "quantity": 1}]},
                {"orderId": "E2", "orderPaymentStatus": "PAID", "cancelStatus": {"cancelState": "CANCEL_REQUESTED"},
                 "lineItems": [{"lineItemId": "b", "quantity": 1}]},
                {"orderId": "E3", "orderPaymentStatus": "PAID", "lineItems": [
                    {"lineItemId": "c", "quantity": 2, "lineItemFulfillmentStatus": "FULFILLED"},
                    {"lineItemId": "d", "quantity": 1}]}]}
        if "lastmodifieddate" in url:
            return {"total": 2, "orders": [{"orderId": "E1", "orderPaymentStatus": "PENDING"},
                                           {"orderId": "E3", "orderPaymentStatus": "PAID", "pricingSummary": {"priceSubtotal": {"value": "20"}},
                                            "lineItems": [{"title": "x", "quantity": 1}]}]}
        return {}
    monkeypatch.setattr(connectors, "_req", fake)
    eb = connectors.EBay()
    monkeypatch.setattr(eb, "_h", lambda: {})
    got = {(l["order_id"], l["line_id"], l["cancelled"]) for l in eb.open_orders()}
    assert got == {("E2", "b", False), ("E3", "d", False)}      # unpaid E1 skipped, shipped line c skipped
    assert [l["cancel_requested"] for l in eb.open_orders() if l["order_id"] == "E2"] == [True]   # a request: held, not cancelled
    assert [s["id"] for s in eb.sales_since("2026-01-01T00:00:00.000Z")] == ["E3"]

    def wfake(method, url, h=None, body=None, **k):
        st = lambda s: {"orderLineStatus": [{"status": s}]}
        return {"list": {"elements": {"order": [{"purchaseOrderId": "W1", "orderLines": {"orderLine": [
            {"lineNumber": 1, "orderLineStatuses": st("Created"), "orderLineQuantity": {"amount": "2"},
             "charges": {"charge": [{"chargeType": "PRODUCT", "chargeAmount": {"amount": 40}}]}, "item": {"sku": "rs-1"}},
            {"lineNumber": 2, "orderLineStatuses": st("Cancelled"), "orderLineQuantity": {"amount": "1"},
             "charges": {"charge": [{"chargeType": "PRODUCT", "chargeAmount": {"amount": 25}}]}, "item": {"sku": "rs-2"}}]}}]},
            "meta": {}}}
    monkeypatch.setattr(connectors, "_req", wfake)
    wm = connectors.Walmart()
    monkeypatch.setattr(wm, "_h", lambda: {})
    lines = {l["line_id"]: l for l in wm.open_orders("2026-01-01T00:00:00Z")}
    assert lines["1"]["qty"] == 2 and not lines["1"]["cancelled"] and lines["2"]["cancelled"]
    assert wm.sales_since("x") == [{"id": "W1", "title": "", "amount": 40.0, "qty": 2, "skus": ["rs-1"], "lines": {"1": 40.0}}]
    sent = {}
    monkeypatch.setattr(connectors, "_req", lambda m, u, h=None, body=None, **k: sent.update(body=body) or {})
    wm.ship("W1", ["1"], "UPS", "1Z999AA10123456784", qty_by_line={"1": 2})
    assert sent["body"]["orderShipment"]["orderLines"]["orderLine"][0]["orderLineStatuses"]["orderLineStatus"][0][
        "statusQuantity"]["amount"] == "2"


def test_only_one_order_pass_at_a_time_and_a_crash_mid_order_is_held(tmp_path):
    db = setup(tmp_path, [{"name": "S", "order_email": "po@s.com"}])
    fulfill.remember_stock(db, {"S": [{"upc": UPC, "stock": 50, "cost": 8, "ship": 3}]})
    fulfill._PASS.acquire()
    try:
        assert "busy" in run(db, Store([line(7)]))
    finally:
        fulfill._PASS.release()
    run(db, Store([line(7)]))
    db.x("UPDATE orders SET status='placing', updated=?", (time.time() - 3600,))      # the server died mid-placement
    mails = []
    run(db, Store([line(7)]), mail=lambda *a: (mails.append(a) or (True, "x")))
    assert mails == [] and db.one("SELECT status FROM orders")["status"] == "problem"
    assert any("interrupted" in t["title"] for t in db.get_setting("_human_tasks"))


def test_a_cost_rise_lifts_the_price_before_anything_sells_at_a_loss(tmp_path, monkeypatch):
    from midas import restock, stock
    db = dbm.DB(str(tmp_path / "c.db"))
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ["walmart", "ebay"]}])
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "title": "Mug", "price": 20.0,
                                        "floor": 15.30, "cost": 6, "ship": 2, "min_profit": 5, "ebay_offer": "O1"}])
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 50, "cost": 6, "ship": 2}]})

    class W:
        prices = []

        def set_price(self, sku, p):
            self.prices.append(p)
    w = W()
    assert stock.cost_guard(db, {"walmart": w}) == {"raised": 0}
    pushed = []
    monkeypatch.setattr(restock, "_push_others", lambda db, ts: pushed.extend(t["price"] for t in ts))
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 50, "cost": 14, "ship": 2}]})   # cost went up $8
    assert stock.cost_guard(db, {"walmart": w}) == {"raised": 1}
    t = db.get_setting("restock_targets")[0]
    assert t["floor"] == 24.71 and t["price"] == 24.71 and w.prices == [24.71] and pushed == [24.71]
    assert round(t["price"] * (1 - restock.REFERRAL) - 16, 2) >= 5.0                # still keeps the $5


def test_a_price_change_never_moves_another_stores_stock(tmp_path, monkeypatch):
    from midas import restock, stock
    db = dbm.DB(str(tmp_path / "p.db"))
    stock.ensure(db)
    db.x("INSERT INTO store_qty(upc, channel, qty) VALUES (?, 'ebay', 0)", (UPC,))
    sent = {}

    class E:
        def configured(self):
            return True

        def set_quantities(self, rows):
            sent["rows"] = rows
    monkeypatch.setattr(connectors, "get", lambda n: E() if n == "ebay" else None)
    restock._push_others(db, [{"upc": UPC, "sku": f"rs-{UPC}", "ebay_offer": "O1", "qty": 9, "price": 25.0}])
    assert sent["rows"] == [{"sku": f"rs-{UPC}", "offer_id": "O1", "quantity": 0, "price": 25.0}]   # eBay's own 0, not 9
