import datetime as dt
import random
import time

from midas import customer_voice as cv, experiments as ex, launch_calendar as lc, market_intel as mi
from midas.db import DB


def test_calendar_dates_and_deadlines():
    ev = {e[0]: e[1] for e in lc.events(2026)}
    assert ev["Thanksgiving"] == dt.date(2026, 11, 26) and ev["Mother's Day"] == dt.date(2026, 5, 10)
    assert ev["Easter"] == dt.date(2026, 4, 5) and ev["Father's Day"] == dt.date(2026, 6, 21)
    up = lc.upcoming(dt.date(2026, 12, 1), 60)
    xmas = next(e for e in up if e["event"] == "Christmas")
    assert xmas["build_by"]["print_on_demand"] == "2026-12-04" and xmas["build_by"]["digital_products"] == "2026-12-11"
    week = lc.this_week(dt.date(2026, 12, 1))
    assert any(t["event"] == "Christmas" and t["channel"] == "print_on_demand" for t in week)


def test_calendar_feeds_market_intel(tmp_path):
    db = DB(tmp_path / "c.db", quiet=True)
    mi.ensure(db)
    assert lc.feed(db, dt.date(2026, 12, 1)) > 5
    assert db.one("SELECT COUNT(*) c FROM intel_obs WHERE source='calendar'")["c"] > 5


def test_customer_voice_requests_pains_and_privacy(tmp_path):
    db = DB(tmp_path / "v.db", quiet=True)
    mi.ensure(db)
    cv.ingest(db, "facebook", "m1", "Hi! Do you have dinosaur stickers for water bottles? email me at jo@x.com or 555-123-4567")
    cv.ingest(db, "etsy", "r1", "Cute but it took forever and the stickers were smaller than I expected")
    cv.ingest(db, "etsy", "r2", "Love it, perfect gift for my kids")
    cv.ingest(db, "etsy", "r2", "Love it, perfect gift for my kids")                 # same review twice: stored once
    rep = cv.report(db)
    assert rep["requests"][0][0].startswith("dinosaur stickers")
    assert {p["theme"] for p in rep["pains"]} == {"shipping", "size"} and all(p["fix"] for p in rep["pains"])
    assert rep["praise"]
    stored = " ".join(r["text"] for r in db.q("SELECT text FROM voice"))
    assert "jo@x.com" not in stored and "555-123-4567" not in stored
    assert db.one("SELECT COUNT(*) c FROM intel_obs WHERE source='customer_voice'")["c"] == 1


def test_customer_voice_from_facebook(tmp_path):
    db = DB(tmp_path / "f.db", quiet=True)
    db.set_setting("facebook_page_id", "99")
    data = {"data": [{"messages": {"data": [{"id": "a", "message": "Can you make hockey stickers?", "from": {"id": "5"}},
                                            {"id": "b", "message": "Sure! Coming soon.", "from": {"id": "99"}}]}}]}
    assert cv.collect_facebook(db, execute=lambda slug, args: (True, data)) == 1


def test_price_experiment_finds_revenue_winner_not_order_winner(tmp_path):
    db = DB(tmp_path / "e.db", quiet=True)
    try:
        ex.create(db, 1, "price", [4.0, 9.99], unit_cost=3.5)
        assert False, "should refuse a price under the margin floor"
    except ValueError:
        pass
    e = ex.create(db, 1, "price", [9.99, 14.99], unit_cost=3.0)
    ex.record(db, e["id"], 0, views=1000, orders=60, revenue=599.4)        # more orders...
    ex.record(db, e["id"], 1, views=1000, orders=55, revenue=824.45)       # ...but more money
    out = ex.evaluate(db, e["id"])
    assert out["status"] == "decided" and out["winner"] == 1
    rng = random.Random(1)
    e2 = ex.create(db, 2, "title", ["A", "B"])
    ex.record(db, e2["id"], 0, views=300, orders=3)
    ex.record(db, e2["id"], 1, views=300, orders=15)
    picks = [ex.choose(db, e2["id"], rng) for _ in range(200)]
    assert picks.count(1) > 150                                            # Thompson sends traffic to the leader
