import json
import random
import time

from midas import market_intel as mi, program_brain as pb, syndicate
from midas.db import DB

DAY = 86400


def _db(tmp_path):
    db = DB(tmp_path / "p.db", quiet=True)
    mi.ensure(db)
    return db


def test_programs_are_classified_by_type():
    assert pb.classify("Amazon") == "marketplace"
    assert pb.classify("Redbubble / TeePublic / Zazzle") == "pod_network"
    assert pb.classify("Partnerize", "Retail and brand partnership programs") == "affiliate_network"
    assert pb.classify("Gumroad / Payhip") == "digital_store"
    assert pb.classify("Barnes & Noble Press") == "book_platform"


def test_profile_measures_real_results_per_site(tmp_path):
    db = _db(tmp_path)
    db.set_setting("marketplaces_on", ["eBay", "Etsy"])
    pid = db.insert("products", name="Soccer Sticker Pack", avenue="print_on_demand", niche="soccer", status="live")
    db.book(pid, "revenue", 12.0, 0, note="ebay sale order 1")
    db.book(pid, "revenue", 99.0, 1, note="ebay sale simulated")           # simulated money never counts
    prof = pb.profile(db)
    assert prof["eBay"]["joined"] and prof["eBay"]["orders_30d"] == 1 and prof["eBay"]["revenue_30d"] == 12.0
    assert prof["Etsy"]["joined"] and not prof["Amazon"]["joined"]
    assert prof["eBay"]["type"] == "marketplace" and "print_on_demand" in prof["eBay"]["lines"]


def test_profit_respects_fit_site_rules_and_margin(tmp_path):
    db = _db(tmp_path)
    prof = pb.profile(db)
    digital = {"name": "Budget Planner", "avenue": "digital_products", "niche": "", "price": 9, "unit_cost": 0}
    assert pb.expected_profit(digital, "Amazon", prof["Amazon"], random.Random(1)) == 0      # no digital on Amazon
    assert pb.expected_profit(digital, "Gumroad / Payhip", prof["Gumroad / Payhip"], random.Random(1)) > 0
    vape = {"name": "Vape Case", "avenue": "dropshipping", "niche": "vape", "price": 20, "unit_cost": 5}
    assert pb.expected_profit(vape, "Walmart", prof["Walmart"], random.Random(1)) == 0       # site refuses it
    loss = {"name": "Mug", "avenue": "print_on_demand", "niche": "", "price": 10, "unit_cost": 12}
    assert pb.expected_profit(loss, "Etsy", prof["Etsy"], random.Random(1)) == 0


def test_winners_go_to_joined_programs_and_unjoined_best_becomes_one_task(tmp_path, monkeypatch):
    db = _db(tmp_path)
    db.set_setting("marketplaces_on", ["eBay"])
    pid = db.insert("products", name="Retro Soccer Sticker Pack", avenue="print_on_demand", niche="soccer", status="live",
                    price=12, unit_cost=3)
    db.book(pid, "revenue", 12.0, 0, note="etsy sale 1")
    pushed = []
    monkeypatch.setattr(syndicate, "after_live", lambda db_, p, listing: pushed.append(p["id"]) or
                        {"auto": [], "assist": [], "connect_batch": ["eBay"], "ts": 0})
    tasks = []
    from midas import board
    monkeypatch.setattr(board.Board, "add_human_task", lambda self, kind, text: tasks.append(text))
    out = pb.route(db, live=True, rng=random.Random(2))
    assert pushed == [pid] and out["actions"][0]["product"] == "Retro Soccer Sticker Pack"
    pb.route(db, live=True, rng=random.Random(2))
    assert len(tasks) == len(set(tasks))                                  # each join suggestion asked once


def test_capacity_follows_the_real_win_rate(tmp_path):
    db = _db(tmp_path)
    now = time.time()
    for i in range(20):
        pid = db.insert("products", name=f"Item {i}", avenue="print_on_demand", niche="x", status="live")
        if i < 4:
            db.book(pid, "revenue", 10.0, 0)
    before = pb.scale(db, live=False, now=now)
    assert before["win_rate_60d"] == 0.2 and before["max_active_tests"] > 20
    out = pb.run(db, live=True, now=now, rng=random.Random(1))
    assert db.get_setting("max_active_tests") == out["scale"]["max_active_tests"]
    assert "winners" in pb.summary(db)
