"""Full audit (2026-12-16): one test per confirmed finding."""
import threading
import time

from midas import db as dbm, doctor, fulfill, stock
from test_fulfill import Store, line, setup

UPC = "012345678905"
ALL = ["walmart", "ebay", "amazon"]


# ---------------------------------------------------------------- selling path
def test_rereading_an_unchanged_feed_never_brings_back_stock_we_sold(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com", "marketplaces": ALL}])
    feed = {"A": [{"upc": UPC, "stock": 12, "cost": 5, "ship": 3}]}
    fulfill.remember_stock(db, feed)
    fulfill.ensure(db)
    later = time.time() + 1
    db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, supplier, placed_ts, created, updated) "
         "VALUES ('walmart', 'P1', '1', ?, 'x', 4, 20, 'ordered', 'A', ?, ?, ?)", (UPC, later, later, later))
    time.sleep(1.1)
    fulfill.remember_stock(db, feed)                       # same file read again: the 4 aren't in it yet
    assert stock.detail(db, UPC)["suppliers"][0]["usable"] == 8
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 8, "cost": 5, "ship": 3}]})   # their file caught up
    assert stock.detail(db, UPC)["suppliers"][0]["usable"] == 8


def test_orders_and_stock_keep_running_while_the_engine_is_paused(tmp_path, monkeypatch):
    from midas import engine as E
    eng = E.Engine(db=dbm.DB(str(tmp_path / "e.db")), seed=1)
    eng.paused = True
    ran = []
    monkeypatch.setattr(fulfill, "tick", lambda d, *a, **k: ran.append("orders") or {})
    monkeypatch.setattr(stock, "tick", lambda d, *a, **k: ran.append("stock") or {})
    eng.sales_pass()
    assert {"orders", "stock"} <= set(ran)


def test_a_store_lowering_a_lines_quantity_lowers_ours(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 0, "cost": 5, "ship": 3}]})   # no stock: stays 'new'
    fulfill.tick(db, stores={"walmart": Store([line(1, qty=3)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    fulfill.tick(db, stores={"walmart": Store([line(1, qty=2)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert db.one("SELECT qty FROM orders")["qty"] == 2


def test_a_quantity_cut_after_ordering_asks_the_owner(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    fulfill.tick(db, stores={"walmart": Store([line(1, qty=3)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert db.one("SELECT status FROM orders")["status"] == "ordered"
    fulfill.tick(db, stores={"walmart": Store([line(1, qty=2)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    assert db.one("SELECT qty FROM orders")["qty"] == 2
    assert any("quantity" in t["title"].lower() for t in db.get_setting("_human_tasks"))


def test_the_po_deadline_day_is_never_later_than_the_stores():
    import calendar
    amazon_end_of_dec_17 = calendar.timegm((2026, 12, 18, 7, 59, 59))        # 11:59:59 pm Dec 17, Pacific
    assert fulfill._central_day(amazon_end_of_dec_17) == "Dec 17"


class AmazonSpy:
    def __init__(self, seen):
        self.seen, self.calls = seen, []

    def get_quantity(self, sku):
        return self.seen

    def set_quantity(self, sku, q, **k):
        self.calls.append((q, k.get("lead_days")))


def test_every_amazon_quantity_update_carries_the_handling_time(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com", "marketplaces": ALL, "handling_days": 3}])
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "supplier": "A",
                                        "amazon_sku": f"rs-{UPC}", "title": "Mug", "price": 30}])
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 200, "cost": 8, "ship": 3}]})
    az = AmazonSpy(99)
    stock.push(db, stores={"amazon": az})
    db.x("UPDATE store_qty SET seen_ts=0")
    stock.check(db, stores={"amazon": az})                   # shows more than ours: fixed
    fulfill.set_everywhere(db, UPC, 0, {"amazon": az})
    assert az.calls and all(ld == 3 for _, ld in az.calls)


def test_the_self_check_never_waits_minutes_on_a_listing_job(tmp_path):
    from midas import restock
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    held, done = threading.Event(), threading.Event()

    def slow_job():
        with restock._LOCK:
            held.set()
            done.wait(60)
    threading.Thread(target=slow_job, daemon=True).start()
    held.wait(5)
    t0 = time.time()
    try:
        doctor.tick(db, stores={})
    finally:
        done.set()
    assert time.time() - t0 < 30


def test_two_amazon_shipments_on_one_order_get_different_package_ids(monkeypatch):
    from midas import connectors
    sent = []
    monkeypatch.setattr(connectors, "_req", lambda m, u, h, body=None, *a, **k: sent.append(body) or {})
    az = connectors.AmazonSP.__new__(connectors.AmazonSP)
    monkeypatch.setattr(az, "_h", lambda: {}, raising=False)
    az.ship("111-1", ["i1"], "UPS", "1Z999AA10123456784")
    az.ship("111-1", ["i2"], "USPS", "9400111899223397646342")
    ids = [b["packageDetail"]["packageReferenceId"] for b in sent]
    assert len(set(ids)) == 2


def test_lines_still_unshipped_past_their_deadline_count_as_late(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.ensure(db)
    now = time.time()
    rows = [("shipped", now - 2 * 86400, now - 86400)] * 15 + [("ordered", 0, now - 86400)] * 5   # 5 open, past due
    with db.lock:
        db.conn.executemany("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, shipped_ts, ship_by, "
                            "created, updated, simulated) VALUES ('walmart', ?, '1', ?, 'x', 1, 20, ?, ?, ?, ?, ?, 0)",
                            [(f"P{i}", UPC, st, sh, sb, now - 3 * 86400, now) for i, (st, sh, sb) in enumerate(rows)])
        db.conn.commit()
    doctor.tick(db, stores={})
    assert db.get_setting("_hold_new") and "walmart" in db.get_setting("_hold_new")


def test_distributor_costs_lower_profit(tmp_path):
    db = setup(tmp_path, [{"name": "A", "order_email": "po@a.com"}])
    fulfill.remember_stock(db, {"A": [{"upc": UPC, "stock": 50, "cost": 5, "ship": 3}]})
    fulfill.tick(db, stores={"walmart": Store([line(1, qty=2)])}, mail=lambda *a: (True, "x"), search=lambda *a: (False, None))
    cogs = db.one("SELECT SUM(amount) s FROM ledger WHERE kind='cogs'")["s"]
    assert cogs == -13.0                                    # 2 x $5 + one $3 shipment, booked as money out
    r = doctor.tick(db, stores={})
    assert not (r.get("cogs_books") or {}).get("found")
