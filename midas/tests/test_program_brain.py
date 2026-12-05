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


def test_pushes_are_graded_and_teach_line_by_site_fit(tmp_path):
    db = _db(tmp_path)
    now = time.time() - 40 * DAY
    sold = db.insert("products", name="Soccer Stickers", avenue="print_on_demand", niche="soccer", status="live")
    flop = db.insert("products", name="Golf Stickers", avenue="print_on_demand", niche="golf", status="live")
    pb.record(db, sold, "eBay", "marketplace", "print_on_demand", "push", now=now)
    pb.record(db, flop, "eBay", "marketplace", "print_on_demand", "push", now=now)
    db.insert("ledger", ts=now + 3 * DAY, product_id=sold, kind="revenue", amount=12, simulated=0, note="ebay sale 1")
    assert pb.observe(db) == 2
    fit, _ = pb.fit_posteriors(db)
    assert fit[("print_on_demand", "eBay")] == [2, 2]              # one sold, one didn't (from a 1/1 prior)
    row = db.one("SELECT * FROM pb_actions WHERE product_id=?", (sold,))
    assert row["sold"] == 1 and row["first_sale_days"] == 3.0


def test_levers_that_lifted_sales_are_chosen_first(tmp_path):
    db = _db(tmp_path)
    pb.ensure(db)
    for i in range(30):                                              # 'price_test' always lifted, 'variants' never did
        db.x("""INSERT INTO pb_actions(ts,product_id,site,ptype,avenue,action,lever,baseline,window_days,evaluated,outcome)
                VALUES(?,?,?,?,?,?,?,?,?,1,?)""", (time.time(), i, "", "marketplace", "x", "lever",
                                                  "price_test" if i % 2 else "variants", 0, 7, 5.0 if i % 2 else -1.0))
    picks = [pb.choose_levers(db, {"marketplace"}, random.Random(s), n=1)[0][1] for s in range(20)]
    assert picks.count("price_test") >= 17


def test_policy_genome_evolves_and_keeps_the_better_one(tmp_path):
    db = _db(tmp_path)
    t0 = time.time() - 30 * DAY
    assert "started" in pb.evolve(db, t0, random.Random(1))
    pid = db.insert("products", name="Planner", avenue="digital_products", niche="x", status="live")
    db.insert("ledger", ts=t0 + DAY, product_id=pid, kind="revenue", amount=140, simulated=0, note="etsy sale")
    out = pb.evolve(db, t0 + 15 * DAY, random.Random(1))
    assert out["kept"] == "challenger" and out["scored"] > 0
    g = pb.genome(db)
    for k, (lo, hi) in pb.GENOME_BOUNDS.items():
        assert lo <= g[k] <= hi
    nxt = pb.evolve(db, t0 + 30 * DAY, random.Random(2))             # a worse window keeps the champion
    assert nxt["kept"] == "champion"
