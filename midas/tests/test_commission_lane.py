from midas import commission_lane as cl
from midas.db import DB

GOOD = {"title": "Magnetic Phone Car Mount", "platform": "TikTok Shop", "seller": "Shenzhen Gadget Co",
        "seller_country": "China", "ships_from": "US warehouse", "delivery_days": 4, "rating": 4.7, "reviews": 1800,
        "commission_pct": 15, "price": 19.99, "url": "https://shop.tiktok.com/p/1"}


def _db(tmp_path):
    db = DB(tmp_path / "c.db", quiet=True)
    cl.ensure(db)
    return db


def test_overseas_seller_shipping_from_us_warehouse_is_allowed(tmp_path):
    db = _db(tmp_path)
    out = cl.add(db, GOOD)
    assert out["ok"] and out["score"] > 0
    row = cl.listing(db, "approved")[0]
    assert row["seller_country"] == "China" and row["commission_pct"] == 0.15


def test_quality_bar_rejects_and_says_why(tmp_path):
    db = _db(tmp_path)
    cases = {
        "ships_from": ("China", "US warehouse"),
        "delivery_days": (14, "delivery"),
        "rating": (3.9, "rating"),
        "commission_pct": (3, "commission"),
    }
    for field, (value, words) in cases.items():
        out = cl.add(db, dict(GOOD, **{field: value}, url=f"u/{field}"))
        assert not out["ok"] and any(words.split()[0].lower() in w.lower() for w in out["why"]), (field, out)
    fake = cl.add(db, dict(GOOD, title="Designer Bag AAA Quality Replica", url="u/fake"))
    assert not fake["ok"]
    brand = cl.add(db, dict(GOOD, title="Stanley Quencher Tumbler 40oz", url="u/brand"))
    assert not brand["ok"] and "official" in " ".join(brand["why"])
    assert cl.add(db, dict(GOOD, title="Stanley Quencher Tumbler 40oz", url="u/brand2", official_store=True))["ok"]


def test_import_and_promote_to_opportunities(tmp_path):
    db = _db(tmp_path)
    ask = lambda prompt, text, image: '{"items": [' + str(GOOD).replace("'", '"') + "]}"
    got = cl.import_results(db, "TikTok Shop", text="pasted", ask=ask)
    assert got[0]["ok"]
    out = cl.promote(db)
    opp = db.one("SELECT * FROM opportunities WHERE id=?", (out[0]["opportunity_id"],))
    assert opp["avenue"] == "social_commerce_affiliate" and "US warehouse" in opp["reason"]
    assert cl.promote(db) == []
