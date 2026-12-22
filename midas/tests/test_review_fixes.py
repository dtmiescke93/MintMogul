"""Regression tests for the independent code review (2026-12-13). Each test reproduces one finding."""
import time

from midas import db as dbm, fulfill, stock
from test_fulfill import Store, line, setup

UPC = "012345678905"
ALL = ["walmart", "ebay", "amazon"]


class SellingStore:
    """Like a real marketplace: its own count goes down when something sells."""

    def __init__(self):
        self.qty = {}

    def set_inventory(self, sku, q):
        self.qty[sku] = q

    set_quantity = set_inventory

    def get_inventory(self, sku):
        return self.qty.get(sku)

    def sell(self, sku, n=1):
        self.qty[sku] -= n


def _one_item(tmp_path, n=200):
    db = dbm.DB(str(tmp_path / "s.db"))
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ALL}])
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "title": "Mug", "price": 30}])
    stock.refresh(db, {"A": [{"upc": UPC, "stock": n, "cost": 8, "ship": 3}]})
    return db


# ---- C1: a slow seller's store count drained to 0 and was never put back
def test_the_hourly_check_tops_a_store_back_up_after_it_sold_some(tmp_path):
    db, wm = _one_item(tmp_path), SellingStore()
    stock.push(db, stores={"walmart": wm})
    assert wm.qty[f"rs-{UPC}"] == 10
    wm.sell(f"rs-{UPC}", 4)                           # the store lowered its own count on 4 sales
    stock.check(db, stores={"walmart": wm})
    stock.push(db, stores={"walmart": wm})
    assert wm.qty[f"rs-{UPC}"] == 10


def test_an_order_coming_in_tops_the_store_back_up_at_once(tmp_path):
    db = _one_item(tmp_path)
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ALL, "order_email": "po@a.com"}])

    class W(Store, SellingStore):
        def __init__(self, lines):
            Store.__init__(self, lines)
            SellingStore.__init__(self)
    wm = W([])
    stock.push(db, stores={"walmart": wm})
    wm.sell(f"rs-{UPC}", 1)
    wm.lines = [line(1)]
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert wm.qty[f"rs-{UPC}"] == 10                  # 199 still sellable: the store shows its full 10 again


# ---- C2: a delay reply rerouted the order without cancelling it at the first distributor
def _placed(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}, {"name": "B", "order_email": "po@b.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}],
                                "B": [{"upc": UPC, "stock": 50, "cost": 9, "ship": 3}]})
    wm = Store([line(1)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    db.x("UPDATE orders SET next_try=0")
    return db, wm


def test_a_backorder_or_delay_reply_is_not_a_decline(tmp_path):
    db, wm = _placed(tmp_path)
    mails = []
    reply = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "It is on back order for 2 days and will ship Thursday."}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (mails.append(a[0]) or (True, "x")), search=lambda *a: (True, reply))
    o = db.one("SELECT * FROM orders")
    assert o["status"] == "ordered" and o["supplier"] == "A" and mails == []      # not rerouted, nothing re-sent
    assert any("NV-1" in t["title"] and "back order" in t["title"].lower() for t in db.get_setting("_human_tasks"))


def test_a_real_decline_cancels_at_the_first_distributor_before_rerouting(tmp_path):
    db, wm = _placed(tmp_path)
    mails = []
    reply = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "Sorry, this item is out of stock."}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda to, subj, body: (mails.append((to, subj)) or (True, "x")),
                 search=lambda *a: (True, reply))
    assert ("po@a.com", "CANCEL purchase order NV-1") in mails
    assert db.one("SELECT supplier FROM orders")["supplier"] == "B"


# ---- C3: one email listing several orders put the first tracking number on all of them
def test_each_order_gets_only_its_own_tracking_from_a_summary_email(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    wm = Store([line(1), line(2)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    db.x("UPDATE orders SET next_try=0")
    summary = {"messages": [{"subject": "Shipments today", "messageText":
               "NV-1 shipped UPS 1Z999AA10123456784\nNV-2 shipped UPS 1Z999AA10123456791"}]}
    fulfill.track(db, search=lambda *a: (True, summary))
    got = {r["id"]: r["tracking"] for r in db.q("SELECT id, tracking FROM orders")}
    assert got == {1: "1Z999AA10123456784", 2: "1Z999AA10123456791"}


def test_a_number_that_cant_be_tied_to_one_order_is_never_used(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    wm = Store([line(1), line(2)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    db.x("UPDATE orders SET next_try=0")
    both = {"messages": [{"subject": "Re: NV-1 and NV-2", "messageText": "Both shipped, UPS 1Z999AA10123456784"}]}
    fulfill.track(db, search=lambda *a: (True, both))
    assert [r["tracking"] for r in db.q("SELECT tracking FROM orders")] == [None, None]
    assert fulfill._reply_texts({"weird": "NV-1 UPS 1Z999AA10123456784"}) == []      # no whole-result fallback


# ---- C4: the assistant's retry could re-order a shipped or cancelled line
def test_retry_only_works_on_lines_that_were_never_ordered(tmp_path, monkeypatch):
    from midas import agent
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    for i, st in enumerate(("shipped", "confirmed", "cancelled", "ordered", "problem"), 1):
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
             "VALUES ('walmart', ?, '1', ?, 'x', 1, 20, ?, ?, ?)", (f"P{i}", UPC, st, time.time(), time.time()))
    monkeypatch.setattr(agent, "get_db", lambda: db)
    for i in range(1, 5):
        assert "error" in agent.t_orders("retry", id=i)
    assert agent.t_orders("retry", id=5)["ok"]
    assert [r["status"] for r in db.q("SELECT status FROM orders ORDER BY id")] == \
        ["shipped", "confirmed", "cancelled", "ordered", "new"]


# ---- I5: an eBay buyer's cancel *request* (IN_PROGRESS) was treated as a finished cancel
def test_an_ebay_cancel_request_is_held_not_cancelled(monkeypatch):
    from midas import connectors
    order = {"orderId": "E1", "orderPaymentStatus": "PAID", "cancelStatus": {"cancelState": "IN_PROGRESS"},
             "lineItems": [{"lineItemId": "L1", "sku": f"rs-{UPC}", "quantity": 1, "lineItemCost": {"value": "20"}}]}
    monkeypatch.setattr(connectors, "_req", lambda *a, **k: {"orders": [order], "total": 1})
    eb = connectors.EBay.__new__(connectors.EBay)
    monkeypatch.setattr(eb, "_h", lambda: {}, raising=False)
    ln = eb.open_orders()[0]
    assert ln["cancelled"] is False and ln["cancel_requested"] is True


def test_a_line_with_a_cancel_request_is_not_ordered_and_the_owner_is_asked(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    mails = []
    wm = Store([line(1, cancel_requested=True)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (mails.append(a) or (True, "x")), search=lambda *a: (False, None))
    assert mails == [] and db.one("SELECT status FROM orders")["status"] == "new"
    assert any("cancel" in t["title"].lower() for t in db.get_setting("_human_tasks"))


# ---- I6: "handled" by the owner was undone by the self-check (no tracking -> back to 'ordered')
def test_an_order_the_owner_handled_stays_handled(tmp_path):
    from midas import doctor
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
         "VALUES ('walmart', 'P1', '1', ?, 'x', 1, 20, 'problem', ?, ?)", (UPC, time.time(), time.time()))
    assert fulfill.owner_action(db, 1, "handled")["ok"]
    doctor.tick(db, stores={})
    assert db.one("SELECT status FROM orders")["status"] == "confirmed"


# ---- I7: a price the owner set on purpose was overridden / paused by the automatic guards
def test_the_owners_own_price_is_not_raised_or_paused(tmp_path):
    db = _one_item(tmp_path)
    t = db.get_setting("restock_targets")
    t[0].update(price=12, floor=20, owner_price=True)
    db.set_setting("restock_targets", t)
    stock.cost_guard(db, stores={})
    assert db.get_setting("restock_targets")[0]["price"] == 12
    o = {"id": 1, "channel": "walmart", "order_id": "P1", "upc": UPC, "price": 12.0, "title": "Mug"}
    fulfill._guard_profit(db, o, 11.0, stores={})
    assert not db.get_setting("restock_targets")[0].get("loss_paused")


# ---- I9: an order interrupted mid-send lost which distributor it went to, so a cancel never reached them
def test_an_interrupted_send_still_gets_a_cancel_to_that_distributor(tmp_path):
    import pytest
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})

    def dies(*a):
        raise KeyboardInterrupt                      # the machine stops mid-send
    with pytest.raises(KeyboardInterrupt):
        fulfill.tick(db, stores={"walmart": Store([line(1)])}, mail=dies, search=lambda *a: (False, None))
    db.x("UPDATE orders SET updated=updated-3600")
    fulfill.tick(db, stores={"walmart": Store([line(1)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert db.one("SELECT status FROM orders")["status"] == "problem"
    sent = []
    import midas.gmail_composio as g
    orig = g.send
    g.send = lambda to, subj, body="", **k: (sent.append((to, subj)) or (True, "x"))
    try:
        fulfill.tick(db, stores={"walmart": Store([line(1, cancelled=True)])}, mail=lambda *a: (True, "x"),
                     search=lambda *a: (False, None))
    finally:
        g.send = orig
    assert ("po@a.com", "CANCEL purchase order NV-1") in sent


# ---- I10: the PO's ship-by date was written in the server's clock (UTC), a day late for evening deadlines
def test_the_ship_by_date_on_a_po_is_the_us_central_date(monkeypatch):
    import calendar
    deadline = calendar.timegm((2026, 12, 15, 3, 0, 0))          # 9 pm Dec 14 in Wisconsin
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    o = {"id": 1, "title": "Mug", "upc": UPC, "qty": 1, "method": "Standard", "ship_by": deadline,
         "ship_to": '{"name": "Ann", "address1": "1 Main", "city": "X", "state": "WI", "zip": "53050"}'}
    txt = fulfill._po_text(o, {"name": "A"}, "NV-1", {"name": "Ann", "address1": "1 Main", "city": "X", "state": "WI", "zip": "53050"})
    assert "Dec 14" in txt and "Dec 15" not in txt


# ---- I11: a busy inbox (200+ "NV-" emails in 3 days) hid some orders' tracking
def test_an_order_missing_from_a_full_batch_is_searched_on_its_own(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    fulfill.tick(db, stores={"walmart": Store([line(1)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    db.x("UPDATE orders SET next_try=0")
    full = {"messages": [{"subject": f"Re: NV-{9000 + i}", "messageText": "thanks"} for i in range(200)]}
    own = {"messages": [{"subject": "Re: NV-1", "messageText": "Shipped UPS 1Z999AA10123456784"}]}
    fulfill.track(db, search=lambda tool, args: (True, own if '"NV-1"' in args["query"] else full))
    assert db.one("SELECT tracking FROM orders")["tracking"] == "1Z999AA10123456784"


# ---- I8: revenue for a cancelled line was taken out even when it was never booked, and at the wrong amount
def test_a_cancelled_line_comes_out_of_revenue_only_if_and_as_it_was_booked(tmp_path, monkeypatch):
    from midas import connectors, sales_sync
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)

    class WM:
        def configured(self):
            return True

        def sales_since(self, iso):            # line 2 was cancelled before this sync: the store left it out
            return [{"id": "PO1", "title": "Mug", "amount": 25.0, "qty": 1, "lines": {"1": 25.0}}]
    monkeypatch.setattr(connectors, "get", lambda n: WM() if n == "walmart" else None)
    sales_sync.sync(db)
    rev = lambda: round(db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue'")["s"], 2)
    assert rev() == 25.0
    for ln in ("1", "2"):
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
             "VALUES ('walmart', 'PO1', ?, ?, 'Mug', 1, 30, 'new', ?, ?)", (ln, UPC, time.time(), time.time()))
    fulfill._store_cancelled(db, dict(db.one("SELECT * FROM orders WHERE line_id='2'")))
    assert rev() == 25.0                       # never booked: nothing taken out
    fulfill._store_cancelled(db, dict(db.one("SELECT * FROM orders WHERE line_id='1'")))
    assert rev() == 0.0                        # booked 25: exactly 25 out (not the 30 list price)


# ---- I12: orders and stock waited behind the slow main cycle (research, scans), so 5 minutes could be 30+
def test_orders_and_stock_run_on_their_own_while_the_main_cycle_is_busy(tmp_path, monkeypatch):
    import threading
    from midas import engine as E
    db = dbm.DB(str(tmp_path / "e.db"))
    eng = E.Engine(db=db, seed=1)
    ran, busy = [], threading.Event()
    monkeypatch.setattr(fulfill, "tick", lambda d, *a, **k: ran.append("orders") or {})
    monkeypatch.setattr(stock, "tick", lambda d, *a, **k: ran.append("stock") or {})
    assert eng.lock.acquire()                       # the main cycle is mid-way through a long stage
    try:
        t = threading.Thread(target=eng.sales_pass, daemon=True)
        t.start()
        t.join(10)
    finally:
        eng.lock.release()
    assert {"orders", "stock"} <= set(ran)
    src = __import__("inspect").getsource(E.Engine._tick)
    import re
    assert not re.search(r"(?<![a-z])(fulfill|stock)\.tick", src)   # only the sales thread runs them: never twice at once


# ---- I13: every 5 minutes Amazon was asked for the address + items of every order already saved (rate limits)
def test_amazon_orders_already_saved_are_not_fetched_again(monkeypatch):
    from midas import connectors
    calls = []

    def req(method, url, *a, **k):
        calls.append(url)
        return {"orders": [{"orderId": "A1", "fulfillment": {"fulfillmentStatus": "UNSHIPPED"}, "orderItems": [{"orderItemId": "i1", "quantityOrdered": 1, "product": {}}]},
                       {"orderId": "A2", "fulfillment": {"fulfillmentStatus": "CANCELLED"}, "orderItems": [{"orderItemId": "i2", "quantityOrdered": 1, "product": {}}]}]}
    monkeypatch.setattr(connectors, "_req", req)
    az = connectors.AmazonSP.__new__(connectors.AmazonSP)
    monkeypatch.setattr(az, "_h", lambda: {}, raising=False)
    out = az.open_orders("2026-12-01T00:00:00Z", known={"A1": ["i1"], "A2": ["i2"]})
    assert len(calls) == 1                                    # just the list: nothing per saved order
    assert [(o["order_id"], o["line_id"], o["cancelled"]) for o in out] == [("A1", "i1", False), ("A2", "i2", True)]


# ---- I13: an order still open after 14 days fell out of the window, so its cancellation was never seen
def test_the_order_window_reaches_back_to_the_oldest_open_order(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    old = time.time() - 20 * 86400
    db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
         "VALUES ('walmart', 'P1', '1', ?, 'x', 1, 20, 'ordered', ?, ?)", (UPC, old, old))
    seen = []

    class W(Store):
        def open_orders(self, since):
            seen.append(since)
            return []
    fulfill.intake(db, stores={"walmart": W([])})
    assert seen and seen[0] <= time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(old))


# ---- minor: Gmail's 500/day sending limit is a rolling 24 hours, not a calendar day
def test_the_po_email_cap_counts_the_last_24_hours(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    fulfill.ensure(db)
    now = time.time()
    yesterday_evening = now - (now - time.timezone) % 86400 - 60   # 23:59 yesterday (server clock): within 24 h
    with db.lock:
        db.conn.executemany("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, supplier, "
                            "supplier_order, placed_ts, created, updated) VALUES ('walmart', ?, '1', ?, 'x', 1, 20, 'shipped', "
                            "'A', ?, ?, ?, ?)", [(f"X{i}", UPC, f"NV-{i}", yesterday_evening, yesterday_evening, yesterday_evening)
                                                 for i in range(fulfill.EMAIL_DAILY_MAX)])
        db.conn.commit()
    mails = []
    fulfill.tick(db, stores={"walmart": Store([line(1)])}, mail=lambda *a: (mails.append(a) or (True, "x")),
                 search=lambda *a: (False, None))
    assert mails == []


# ---- minor: Walmart refuses carrier "Other" unless it's sent as otherCarrier
def test_walmart_gets_an_unlisted_carrier_as_other_carrier(monkeypatch):
    from midas import connectors
    sent = []
    monkeypatch.setattr(connectors, "_req", lambda m, u, h, body=None, *a, **k: sent.append(body) or {})
    wm = connectors.Walmart.__new__(connectors.Walmart)
    monkeypatch.setattr(wm, "_h", lambda: {}, raising=False)
    wm.ship("PO1", ["1"], "Veho", "VH1234567890123", url="https://track.shipveho.com/VH1234567890123")
    wm.ship("PO2", ["1"], "UPS", "1Z999AA10123456784")
    cn = [b["orderShipment"]["orderLines"]["orderLine"][0]["orderLineStatuses"]["orderLineStatus"][0]["trackingInfo"]["carrierName"]
          for b in sent]
    assert cn == [{"otherCarrier": "Veho"}, {"carrier": "UPS"}]


# ---- minor: the self-check now has its own thread too; a manual run at the same moment must not overlap it
def test_the_self_check_never_runs_twice_at_once(tmp_path, monkeypatch):
    import threading
    from midas import doctor
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    inside, release = threading.Event(), threading.Event()
    orig = doctor.CHECKS[0]

    def slow(run, *a, **k):
        inside.set()
        release.wait(5)
        return orig(run, *a, **k)
    slow.__name__ = orig.__name__
    monkeypatch.setattr(doctor, "CHECKS", [slow] + list(doctor.CHECKS[1:]))
    t = threading.Thread(target=doctor.tick, args=(db,), kwargs={"stores": {}})
    t.start()
    inside.wait(5)
    second = doctor.tick(db, stores={})
    release.set()
    t.join(10)
    assert second.get("busy") is True


# ======== second review (2026-12-13) ========
def _rerouted(tmp_path):
    """NV-1 went to A, A said out of stock, it's now with B."""
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}, {"name": "B", "order_email": "po@b.com"},
                          {"name": "C", "order_email": "po@c.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}],
                                "B": [{"upc": UPC, "stock": 50, "cost": 6, "ship": 3}],
                                "C": [{"upc": UPC, "stock": 50, "cost": 7, "ship": 3}]})
    wm = Store([line(1)])
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    db.x("UPDATE orders SET next_try=0")
    no = {"messages": [{"subject": "Re: Purchase order NV-1", "sender": "Sales <po@a.com>", "messageText": "Sorry, out of stock."}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (True, no))
    assert db.one("SELECT supplier FROM orders")["supplier"] == "B"
    db.x("UPDATE orders SET next_try=0")
    return db, wm, no


def test_an_old_decline_from_the_first_distributor_never_cancels_the_next_one(tmp_path):
    db, wm, no = _rerouted(tmp_path)
    mails = []
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda to, s, b: (mails.append((to, s)) or (True, "x")),
                 search=lambda *a: (True, no))                 # Gmail still finds A's old reply
    assert db.one("SELECT supplier FROM orders")["supplier"] == "B" and mails == []


def test_a_reply_from_before_the_order_was_placed_is_ignored(tmp_path):
    db, wm, _ = _rerouted(tmp_path)
    old = {"messages": [{"subject": "Re: NV-1", "messageTimestamp": "2020-01-01T00:00:00Z", "messageText": "UPS 1Z999AA10123456784"}]}
    fulfill.track(db, search=lambda *a: (True, old))
    assert db.one("SELECT tracking FROM orders")["tracking"] is None


def test_no_reroute_when_the_cancel_to_the_first_distributor_didnt_send(tmp_path):
    db, wm = _placed(tmp_path)
    reply = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "Sorry, this item is out of stock."}]}
    mails = []

    def mail(to, subj, body):
        mails.append(to)
        return (False, "gmail down") if subj.startswith("CANCEL") else (True, "x")
    fulfill.tick(db, stores={"walmart": wm}, mail=mail, search=lambda *a: (True, reply))
    o = db.one("SELECT * FROM orders")
    assert o["status"] == "problem" and o["supplier"] == "A" and "po@b.com" not in mails
    assert any("cancel" in t["title"].lower() for t in db.get_setting("_human_tasks"))


def test_a_normal_ships_on_reply_is_not_a_delay(tmp_path):
    db, wm = _placed(tmp_path)
    ack = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "Got it, it ships on Monday. Our meta team says hi."}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda *a: (True, "x"), search=lambda *a: (True, ack))
    assert not db.get_setting("_human_tasks")
    assert db.one("SELECT next_try FROM orders")["next_try"] - time.time() < 2 * 3600


def test_handled_refuses_cancelled_lines_and_lines_being_placed(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    for st in ("cancelled", "placing"):
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
             "VALUES ('walmart', ?, '1', ?, 'x', 1, 20, ?, ?, ?)", (st, UPC, st, time.time(), time.time()))
    assert "error" in fulfill.owner_action(db, 1, "handled") and "error" in fulfill.owner_action(db, 2, "handled")
    assert [r["status"] for r in db.q("SELECT status FROM orders ORDER BY id")] == ["cancelled", "placing"]


def test_saved_amazon_orders_still_come_back_so_unshipped_ones_are_rechecked(monkeypatch):
    from midas import connectors
    monkeypatch.setattr(connectors, "_req", lambda m, url, *a, **k: {"orders": [{"orderId": "A1", "fulfillment": {
        "fulfillmentStatus": "UNSHIPPED"}, "orderItems": [{"orderItemId": "i1", "quantityOrdered": 1, "product": {}}]}]})
    az = connectors.AmazonSP.__new__(connectors.AmazonSP)
    monkeypatch.setattr(az, "_h", lambda: {}, raising=False)
    out = az.open_orders("2026-12-01T00:00:00Z", known={"A1": ["i1"]})
    assert [(o["order_id"], o["line_id"], o["cancelled"]) for o in out] == [("A1", "i1", False)]


def test_a_buyer_cancel_during_a_send_reaches_that_distributor(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, sending, created, updated) "
         "VALUES ('walmart', 'P1', '1', ?, 'x', 1, 20, 'placing', 'A', ?, ?)", (UPC, time.time(), time.time()))
    sent = []
    import midas.gmail_composio as g
    orig = g.send
    g.send = lambda to, subj, body="", **k: (sent.append(to) or (True, "x"))
    try:
        fulfill._store_cancelled(db, dict(db.one("SELECT * FROM orders")))
    finally:
        g.send = orig
    assert sent == ["po@a.com"]


def test_stock_reaches_the_stores_while_a_slow_listing_job_holds_the_lock(tmp_path):
    import threading
    from midas import restock
    db, wm = _one_item(tmp_path), SellingStore()
    held, done = threading.Event(), threading.Event()

    def slow_job():
        with restock._LOCK:
            held.set()
            done.wait(30)
    threading.Thread(target=slow_job, daemon=True).start()
    held.wait(5)
    t0 = time.time()
    try:
        stock.push(db, stores={"walmart": wm})
    finally:
        done.set()
    assert wm.qty.get(f"rs-{UPC}") == 10 and time.time() - t0 < 15


def test_a_loss_pauses_the_item_even_while_the_lock_is_busy(tmp_path):
    import threading
    from midas import restock
    db, wm = _one_item(tmp_path), SellingStore()
    stock.push(db, stores={"walmart": wm})
    held, done = threading.Event(), threading.Event()

    def slow_job():
        with restock._LOCK:
            held.set()
            done.wait(30)
    threading.Thread(target=slow_job, daemon=True).start()
    held.wait(5)
    t0 = time.time()
    try:
        fulfill._guard_profit(db, {"id": 1, "channel": "walmart", "order_id": "P1", "upc": UPC, "price": 10.0, "title": "Mug"},
                              11.0, stores={"walmart": wm})
        stock.push(db, stores={"walmart": wm})
        assert wm.qty[f"rs-{UPC}"] == 0 and time.time() - t0 < 15   # paused at once, before the flag reaches the list
    finally:
        done.set()
    stock.push(db, stores={"walmart": wm})                    # lock free again: the pause is written into the list
    assert db.get_setting("restock_targets")[0].get("loss_paused") and wm.qty[f"rs-{UPC}"] == 0


# ======== third review (2026-12-13) ========
def test_a_slow_older_push_never_overwrites_a_newer_lowering(tmp_path):
    import threading
    db = _one_item(tmp_path)
    go, inside = threading.Event(), threading.Event()

    class Slow(SellingStore):
        def set_inventory(self, sku, q):
            if q > 0 and not inside.is_set():
                inside.set()
                go.wait(10)                        # the old push's raise is still on its way to the store
            self.qty[sku] = q
    wm = Slow()
    a = threading.Thread(target=stock.push, args=(db,), kwargs={"stores": {"walmart": wm}})
    a.start()
    inside.wait(5)
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 0, "cost": 8, "ship": 3}]})   # distributor sold out meanwhile
    b = threading.Thread(target=stock.push, args=(db,), kwargs={"stores": {"walmart": wm}})
    b.start()
    time.sleep(0.5)
    go.set()
    a.join(10)
    b.join(10)
    assert wm.qty[f"rs-{UPC}"] == 0


def test_the_owner_putting_an_item_back_on_sale_clears_a_pending_loss_pause(tmp_path, monkeypatch):
    import threading
    from midas import agent, restock
    db, wm = _one_item(tmp_path), SellingStore()
    monkeypatch.setattr(agent, "get_db", lambda: db)
    held, done = threading.Event(), threading.Event()

    def slow_job():
        with restock._LOCK:
            held.set()
            done.wait(30)
    threading.Thread(target=slow_job, daemon=True).start()
    held.wait(5)
    stock.pause_for_loss(db, UPC)                  # the lock is busy: the pause waits in the pending list
    done.set()
    time.sleep(0.2)
    agent.t_owner("listing", id=UPC)               # the owner: back on sale
    stock.push(db, stores={"walmart": wm})
    assert wm.qty[f"rs-{UPC}"] > 0 and not db.get_setting(stock.PENDING_PAUSE)
    assert not db.get_setting("restock_targets")[0].get("loss_paused")


def test_saved_amazon_lines_that_already_shipped_are_not_rechecked(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    for ln, st in (("i1", "confirmed"), ("i2", "ordered")):
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, created, updated) "
             "VALUES ('amazon', 'A1', ?, ?, 'x', 1, 20, ?, ?, ?)", (ln, UPC, st, time.time(), time.time()))
    got = []

    class AZ:
        def open_orders(self, since, known=None):
            got.append(known)
            return []
    fulfill.intake(db, stores={"amazon": AZ()})
    assert got == [{"A1": ["i2"]}]                 # A1 is known (not fetched again); only its open line comes back


def test_try_again_after_a_failed_cancel_never_goes_back_to_the_same_distributor(tmp_path):
    db, wm = _placed(tmp_path)
    reply = {"messages": [{"subject": "Re: Purchase order NV-1", "messageText": "Sorry, this item is out of stock."}]}
    fulfill.tick(db, stores={"walmart": wm}, mail=lambda to, s, b: (False, "down") if s.startswith("CANCEL") else (True, "x"),
                 search=lambda *a: (True, reply))
    assert "A" in (db.one("SELECT tried FROM orders")["tried"] or "").split("|")
