"""Never sell what a distributor can't ship: stock follows the feeds, reserves sold units, splits between stores,
survives failing feeds and stores, and checks what the stores really show."""
import time

from midas import db as dbm, fulfill, stock

UPC = "012345678905"


class Store:
    def __init__(self, fail=False):
        self.qty, self.calls, self.fail = {}, [], fail

    def set_inventory(self, sku, q, **k):           # Amazon's also takes lead_days
        if self.fail:
            raise RuntimeError("503 store down")
        self.calls.append((sku, q))
        self.qty[sku] = q

    set_quantity = set_inventory

    def set_quantities(self, rows):
        for r in rows:
            self.set_inventory(r["sku"], r["quantity"])

    def get_inventory(self, sku):
        return self.qty.get(sku)

    get_quantity = get_inventory


def setup(tmp_path, stores=("walmart", "ebay", "amazon"), stock_n=40):
    db = dbm.DB(str(tmp_path / "s.db"))
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ["walmart", "ebay", "amazon"]}, {"name": "B", "marketplaces": ["walmart", "ebay", "amazon"]}])
    t = {"upc": UPC, "sku": f"rs-{UPC}", "status": "listed" if "walmart" in stores else "queued", "title": "Mug",
         "price": 30, "qty": 5}
    if "ebay" in stores:
        t["ebay_offer"] = "O1"
    if "amazon" in stores:
        t["amazon_sku"] = f"rs-{UPC}"
    db.set_setting("restock_targets", [t])
    stock.refresh(db, {"A": [{"upc": UPC, "stock": stock_n, "cost": 10, "ship": 4}]})
    return db, {c: Store() for c in stores}


def order(db, n, status="new", supplier=None, placed=0, qty=1):
    db.x("INSERT INTO orders(channel, order_id, line_id, sku, upc, title, qty, status, supplier, placed_ts, created, updated) "
         "VALUES ('walmart',?, '1', ?, ?, 'Mug', ?, ?, ?, ?, ?, ?)",
         (f"PO{n}", f"rs-{UPC}", UPC, qty, status, supplier, placed, time.time(), time.time()))


def shown(stores):
    return {c: s.qty.get(f"rs-{UPC}") for c, s in stores.items()}


def test_the_stores_together_never_show_more_than_the_distributor_has(tmp_path):
    db, st = setup(tmp_path, stock_n=12)
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 3, "amazon": 3, "ebay": 3}          # 12 - 3 buffer, split three ways
    db, st = setup(tmp_path / "b", stock_n=200)
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 10, "amazon": 10, "ebay": 10}       # plenty: each store at its 10 cap
    db, st = setup(tmp_path / "c", stock_n=9)
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 0, "amazon": 0, "ebay": 0}          # under 10 at the distributor: off everywhere


def test_sold_units_are_held_back_until_the_distributor_feed_shows_them(tmp_path):
    db, st = setup(tmp_path, stores=("walmart",), stock_n=15)
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 10
    order(db, 1, qty=4)                                                  # sold, not yet ordered from A
    assert stock.detail(db, UPC)["sellable"] == 11
    db.x("UPDATE orders SET status='ordered', supplier='A', placed_ts=?", (time.time() + 0.001,))
    assert stock.detail(db, UPC)["sellable"] == 11                       # placed after the feed: still held back
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 8
    time.sleep(0.01)
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 11, "cost": 10, "ship": 4}]})   # A's feed now includes it
    assert stock.detail(db, UPC)["sellable"] == 11 and stock.detail(db, UPC)["reserved"] == 0


def test_a_broken_feed_counts_as_zero_after_three_hours_and_the_owner_is_told(tmp_path):
    db, st = setup(tmp_path, stores=("walmart",))
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 10

    def boom(sup):
        raise OSError("feed 500")
    stock.refresh(db, loader=boom)
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 10                                    # a short outage: last numbers still good
    h = db.get_setting("_feed_health")
    h["A"]["ok_ts"] = time.time() - 4 * 3600
    db.set_setting("_feed_health", h)
    stock.refresh(db, loader=boom)
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 0
    assert any("feed hasn't loaded" in t["title"] for t in db.get_setting("_human_tasks"))
    v = stock.view(db)
    assert v["items"][0]["state"] == "problem" and v["feeds"][0]["stale"]


def test_dropped_paused_or_refusing_distributors_take_the_item_off(tmp_path):
    db, st = setup(tmp_path, stores=("walmart", "ebay"))
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 10, "ebay": 10}
    stock.refresh(db, {"A": [{"upc": "999999999993", "stock": 50}]})     # A stopped listing our item
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 0, "ebay": 0}
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 40}]})
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 10
    db.set_setting("suppliers", [{"name": "A", "paused": True, "marketplaces": ["walmart", "ebay", "amazon"]}])
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 0
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ["walmart", "ebay", "amazon"]}])
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 10
    stock.out_of_stock(db, UPC, "A", "out of stock")                    # A refused an order
    assert db.one("SELECT stock FROM supplier_stock WHERE upc=?", (UPC,))["stock"] == 0


def test_store_updates_lower_first_and_failures_retry(tmp_path):
    db, st = setup(tmp_path, stores=("walmart", "ebay"))
    st["ebay"].fail = True
    r = stock.push(db, stores=st)
    assert r["failed"] == 1 and shown(st)["walmart"] == 10
    st["ebay"].fail = False
    assert stock.push(db, stores=st)["raised"] == 1 and shown(st)["ebay"] == 10   # retried next run
    assert stock.push(db, stores=st) == {"lowered": 0, "raised": 0, "failed": 0}  # nothing changed: nothing sent


def test_the_hourly_check_fixes_a_store_showing_more_than_we_set(tmp_path):
    db, st = setup(tmp_path, stores=("walmart", "amazon"))
    stock.push(db, stores=st)
    st["amazon"].qty[f"rs-{UPC}"] = 99                                   # changed by hand in Seller Central
    assert stock.check(db, stores=st) == {"checked": 2, "fixed": 1}
    assert shown(st)["amazon"] == 10
    assert db.one("SELECT kind FROM stock_events WHERE kind='fixed'")


def test_routing_uses_the_same_numbers_the_stores_see(tmp_path):
    db, st = setup(tmp_path, stores=("walmart",), stock_n=5)
    fulfill.remember_stock(db, {"B": [{"upc": UPC, "stock": 3, "cost": 1, "ship": 1}]})
    assert [s["supplier"] for s in fulfill.sources(db, UPC, 1)] == ["B", "A"]
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ["walmart", "ebay", "amazon"]}, {"name": "B", "paused": True, "marketplaces": ["walmart", "ebay", "amazon"]}])
    assert [s["supplier"] for s in fulfill.sources(db, UPC, 1)] == ["A"]
    order(db, 1, status="ordered", supplier="A", placed=time.time() + 1, qty=5)
    assert fulfill.sources(db, UPC, 1) == []                             # A's 5 already promised


def test_stock_scales(tmp_path):
    db = dbm.DB(str(tmp_path / "x.db"))
    db.set_setting("suppliers", [{"name": "A", "marketplaces": ["walmart", "ebay", "amazon"]}])
    upcs = [str(100000000000 + i) for i in range(1500)]
    db.set_setting("restock_targets", [{"upc": u, "sku": f"rs-{u}", "status": "listed", "title": "x", "price": 20, "qty": 0}
                                       for u in upcs])
    stock.refresh(db, {"A": [{"upc": u, "stock": 50} for u in upcs]})
    st = {"walmart": Store()}
    t = time.time()
    r = stock.push(db, stores=st)
    assert r["raised"] == 1000 and time.time() - t < 30                  # capped per run, the rest next run
    assert stock.push(db, stores=st)["raised"] == 500


def test_a_refill_goes_back_on_every_store_at_once(tmp_path, monkeypatch):
    db, st = setup(tmp_path, stores=("walmart", "ebay"), stock_n=4)
    from midas import connectors
    monkeypatch.setattr(connectors, "get", lambda name: {"walmart": st["walmart"], "ebay": st["ebay"]}.get(name))
    for c in st.values():
        c.configured = lambda: True
    stock.push(db, stores=st)
    assert shown(st) == {"walmart": 0, "ebay": 0}
    assert "A" in stock.watched(db)                                       # sold out: A's feed is watched closely
    stock.refresh(db, {"A": [{"upc": UPC, "stock": 30}]})                 # A restocked
    assert shown(st) == {"walmart": 10, "ebay": 10}                       # up right away, not next run
    assert db.one("SELECT detail FROM stock_events WHERE kind='refill'")["detail"] == "A restocked it: 4 -> 30"


def test_watched_feeds_are_read_more_often(tmp_path):
    db, st = setup(tmp_path, stores=("walmart",), stock_n=5)
    reads = []

    def load(sup):
        reads.append(sup["name"])
        return [{"upc": UPC, "stock": 5}] if sup["name"] == "A" else []
    h = db.get_setting("_feed_health")
    h["A"]["try_ts"] = 0
    db.set_setting("_feed_health", h)
    stock.refresh(db, loader=load, due_only=True)
    assert sorted(reads) == ["A", "B"]
    h = db.get_setting("_feed_health")
    for n in h:
        h[n]["try_ts"] -= 6 * 60                                          # 6 minutes later
    db.set_setting("_feed_health", h)
    reads.clear()
    stock.refresh(db, loader=load, due_only=True)
    assert reads == ["A"]                                                 # A has our sold-out item; B waits 15 min


def test_a_fast_seller_may_show_more_while_stock_lasts(tmp_path):
    db, st = setup(tmp_path, stores=("walmart",), stock_n=200)
    for n in range(12):
        order(db, n, status="confirmed", supplier="A")
    assert stock.cap_for(db, UPC) == 24
    stock.push(db, stores=st)
    assert shown(st)["walmart"] == 24


def test_a_refused_store_key_pauses_reads_and_asks_once(tmp_path, monkeypatch):
    from midas import research_teams as rt
    db = dbm.DB(str(tmp_path / "r.db"))
    monkeypatch.setattr(rt, "focus", lambda db: ["lamps", "mugs", "fans"])
    calls = []

    def ebay(topic, limit=50):
        calls.append(topic)
        raise RuntimeError("HTTP Error 401: Unauthorized")
    assert rt.market(db, "ebay", ebay=ebay) == [] and calls == ["lamps"]       # stops at the first refusal
    assert rt.market(db, "ebay", ebay=ebay) == [] and calls == ["lamps"]       # paused: not called again
    assert len([t for t in db.get_setting("_human_tasks") if t["kind"] == "keys"]) == 1
