import time

import pytest

from midas import distributor_scouts as ds, intl_suppliers as intl, market_intel as mi, retail_ops, scout_teams as st
from midas.db import DB


def _db(tmp_path):
    db = DB(tmp_path / "i.db", quiet=True)
    mi.ensure(db)
    retail_ops.ensure(db)
    st.ensure(db)
    intl.ensure(db)
    return db


def _add(db, domain, area="sports"):
    now = time.time()
    db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,status,found_by,evidence,first_seen,
            last_checked,signals,sources,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
         ("Pacific Sport Gear Co., Ltd", domain, f"https://{domain}", f'["{area}"]', 60, 0, "lead", area, "{}", now, now,
          '["wholesale","registered","authorized"]', f'["{domain}"]', 1))
    return db.one("SELECT * FROM distributors WHERE domain=?", (domain,))


def test_reads_country_and_shipping():
    assert intl.country_of("Our factory in Dongguan, Guangdong") == "China"
    assert intl.shipping_of("Ships to the US in 7-12 business days. Shipping $45 per carton. "
                            "Free shipping on orders over $800") == (7, 12, 45.0, 800.0)


def _search_for(snippet):
    return lambda q, n=6: [{"title": "Pacific Sport Gear Co., Ltd reviews", "url": "https://trade-reviews.example/psg",
                            "snippet": snippet},
                           {"title": "Pacific Sport Gear Co., Ltd - directory", "url": "https://directory.example/psg",
                            "snippet": "Pacific Sport Gear Co., Ltd authorized distributor, established 2008, Inc."}]


def test_overseas_supplier_meeting_the_bar_is_shown_not_used(tmp_path):
    db = _db(tmp_path)
    row = _add(db, "pacificsportgear.example")
    snippet = ("Pacific Sport Gear Co., Ltd, Shenzhen China. Wholesale for retailers, resale certificate required. "
               "Ships to USA in 8-12 business days, shipping $40 per carton. Established 2008.")
    out = ds.verify(db, row, search=_search_for(snippet), reader=lambda u, dump="text", timeout=20: "")
    assert out["status"] == "flagged" and out["us_confirmed"] == 0           # never used automatically
    d = db.one("SELECT * FROM distributors WHERE id=?", (row["id"],))
    assert d["intl_status"] == "qualified" and d["country"] == "China" and d["ship_days_max"] == 12
    db.x("""INSERT INTO distributor_products(distributor_id,title,url,area,keyword,created,price)
            VALUES(?,?,?,?,?,?,?)""", (row["id"], "Youth Soccer Ball Size 4", "https://p/1", "sports", "k", time.time(), 3.0))
    now = time.time()
    db.x("""INSERT INTO retail_candidates(marketplace,title,sale_price,sold_30d,product_url,status,created,updated)
            VALUES('eBay','Youth Soccer Ball Size 4',24.99,500,'u','new',?,?)""", (now, now))
    opts = intl.options(db)
    assert opts[0]["country"] == "China" and opts[0]["ships_in_days"] == [8, 12]
    p = opts[0]["products"][0]
    assert p["landed_cost"] > 3.0 and p["clears_margin"] and "customs broker" in " ".join(opts[0]["check_first"])
    assert st.rank_products(db, "sports") == []                              # not used until the owner approves
    intl.approve(db, row["id"])
    assert st.rank_products(db, "sports")[0]["supplier"] == "pacificsportgear.example"


def test_slow_or_flagged_overseas_suppliers_cannot_be_approved(tmp_path):
    db = _db(tmp_path)
    slow = _add(db, "slowship.example")
    ds.verify(db, slow, search=_search_for("Pacific Sport Gear Co., Ltd, Shenzhen China. Wholesale, resale "
                                           "certificate required. Delivery 25-40 days. Established 2008."),
              reader=lambda u, dump="text", timeout=20: "")
    assert db.one("SELECT intl_status FROM distributors WHERE id=?", (slow["id"],))["intl_status"] == "too_slow"
    with pytest.raises(ValueError):
        intl.approve(db, slow["id"])
    bad = _add(db, "scammy.example")
    ds.verify(db, bad, search=_search_for("Pacific Sport Gear Co., Ltd Yiwu China wholesale scam, never received. "
                                          "Ships in 7-10 days."), reader=lambda u, dump="text", timeout=20: "")
    assert db.one("SELECT intl_status FROM distributors WHERE id=?", (bad["id"],))["intl_status"] == "rejected"
