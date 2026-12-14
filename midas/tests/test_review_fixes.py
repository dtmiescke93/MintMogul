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
