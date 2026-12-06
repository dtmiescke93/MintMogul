import json
import random
import time

from midas import distributor_scouts as ds, market_intel as mi, retail_ops, scout_teams as st, sourcing_graph as sg
from midas.db import DB

DAY = 86400


def _db(tmp_path):
    db = DB(tmp_path / "t.db", quiet=True)
    mi.ensure(db)
    retail_ops.ensure(db)
    st.ensure(db)
    return db


def _dist(db, domain, status="vetted", score=85, area="sports", query="q1"):
    now = time.time()
    db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,status,found_by,evidence,first_seen,
            last_checked,signals,sources,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
         (domain, domain, f"https://{domain}", json.dumps([area]), score, 1, status, area, json.dumps({"query": query}),
          now, now, "[]", json.dumps([domain]), 2))
    return db.one("SELECT id FROM distributors WHERE domain=?", (domain,))["id"]


def _product(db, dist_id, title, price, area="sports"):
    db.x("""INSERT INTO distributor_products(distributor_id,title,url,area,keyword,created,price)
            VALUES(?,?,?,?,?,?,?)""", (dist_id, title, f"https://x/{title.replace(' ', '-')}", area, "k", time.time(), price))
    return db.one("SELECT id FROM distributor_products WHERE title=?", (title,))["id"]


def _candidate(db, title, price, sold):
    now = time.time()
    db.x("""INSERT INTO retail_candidates(marketplace,title,sale_price,sold_30d,product_url,status,created,updated)
            VALUES('eBay',?,?,?,?, 'new', ?, ?)""", (title, price, sold, f"u/{title}", now, now))


def test_three_bots_for_every_industry():
    assert len(st.all_bots()) == 3 * len(ds.SCOUTS) >= 100
    assert st.team("sports") == ["finder:sports", "inspector:sports", "merchant:sports"]


def test_merchant_ranks_by_demand_margin_and_trust(tmp_path):
    db = _db(tmp_path)
    good = _dist(db, "lakeshoreteam.com", score=90)
    meh = _dist(db, "okteam.com", score=72)
    _product(db, good, "Youth Soccer Ball Size 4", 6.0)
    _product(db, meh, "Youth Soccer Ball Size 4 Pro", 6.0)
    _product(db, good, "Golf Tee Bulk Pack", 9.5)                       # sells for $10: no margin left
    _candidate(db, "Youth Soccer Ball Size 4", 24.99, 600)
    _candidate(db, "Golf Tee Bulk Pack", 10.0, 50)
    ranked = st.rank_products(db, "sports")
    titles = [r["title"] for r in ranked]
    assert titles[0] == "Youth Soccer Ball Size 4" and "Golf Tee Bulk Pack" not in titles
    assert ranked[0]["margin"] > 0.5 and ranked[0]["demand"] > 0


def test_inspector_price_check_flags_too_good_to_be_true(tmp_path):
    db = _db(tmp_path)
    fake = _dist(db, "cheapjerseys.example", status="lead", score=60)
    _product(db, fake, "Authentic NFL Jersey Home", 9.0)
    _candidate(db, "Authentic NFL Jersey Home", 129.99, 300)
    notes = st.price_check(db, fake)
    assert notes and "price too low" in notes[0]


def test_inspector_triple_check_and_feedback_to_finder(tmp_path):
    db = _db(tmp_path)
    db.x("INSERT INTO scout_queries(industry,query,origin) VALUES('sports','q1','built-in')")
    d = _dist(db, "lakeshoreteam.com", status="lead", score=80, query="q1")
    search = lambda q, n=6: [{"title": "Lakeshoreteam.com | BBB", "url": "https://www.bbb.org/us/il/lakeshore",
                              "snippet": "lakeshoreteam.com BBB Accredited Business A+ rating. Chicago, IL"}]
    out = st.inspector(db, "sports", search, ds.Budget(db, 50), reader=lambda url, dump="text", timeout=20: "")
    assert out["checked"][0]["status"] == "vetted"
    q = db.one("SELECT alpha, beta FROM scout_queries WHERE query='q1'")
    assert q["alpha"] == 2 and q["beta"] == 1
    assert st.inbox(db, "sports", "merchant", "vetted")[0]["payload"]["id"] == d


def test_finder_learns_queries_and_takes_merchant_requests(tmp_path):
    db = _db(tmp_path)
    st.post(db, "sports", "merchant", "finder", "need_supplier", {"topic": "pickleball paddles"})
    seen = []

    def search(q, n=8):
        seen.append(q)
        return []
    st.finder(db, "sports", search, ds.Budget(db, 50), random.Random(1), n=50)
    assert any("pickleball paddles" in q for q in seen)
    assert db.one("SELECT origin FROM scout_queries WHERE query LIKE '%pickleball%'")["origin"] == "merchant"


def test_promote_turns_best_products_into_opportunities_and_learns(tmp_path):
    db = _db(tmp_path)
    good = _dist(db, "lakeshoreteam.com", score=90)
    _product(db, good, "Youth Soccer Ball Size 4", 6.0)
    _candidate(db, "Youth Soccer Ball Size 4", 24.99, 600)
    picks = [dict(x, industry="sports") for x in st.rank_products(db, "sports")]
    out = st.promote(db, picks, ask=lambda *a, **k: None)
    assert out and db.one("SELECT * FROM opportunities WHERE source='scout_teams'")["avenue"] == "dropshipping"
    assert st.promote(db, picks) == []                                   # never twice
    db.x("UPDATE scout_picks SET ts=?", (time.time() - 61 * DAY,))
    stats = st.learn(db)
    assert stats["sports"] == {"hit": 0, "miss": 1} and st._merchant_weight(db, "sports") < 1.0


def test_daily_round_runs_every_role(tmp_path):
    db = _db(tmp_path)
    good = _dist(db, "lakeshoreteam.com", score=90)
    _product(db, good, "Youth Soccer Ball Size 4", 6.0)
    _candidate(db, "Youth Soccer Ball Size 4", 24.99, 600)
    out = st.run(db, search=lambda q, n=8: [], teams=3, rng=random.Random(1),
                 reader=lambda url, dump="text", timeout=20: "", ask=lambda *a, **k: None)
    assert out["bots"] == 3 * len(ds.SCOUTS) and len(out["teams"]) == 3
    assert "best" in st.summary(db)
