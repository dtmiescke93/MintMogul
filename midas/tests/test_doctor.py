"""Self-check: break each selling rule on purpose, and the next run puts it right (or asks once)."""
import time

from midas import db as dbm, doctor, fulfill, restock, sales_sync, stock

UPC = "012345678905"
ALL = ["walmart", "ebay", "amazon"]


class Store:
    def __init__(self):
        self.qty, self.prices = {}, {}

    def set_inventory(self, sku, q):
        self.qty[sku] = q

    set_quantity = set_inventory

    def set_quantities(self, rows):
        for r in rows:
            self.qty[r["sku"]] = r["quantity"]

    def set_price(self, sku, p):
        self.prices[sku] = p


def base(tmp_path):
    db = dbm.DB(str(tmp_path / "d.db"))
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ALL, "order_email": "po@a.com"}])
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 40, "cost": 6, "ship": 2}]})
    return db


def test_a_clean_shop_has_nothing_to_fix(tmp_path):
    db = base(tmp_path)
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "title": "Mug", "price": 20.0,
                                        "floor": 15.30, "cost": 6, "ship": 2, "min_profit": 5}])
    out = doctor.tick(db, stores={"walmart": Store()})
    assert sum(v["fixed"] + v["asked"] for v in out.values()) == 0, out


def test_stock_left_on_a_store_for_a_delisted_item_goes_to_zero(tmp_path):
    db = base(tmp_path)
    stock.ensure(db)
    db.x("INSERT INTO store_qty(upc, channel, qty) VALUES (?, 'walmart', 7)", (UPC,))   # item no longer in the list
    w = Store()
    out = doctor.tick(db, stores={"walmart": w})
    assert w.qty == {f"rs-{UPC}": 0} and out["orphan_stock"]["fixed"] == 1


def test_duplicates_merge_and_missing_fields_fill(tmp_path):
    db = base(tmp_path)
    db.set_setting("restock_targets", [
        {"upc": UPC, "status": "queued", "title": "Mug", "price": 20.0},
        {"upc": UPC, "status": "listed", "title": "Mug", "price": 20.0, "ebay_offer": None, "min_profit": 5},
        {"upc": UPC, "status": "queued", "title": "Mug", "price": 20.0, "ebay_offer": "O9"}])
    doctor.tick(db, stores={"walmart": Store()})
    q = db.get_setting("restock_targets")
    assert len(q) == 1 and q[0]["status"] == "listed" and q[0]["ebay_offer"] == "O9"
    assert q[0]["sku"] == f"rs-{UPC}" and q[0]["cost"] == 6 and q[0]["floor"] == 15.30


def test_a_price_under_its_minimum_goes_up_unless_the_owner_chose_it(tmp_path):
    db = base(tmp_path)
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "title": "Mug", "price": 12.0,
                                        "floor": 15.30, "cost": 6, "ship": 2, "min_profit": 5}])
    w = Store()
    doctor.tick(db, stores={"walmart": w})
    assert w.prices == {f"rs-{UPC}": 15.30} and db.get_setting("restock_targets")[0]["price"] == 15.30
    q = db.get_setting("restock_targets")
    q[0].update(price=12.0, owner_price=True)
    db.set_setting("restock_targets", q)
    w2 = Store()
    doctor.tick(db, stores={"walmart": w2})
    assert w2.prices == {} and db.get_setting("restock_targets")[0]["price"] == 12.0


def _order(db, status, **k):
    fulfill.ensure(db)
    v = dict(channel="walmart", order_id="PO1", line_id="1", sku=f"rs-{UPC}", upc=UPC, title="Mug", qty=1, price=20.0,
             ship_to="{}", ship_by=time.time() + 86400, status=status, supplier="A", supplier_order="NV-1", cost=8.0,
             created=time.time() - 7200, updated=time.time(), placed_ts=time.time() - 7200)
    v.update(k)
    cols = ",".join(v)
    db.x(f"INSERT INTO orders({cols}) VALUES ({','.join('?' * len(v))})", tuple(v.values()))


def test_books_follow_the_orders_exactly_once(tmp_path):
    db = base(tmp_path)
    _order(db, "ordered")                                          # placed, but its cost never reached the books
    doctor.tick(db, stores={})
    doctor.tick(db, stores={})
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='cogs'")["s"] == -8.0   # money out
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue'")["s"] == 20.0   # sale missed by the feed
    doctor.tick(db, stores={})
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue'")["s"] == 20.0   # never twice


def test_records_that_dont_add_up_are_put_right(tmp_path):
    db = base(tmp_path)
    _order(db, "confirmed", tracking="")
    _order(db, "ordered", order_id="PO2", supplier="")
    doctor.tick(db, stores={})
    st = {r["order_id"]: r["status"] for r in db.q("SELECT order_id, status FROM orders")}
    assert st == {"PO1": "ordered", "PO2": "problem"}
    assert any("doesn't know from whom" in t["title"] for t in db.get_setting("_human_tasks"))


def test_an_order_with_no_tracking_after_five_days_chases_the_distributor_once(tmp_path, monkeypatch):
    db = base(tmp_path)
    _order(db, "ordered", placed_ts=time.time() - 6 * 86400)
    from midas import gmail_composio
    mails = []
    monkeypatch.setattr(gmail_composio, "send", lambda to, subj, body="", **k: (mails.append(subj) or (True, "ok")))
    doctor.tick(db, stores={})
    doctor.tick(db, stores={})
    assert mails == ["Tracking for purchase order NV-1?"]


def test_a_live_listing_is_never_dropped_when_the_list_is_full(tmp_path, monkeypatch):
    db = base(tmp_path)
    monkeypatch.setattr(restock, "QUEUE_MAX", 2)
    db.set_setting("restock_targets", [{"upc": "1", "status": "listed", "sku": "rs-1", "profit": 1},
                                       {"upc": "2", "status": "queued", "profit": 9}, {"upc": "3", "status": "queued", "profit": 8}])

    class WIO:
        def configured(self):
            return True
    monkeypatch.setattr(restock, "suppliers", lambda db: [])
    monkeypatch.setattr(restock, "_hot_set", lambda wm: set())
    from midas import sellsites
    monkeypatch.setattr(sellsites, "on", lambda *a, **k: True)
    restock.scan(db, feeds={}, wio=WIO())
    assert "1" in [t["upc"] for t in db.get_setting("restock_targets")]


def test_a_sale_is_never_booked_twice_however_many_sales_come_after_it(tmp_path):
    db = base(tmp_path)
    for i in range(6000):                                        # past the old 5,000-key limit
        sales_sync.record_sale(db, "x", 1.0, 1, "walmart", sale_id=f"walmart-W{i}")
    assert sales_sync.record_sale(db, "x", 1.0, 1, "walmart", sale_id="walmart-W0")["duplicate"]
    assert db.one("SELECT COUNT(*) n FROM ledger WHERE kind='revenue'")["n"] == 6000
