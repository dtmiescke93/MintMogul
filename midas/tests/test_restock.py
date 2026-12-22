"""Restock finder: out-of-stock Walmart pages x distributor stock, by UPC, only where it's legal and profitable."""
from midas import restock
from midas.db import DB

CSV = """UPC,Title,Brand,Cost,Qty,MSRP
012345678905,Bamboo Cutting Board Set,Totally Bamboo,9.50,120,34.99
000000000001,Bad UPC,,1,5,9
036000291452,Nike Running Socks,Nike,6,200,24
099999999990,Low Margin Spatula,Acme,14,80,19.99
"""
SUP = {"name": "Kole", "feed_url": "https://feed.example/kole.csv", "returns": True, "handling_days": 1, "marketplaces": ["walmart", "ebay"],
       "ship": 5.0}


class FakeIO:
    def configured(self):
        return True

    def lookup(self, upc):
        return {"012345678905": {"found": True, "in_stock": False, "price": 32.99, "msrp": 34.99, "item_id": "111",
                                 "reviews": 900, "rating": 4.5},
                "036000291452": {"found": True, "in_stock": False, "price": 22, "msrp": 24, "reviews": 900, "rating": 4.5},
                "099999999990": {"found": True, "in_stock": False, "price": 19.99, "msrp": 19.99,
                                 "reviews": 900, "rating": 4.5}}.get(upc, {"found": False})


class FakeWM:
    def __init__(self):
        self.offers, self.inv = [], {}

    def configured(self):
        return True

    def offer_match(self, sku, gtin, price, quantity):
        self.offers.append((sku, gtin, price, quantity))
        return {"feed_id": "f1"}

    def set_inventory(self, sku, qty):
        self.inv[sku] = qty


def _db(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    db.set_setting("suppliers", [SUP])
    return db


def test_feed_parses_and_only_profitable_ungated_out_of_stock_items_list(tmp_path):
    db = _db(tmp_path)
    feed = restock.load_feed(SUP, get=lambda u, h: CSV)
    assert [i["upc"] for i in feed] == ["012345678905", "036000291452", "099999999990"]   # bad UPC dropped
    wm = FakeWM()
    r = restock.tick(db, wm=wm, feeds={"Kole": feed}, wio=FakeIO())
    assert r["added"] == 2 and r["listed"] == 1                 # the gated brand is kept, waiting for approval (2026-12-21)
    assert [t["status"] for t in db.get_setting("restock_targets")].count("approval") == 1
    sku, upc, price, qty = wm.offers[0]
    assert upc == "012345678905" and price == 30.99 and qty == 10 and wm.inv[sku] == 10   # $2 under Walmart's price
    t = db.get_setting("restock_targets")[0]
    assert t["profit"] > 0 and t["status"] == "listed"


def test_held_walmart_or_missing_returns_blocks_everything(tmp_path):
    db = _db(tmp_path)
    item = {"upc": "012345678905", "title": "Bamboo Cutting Board Set", "brand": "x", "cost": 9.5, "stock": 120, "ship": 5,
            "msrp": 34.99}
    ok, why, _ = restock.evaluate(item, {"found": True, "in_stock": False, "price": 32.99}, db, dict(SUP, returns=False))
    assert not ok and any("returns" in w for w in why)
    ok, why, _ = restock.evaluate(item, {"found": True, "in_stock": True, "price": 32.99}, db, SUP)
    assert not ok and any("high-demand" in w for w in why)
    db.set_setting("sell_sites", ["amazon", "ebay", "etsy"])
    assert "on hold" in restock.tick(db, wm=FakeWM(), feeds={}, wio=FakeIO())["skipped"]


def test_sync_pulls_offer_when_supplier_runs_low(tmp_path):
    db = _db(tmp_path)
    wm = FakeWM()
    feed = restock.load_feed(SUP, get=lambda u, h: CSV)
    restock.tick(db, wm=wm, feeds={"Kole": feed}, wio=FakeIO())
    low = [dict(i, stock=4) if i["upc"] == "012345678905" else i for i in feed]
    assert restock.sync(db, wm=wm, feeds={"Kole": low})["synced"] == 1
    assert list(wm.inv.values()) == [0]


def _many(n):
    """n valid UPCs (GS1 check digit), all out of stock on Walmart and profitable."""
    rows = []
    for i in range(n):
        body = f"{80000000000 + i:011d}"
        odd = sum(int(d) for d in body[0::2]); even = sum(int(d) for d in body[1::2])
        rows.append({"upc": body + str((10 - (odd * 3 + even) % 10) % 10), "title": f"Item {i}", "brand": "Acme",
                     "cost": 9.5, "stock": 100, "ship": 5, "msrp": 34.99})
    return rows


class ManyIO(FakeIO):
    def lookup(self, upc):
        return {"found": True, "in_stock": False, "price": 32.99, "msrp": 34.99, "item_id": upc, "reviews": 900,
                "rating": 4.5}


def test_lists_every_target_no_daily_cap_and_owner_cap_still_works(tmp_path):
    db = _db(tmp_path)
    wm = FakeWM()
    r = restock.tick(db, wm=wm, feeds={"Kole": _many(40)}, wio=ManyIO())
    assert r["added"] == 40 and r["listed"] == 40 and len(wm.offers) == 40
    (tmp_path / "b").mkdir()
    db2 = _db(tmp_path / "b")
    db2.set_setting("restock_batch", 5)
    assert restock.tick(db2, wm=FakeWM(), feeds={"Kole": _many(12)}, wio=ManyIO())["listed"] == 5


def test_walmart_slow_down_stops_and_keeps_rest_queued(tmp_path):
    db = _db(tmp_path)

    class Busy(FakeWM):
        def offer_match(self, sku, gtin, price, quantity):
            if len(self.offers) >= 3:
                raise RuntimeError("HTTP 429 too many requests")
            return super().offer_match(sku, gtin, price, quantity)

    r = restock.tick(db, wm=Busy(), feeds={"Kole": _many(10)}, wio=ManyIO())
    assert r["listed"] == 3
    st = [t["status"] for t in db.get_setting("restock_targets")]
    assert st.count("listed") == 3 and st.count("queued") == 7


def test_in_stock_top_sellers_list_at_current_price_low_demand_skipped(tmp_path):
    db = _db(tmp_path)
    item = {"upc": "012345678905", "title": "Bamboo Cutting Board Set", "brand": "x", "cost": 9.5, "stock": 120,
            "ship": 5, "msrp": 34.99}
    busy = {"found": True, "in_stock": True, "price": 29.97, "msrp": 34.99, "reviews": 1500, "rating": 4.6}
    ok, why, plan = restock.evaluate(item, busy, db, SUP)
    assert ok and plan["kind"] == "topseller" and plan["price"] == 27.97 and plan["profit"] > 0   # $2 under (owner 2026-12-10)
    tight = dict(item, cost=14.0)   # $2 off would break the $5 minimum: cut only as far as it holds
    ok, _, plan = restock.evaluate(tight, busy, db, SUP)
    assert ok and 27.97 < plan["price"] <= 29.97 and plan["profit"] >= 5
    ok, why, _ = restock.evaluate(item, dict(busy, reviews=12), db, SUP)
    assert not ok and any("demand" in w for w in why)
    ok, _, plan = restock.evaluate(item, dict(busy, reviews=12), db, SUP, hot={"012345678905"})
    assert ok and "high-demand" in plan["why"]


def test_autotune_raises_sellers_and_cuts_unsold_top_sellers_within_limits(tmp_path):
    db = _db(tmp_path)
    old = 1_000_000.0
    base = {"status": "listed", "qty": 5, "listed_ts": old, "cost": 9.5, "ship": 5, "title": "x", "upc": "u"}
    db.set_setting("restock_targets", [
        dict(base, sku="hot", kind="topseller", price=26.97, ceiling=29.97, comp=29.97, floor=17.07, start_price=26.97),
        dict(base, sku="cold", kind="topseller", price=26.97, ceiling=29.97, comp=29.97, floor=25.5, start_price=26.97),
        dict(base, sku="oos", kind="restock", price=32.99, ceiling=32.99, floor=17.07, start_price=32.99)])

    class WM(FakeWM):
        prices = {}

        def set_price(self, sku, p):
            self.prices[sku] = p

        def sales_since(self, ts):
            return [{"skus": ["hot"]}, {"skus": ["hot"]}, {"skus": ["hot"]}]

    wm = WM()
    r = restock.autotune(db, wm, now=old + 8 * 86400)
    assert wm.prices == {"hot": 27.97, "oos": 30.99} and r["repriced"] == 2   # never above $2 under; cold stays $1 extra off
    t = {x["sku"]: x for x in db.get_setting("restock_targets")}
    assert t["hot"]["sold"] == 3 and t["oos"]["price"] == 30.99 and t["cold"]["price"] == 26.97
    assert restock.autotune(db, wm, now=old + 9 * 86400)["repriced"] == 0     # once a week per listing


def test_five_dollar_minimum_or_250_for_scarce_high_demand(tmp_path):
    db = _db(tmp_path)
    item = {"upc": "012345678905", "title": "Bamboo Cutting Board Set", "brand": "x", "cost": 15.0, "stock": 40,
            "ship": 5, "msrp": 29.99}
    oos = {"found": True, "in_stock": False, "price": 29.99, "msrp": 29.99, "reviews": 900, "rating": 4.5}
    ok, why, _ = restock.evaluate(item, oos, db, SUP)          # $5.49 profit at 29.99: passes $5
    assert ok
    thin = dict(item)
    ok, why, _ = restock.evaluate(dict(thin, cost=17.5), oos, db, SUP)
    assert not ok and any("$5.00 minimum" in w for w in why)    # small supplier stock: $5 rule
    ok, _, plan = restock.evaluate(dict(thin, cost=17.5, stock=150), oos, db, SUP)
    assert ok and plan["min_profit"] == 2.5                     # high demand + 150 units + Walmart out
    low = dict(oos, in_stock=True, low_stock=True, price=31.99)
    ok, _, plan = restock.evaluate(dict(thin, cost=17.5, stock=150), low, db, SUP)
    assert ok and plan["min_profit"] == 2.5                     # nearly out counts too
    ok, why, _ = restock.evaluate(dict(thin, cost=17.5, stock=150), dict(oos, reviews=10), db, SUP)
    assert not ok                                               # no demand: back to $5


def test_only_popular_high_demand_products_even_pet_and_out_of_stock(tmp_path):
    db = _db(tmp_path)
    pet = dict(SUP, name="Essential Pet Products")
    item = {"upc": "012345678905", "title": "Orthopedic Dog Bed Large", "brand": "x", "cost": 15.0, "stock": 60,
            "ship": 6, "msrp": 49.99}
    quiet = {"found": True, "in_stock": True, "price": 44.99, "msrp": 49.99, "reviews": 3, "rating": 4.0}
    ok, why, _ = restock.evaluate(item, quiet, db, pet)
    assert not ok and any("popular high-demand" in w for w in why)       # pet catalog too: demand required
    oos_quiet = dict(quiet, in_stock=False)
    assert not restock.evaluate(item, oos_quiet, db, pet)[0]              # out-of-stock page with no demand: skip
    popular = dict(quiet, reviews=2400, rating=4.7)
    ok, _, plan = restock.evaluate(item, popular, db, pet)
    assert ok and plan["price"] == 42.99 and plan["profit"] >= 5
    db.set_setting("research_popular", {"ebay": [["orthopedic", "dog", "bed"]]})   # research proved it's popular
    assert not restock.evaluate(item, oos_quiet, db, pet)[0]              # words alone, 3 reviews: not proof (audit)
    assert restock.evaluate(item, dict(oos_quiet, reviews=60, rating=4.4), db, pet)[0]
    assert restock.evaluate(dict(item, title="Flea and Tick Collar"), popular, db, pet)[0]     # owner 2026-12-21
    ok, why, _ = restock.evaluate(dict(item, title="Prescription Antibiotic for Dogs"), popular, db, pet)
    assert not ok and any("restricted" in w for w in why)


def test_market_follows_competition_slowly_and_within_limits(tmp_path):
    db = _db(tmp_path)
    base = {"status": "listed", "qty": 5, "cost": 9.5, "ship": 5, "title": "x", "upc": "012345678905",
            "kind": "topseller", "floor": 22.95, "msrp_cap": 39.99, "bump": 0.0}
    db.set_setting("restock_targets", [dict(base, sku="a", price=26.97, comp=29.97, ceiling=29.97)])

    class IO(FakeIO):
        shown = 34.99

        def lookup(self, upc):
            return {"found": True, "in_stock": True, "price": self.shown, "msrp": 39.99}

    class WM(FakeWM):
        prices = {}

        def set_price(self, sku, p):
            self.prices[sku] = p

    io, wm, day = IO(), WM(), 86400
    t0 = 2_000_000.0
    restock.market(db, wm, wio=io, now=t0)
    assert wm.prices["a"] == 31.02                     # they raised to 34.99: we climb, at most 15% in one change
    assert restock.market(db, wm, wio=io, now=t0 + 5400)["repriced"] == 0   # 90 min later: no second change today
    restock.market(db, wm, wio=io, now=t0 + day + 1)
    assert wm.prices["a"] == 32.99                     # next day: reaches $2 under them
    io.shown = 34.50                                   # a 49-cent move: noise, ignored
    assert restock.market(db, wm, wio=io, now=t0 + 2 * day + 2)["repriced"] == 0
    io.shown = 24.0
    restock.market(db, wm, wio=io, now=t0 + 3 * day + 3)
    restock.market(db, wm, wio=io, now=t0 + 4 * day + 4)
    assert wm.prices["a"] == 23.83                     # a big drop is followed over several days, 15% at a time
    restock.market(db, wm, wio=io, now=t0 + 5 * day + 5)
    assert wm.prices["a"] == 22.95                     # and stops at our minimum-profit floor


def test_store_wide_daily_cap_on_price_changes(tmp_path):
    db = _db(tmp_path)
    db.set_setting("reprice_daily_max", 2)

    class WM(FakeWM):
        n = 0

        def set_price(self, sku, p):
            self.n += 1

    wm, now = WM(), 3_000_000.0
    for i in range(5):
        restock._apply_price(db, wm, {"sku": str(i), "title": "x", "price": 30.0}, 27.0, now)
    assert wm.n == 2


def test_rank_walmart_picks_then_sweet_spot_then_profit():
    q = [{"status": "queued", "profit": 40, "sweet_spot": False},
         {"status": "queued", "profit": 6, "sweet_spot": True},
         {"status": "queued", "profit": 5, "walmart_pick": True},
         {"status": "listed", "profit": 99, "walmart_pick": True}]
    assert [t["profit"] for t in sorted(q, key=restock.rank)] == [5, 6, 40, 99]
