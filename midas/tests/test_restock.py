"""Restock finder: out-of-stock Walmart pages x distributor stock, by UPC, only where it's legal and profitable."""
from midas import restock
from midas.db import DB

CSV = """UPC,Title,Brand,Cost,Qty,MSRP
012345678905,Bamboo Cutting Board Set,Totally Bamboo,9.50,120,34.99
000000000001,Bad UPC,,1,5,9
036000291452,Nike Running Socks,Nike,6,200,24
099999999990,Low Margin Spatula,Acme,14,80,19.99
"""
SUP = {"name": "Kole", "feed_url": "https://feed.example/kole.csv", "returns": True, "marketplaces": ["walmart", "ebay"],
       "ship": 5.0}


class FakeIO:
    def configured(self):
        return True

    def lookup(self, upc):
        return {"012345678905": {"found": True, "in_stock": False, "price": 32.99, "msrp": 34.99, "item_id": "111"},
                "036000291452": {"found": True, "in_stock": False, "price": 22, "msrp": 24},
                "099999999990": {"found": True, "in_stock": False, "price": 19.99, "msrp": 19.99}}.get(upc, {"found": False})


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
    assert r["added"] == 1 and r["listed"] == 1
    sku, upc, price, qty = wm.offers[0]
    assert upc == "012345678905" and price == 32.98 and qty == 10 and wm.inv[sku] == 10   # under Walmart's price
    t = db.get_setting("restock_targets")[0]
    assert t["profit"] >= 5 and t["status"] == "listed"


def test_held_walmart_or_missing_returns_blocks_everything(tmp_path):
    db = _db(tmp_path)
    item = {"upc": "012345678905", "title": "Bamboo Cutting Board Set", "brand": "x", "cost": 9.5, "stock": 120, "ship": 5,
            "msrp": 34.99}
    ok, why, _ = restock.evaluate(item, {"found": True, "in_stock": False, "price": 32.99}, db, dict(SUP, returns=False))
    assert not ok and any("returns" in w for w in why)
    ok, why, _ = restock.evaluate(item, {"found": True, "in_stock": True, "price": 32.99}, db, SUP)
    assert not ok and any("in stock" in w for w in why)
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
