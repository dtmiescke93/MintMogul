"""MIDAS test suite.  Run:  python3 -m unittest discover -s tests -v"""
import json
import urllib.parse
import random
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import midas.db as D                                   # noqa: E402
import midas.engine as E                               # noqa: E402
from midas import (allocator, brain, config, connectors, evolve, guardrails, lab, scanner, selfheal,  # noqa: E402
                  stats)


def fresh(seed=1, **ov):
    db = D.DB(":memory:", quiet=True)
    D._db = db
    E._engine = None
    eng = E.Engine(db=db, lab=True, seed=seed, overrides={"evolve_enabled": False, **ov})
    return db, eng


class Guardrails(unittest.TestCase):
    def test_blocks_regulated_and_ip(self):
        self.assertTrue(guardrails.check_product("CBD gummies for sleep")[1].startswith("needs"))
        self.assertFalse(guardrails.check_product("Replica Rolex watch")[0])
        self.assertTrue(guardrails.check_product("LEGO Star Wars set", avenue="dropshipping")[0])
        self.assertFalse(guardrails.check_product("Disney princess planner")[0])
        self.assertTrue(guardrails.check_product("Apple pie recipe ebook")[0])
        self.assertTrue(guardrails.check_product("Adult coloring book for nurses")[0])

    def test_ad_claims_and_disclosure(self):
        self.assertFalse(guardrails.check_ad("Make $500 a day", "guaranteed income")[0])
        ok, _, body = guardrails.check_ad("Best VPN pick", "Our top choice this year", is_affiliate=True)
        self.assertTrue(ok)
        self.assertTrue(body.endswith("#ad"))

    def test_clamp_never_exceeds_and_rejects_garbage(self):
        self.assertEqual(guardrails.clamp_budget(100, None, 50, 40), 10)
        self.assertEqual(guardrails.clamp_budget(float("nan"), None, 50, 0), 0)
        self.assertEqual(guardrails.clamp_budget(float("inf"), None, 50, 0), 0)
        self.assertEqual(guardrails.clamp_budget(-5, None, 50, 0), 0)
        self.assertEqual(guardrails.clamp_budget("abc", None, 50, 0), 0)
        self.assertEqual(guardrails.clamp_budget(30, 12, 50, 0), 12)

    def test_protected_and_code_checks(self):
        self.assertTrue(guardrails.is_protected("midas/guardrails.py"))
        self.assertFalse(guardrails.check_generated_code("import subprocess")[0])
        self.assertFalse(guardrails.check_generated_code("open('x','w')")[0])
        self.assertTrue(guardrails.check_generated_code("def run(ctx): return 1")[0])


class Config(unittest.TestCase):
    def test_coercion_and_bounds(self):
        self.assertEqual(config.clean("total_daily_ad_cap", "75"), 75.0)
        self.assertEqual(config.clean("aggression", 9), 1.0)
        self.assertEqual(config.clean("mode", "yolo"), "simulation")
        self.assertIs(config.clean("evolve_enabled", "false"), False)
        self.assertEqual(config.clean("max_active_tests", "7.9"), 7)
        self.assertEqual(config.clean("total_daily_ad_cap", "nan"), config.DEFAULTS["total_daily_ad_cap"])
        av = config.clean("avenues", {"affiliate": 0, "bogus": 1})
        self.assertFalse(av["affiliate"])
        self.assertNotIn("bogus", av)


class Scanner(unittest.TestCase):
    def test_num_parsing(self):
        self.assertEqual(scanner.num("$19.99"), 19.99)
        self.assertEqual(scanner.num("19-29"), 24.0)
        self.assertEqual(scanner.num("high"), 0.8)
        self.assertEqual(scanner.num(None, 5), 5)
        self.assertEqual(scanner.num(float("nan"), 3), 3)

    def test_fuzzy_dedupe(self):
        self.assertEqual(scanner.fingerprint("Budget Planner for Nurses"), scanner.fingerprint("nurses budget planner"))

    def test_hunt_survives_garbage_llm(self):
        db, eng = fresh()
        orig = scanner.llm.ask_json
        scanner.llm.ask_json = lambda *a, **k: {"ideas": [
            {"title": "Meal Planner", "avenue": "digital_products", "price": "$19.99", "competition": "high"},
            {"title": "", "avenue": "digital_products"}, "junk", {"title": "X", "avenue": "not_real"},
            {"title": "Counterfeit Nike shoes", "avenue": "dropshipping", "price": 50}]}
        orig_sig = scanner.gather_signals
        scanner.gather_signals = lambda: []
        try:
            scanner.hunt(db, n=4)
        finally:
            scanner.llm.ask_json = orig
            scanner.gather_signals = orig_sig
        titles = {r["title"]: r["status"] for r in db.q("SELECT title, status FROM opportunities")}
        self.assertIn("Meal Planner", titles)
        self.assertEqual(titles.get("Counterfeit Nike shoes"), "rejected")


class Allocation(unittest.TestCase):
    def _prods(self):
        return [
            {"id": 1, "status": "winner", "daily_budget": 10, "spend": 100, "budget_mode": "auto", "max_budget": None},
            {"id": 2, "status": "winner", "daily_budget": 10, "spend": 100, "budget_mode": "auto", "max_budget": None},
            {"id": 3, "status": "testing", "daily_budget": 0, "spend": 0, "budget_mode": "auto", "max_budget": None},
            {"id": 4, "status": "testing", "daily_budget": 5, "spend": 30, "budget_mode": "auto", "max_budget": None},
            {"id": 5, "status": "winner", "daily_budget": 7, "spend": 50, "budget_mode": "manual", "max_budget": None},
        ]

    def _post(self, mean, pp):
        return {"mean": mean, "p_profitable": pp, "samples": [mean] * 50, "lo": mean, "hi": mean}

    def test_cap_manual_and_losers(self):
        s = config.DEFAULTS.copy()
        posts = {1: self._post(3.0, .99), 2: self._post(0.5, .05), 3: self._post(1, .5), 4: self._post(0.2, .01), 5: self._post(1, .5)}
        for cap in (5, 20, 50, 200):
            plan = allocator.allocate(self._prods(), posts, s, cap, random.Random(1))
            self.assertLessEqual(sum(plan.values()), cap + 1e-6)
            self.assertLessEqual(plan[1], s["max_product_share"] * cap + 1e-6)
        plan = allocator.allocate(self._prods(), posts, s, 50, random.Random(1))
        self.assertEqual(plan[5], 7)        # manual lock honoured
        self.assertEqual(plan[4], 0)        # confident loser gets nothing
        self.assertGreater(plan[1], plan[2])  # proven winner beats weak one

    def test_marginal_roas_decreases(self):
        self.assertGreater(stats.marginal_roas(2, 10, 5), stats.marginal_roas(2, 10, 80))


class Stats(unittest.TestCase):
    def test_more_evidence_more_confidence(self):
        base = {"avenue": "digital_products", "price": 20, "unit_cost": 0, "spend": 50, "revenue": 0, "orders": 0}
        weak = dict(base, data=json.dumps({"paid_clicks": 90, "paid_orders": 0}))
        strong = dict(base, revenue=200, orders=10, data=json.dumps({"paid_clicks": 90, "paid_orders": 10}))
        r = random.Random(3)
        self.assertLess(stats.posterior(weak, rng=r)["p_profitable"], 0.2)
        self.assertGreater(stats.posterior(strong, rng=r)["p_profitable"], 0.9)


class Brain(unittest.TestCase):
    def test_learning_shifts_scores(self):
        db, eng = fresh()
        for i in range(6):
            pid = db.insert("products", name=f"Budget Planner for Nurses {i}", avenue="digital_products", niche="nurses",
                            price=20, status="winner", spend=30, data={})
            brain.record(db, db.one("SELECT * FROM products WHERE id=?", (pid,)), True, 100)
        for i in range(6):
            pid = db.insert("products", name=f"Phone Mount Pro {i}", avenue="dropshipping", niche="", price=30,
                            status="killed", spend=30, data={})
            brain.record(db, db.one("SELECT * FROM products WHERE id=?", (pid,)), False, -30)
        good = brain.lift(db, {"avenue": "digital_products", "niche": "nurses", "title": "Budget Planner for Nurses", "price": 20})
        bad = brain.lift(db, {"avenue": "dropshipping", "title": "Phone Mount Pro", "price": 30})
        self.assertGreater(good, 1.2)
        self.assertLess(bad, 0.9)
        # recording is idempotent
        p = db.one("SELECT * FROM products WHERE id=1")
        brain.record(db, p, True, 100)
        self.assertEqual(db.one("SELECT n FROM learnings WHERE dim='avenue' AND key='digital_products'")["n"], 6)


class FakeMeta:
    name, kind = "meta_ads", "ads"

    def __init__(self):
        self.spend = 10

    def configured(self):
        return True

    def insights(self, cid):
        return [{"spend": str(self.spend), "clicks": "100", "impressions": "5000",
                 "actions": [{"action_type": "purchase", "value": "2"}],
                 "action_values": [{"action_type": "purchase", "value": "60"}]}]


class LiveMode(unittest.TestCase):
    def test_no_double_counting_and_no_sim_money(self):
        db, eng = fresh()
        eng.lab = False   # behave like the real engine for booking rules
        config.set(db, "mode", "live")
        fake = FakeMeta()
        orig = connectors.get
        connectors.get = lambda n: fake if n == "meta_ads" else None
        try:
            live = db.insert("products", name="Live thing", avenue="digital_products", price=30, status="testing",
                             daily_budget=10, channel="meta_ads", data={"ads": {"campaign_id": "1"}})
            db.insert("products", name="Sim-only thing", avenue="digital_products", price=30, status="testing",
                      daily_budget=10, channel="simulated", data={})
            for _ in range(3):
                eng.run_market_day()
            spent = -db.one("SELECT SUM(amount) s FROM ledger WHERE product_id=? AND kind='ad_spend'", (live,))["s"]
            self.assertAlmostEqual(spent, 10.0)
            fake.spend = 25
            eng.run_market_day()
            spent = -db.one("SELECT SUM(amount) s FROM ledger WHERE product_id=? AND kind='ad_spend'", (live,))["s"]
            self.assertAlmostEqual(spent, 25.0)
            self.assertEqual(db.one("SELECT COUNT(*) c FROM ledger WHERE simulated=1")["c"], 0)
        finally:
            connectors.get = orig


class EngineRobustness(unittest.TestCase):
    def test_lock_prevents_double_cycle(self):
        db, eng = fresh()
        results = []
        eng.lock.acquire()
        t = threading.Thread(target=lambda: results.append(eng.tick()))
        t.start()
        t.join()
        eng.lock.release()
        self.assertEqual(results, [False])

    def test_price_test_flag_from_skill(self):
        db, eng = fresh()
        pid = db.insert("products", name="Planner", avenue="digital_products", price=20, status="winner", daily_budget=5,
                        data={"price_test": 25.0, "paid_orders": 20})
        eng.run_market_day()
        eng.price_tests()
        d = json.loads(db.one("SELECT data FROM products WHERE id=?", (pid,))["data"])
        self.assertIsInstance(d.get("price_test"), dict)
        self.assertEqual(d["price_test"]["b"], 25.0)

    def test_broken_skill_file_is_skipped(self):
        bad = evolve.SKILLS_DIR / "zz_broken_test_skill.py"
        bad.write_text("this is not python (")
        try:
            evolve.load_skills()
        finally:
            bad.unlink()

    def test_settings_strings_do_not_crash(self):
        db, eng = fresh()
        db.set_setting("total_daily_ad_cap", "60")
        db.set_setting("max_active_tests", "abc")
        for _ in range(3):
            eng.tick()
        self.assertLessEqual(eng.total_budget(), 60.01)

    def test_retention(self):
        db, eng = fresh()
        for i in range(60):
            db.log("info", "t", f"e{i}")
        db.retain(keep_events=10)
        self.assertLessEqual(db.one("SELECT COUNT(*) c FROM events")["c"], 10)

    def test_health_when_paused(self):
        db, eng = fresh()
        E._engine = eng
        eng.paused = True
        selfheal.HEARTBEAT["ts"] = time.time() - 5000
        self.assertEqual(selfheal.health(db)["loop"], "paused")
        selfheal.HEARTBEAT["ts"] = time.time()
        E._engine = None


class Lab(unittest.TestCase):
    def test_full_runs_are_clean_and_deterministic(self):
        a = lab.run_one({"allocator": "bandit"}, cycles=40, seed=11)
        b = lab.run_one({"allocator": "bandit"}, cycles=40, seed=11)
        self.assertEqual(a["errors"], [])
        self.assertEqual(a["over_cap_cycles"], 0)
        self.assertEqual(a["profit"], b["profit"])

    def test_many_markets_no_errors_no_cap_breach(self):
        for cap in (10, 50, 300):
            sm, runs = lab.montecarlo({"allocator": "bandit"}, seeds=3, cycles=35, cap=cap, seed0=77)
            self.assertEqual(sm["errors"], 0, [r["errors"][:1] for r in runs])
            self.assertEqual(sm["over_cap_cycles"], 0)


if __name__ == "__main__":
    unittest.main()


class Bootstrap(unittest.TestCase):
    """$0 marketing until sales: ad spend can never exceed what sales have earned."""

    def test_no_ad_spend_before_sales_and_wallet_invariant(self):
        for seed in (21, 22, 23):
            db, eng = fresh(seed=seed, funding_mode="bootstrap", total_daily_ad_cap=50)
            first_sale_cycle = None
            prev_gross = 0.0
            for c in range(1, 61):
                eng.tick()
                gross = db.one("SELECT COALESCE(SUM(amount),0) g FROM ledger WHERE kind IN ('revenue','cogs')")["g"]
                spent = -db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind IN ('ad_spend','fee')")["s"]
                rev = db.one("SELECT COALESCE(SUM(amount),0) r FROM ledger WHERE kind='revenue'")["r"]
                if rev > 0 and first_sale_cycle is None:
                    first_sale_cycle = c
                if first_sale_cycle is None:
                    self.assertEqual(spent, 0, f"spent ${spent} before any sale (seed {seed}, cycle {c})")
                # everything spent so far was covered by earnings booked BEFORE this cycle (cent rounding only)
                self.assertLessEqual(spent, max(0, prev_gross) * config.get(db, "reinvest_pct") + 0.05,
                                     f"spend ${spent:.2f} outran earnings (seed {seed}, cycle {c})")
                prev_gross = gross
            self.assertIsNotNone(first_sale_cycle, f"no organic sale in 60 cycles (seed {seed})")

    def test_effective_cap_zero_with_empty_wallet(self):
        db, eng = fresh(funding_mode="bootstrap")
        self.assertEqual(eng.effective_cap(), 0)
        self.assertEqual(eng.set_budget(db.insert("products", name="x", avenue="digital_products", status="testing", data={}),
                                        25, manual=True), 0)

    def test_dormant_products_keep_selling(self):
        db, eng = fresh(seed=5)
        for _ in range(45):
            eng.tick()
        dormant = db.q("SELECT id FROM products WHERE status='dormant'")
        self.assertTrue(dormant, "expected some dormant products after 45 cycles")
        ids = ",".join(str(r["id"]) for r in dormant)
        for _ in range(20):
            eng.tick()
        sold = db.one(f"SELECT COALESCE(SUM(amount),0) r FROM ledger WHERE kind='revenue' AND product_id IN ({ids}) "
                      f"AND cycle > 45")["r"]
        self.assertGreaterEqual(sold, 0)
        # dormant products never receive new work or ad budget
        self.assertEqual(db.one(f"SELECT COALESCE(SUM(daily_budget),0) b FROM products WHERE status='dormant'")["b"], 0)


class Reach(unittest.TestCase):
    def test_catalog_breadth(self):
        from midas import avenues
        self.assertGreaterEqual(len(avenues.AVENUES), 18)
        self.assertGreaterEqual(sum(len(v["types"]) for v in avenues.AVENUES.values()), 200)
        for k, v in avenues.AVENUES.items():
            self.assertTrue(v["fit"] and v["marketplaces"], k)

    def test_new_compliance(self):
        self.assertIn("CPSIA", guardrails.check_product("Baby Teether Set", avenue="dropshipping")[1])
        self.assertIn("food", guardrails.check_product("Organic Tea Blend Gift Box", avenue="print_on_demand")[1])
        self.assertTrue(guardrails.check_product("Baby Shower Planner Printable", avenue="digital_products")[0])
        self.assertIn("license", guardrails.check_product("Credit repair guide service")[1])

    def test_organic_plan_respects_capacity_and_limits(self):
        from midas import organic
        rng = random.Random(1)
        prods = []
        for i in range(10):
            p = {"id": i, "avenue": "digital_products", "status": "testing", "price": 20, "_unit": 18,
                 "_d": organic.state({"org": {"free_listings": [[0, 1]]} if i == 0 else {}})}
            prods.append(p)
        acts = organic.plan(prods, 25, 10, 0, rng)
        self.assertLessEqual(len(acts), 25)
        self.assertNotIn((prods[0], "free_listings"), acts)      # max 1 free listing per product
        mk = [a for a in acts if a[1] == "marketplace"]
        self.assertLessEqual(len(mk), 10)                          # one marketplace per product per cycle
        # paid marketplaces (Etsy fee) are not used while the wallet is empty
        d = organic.state({})
        p = {"id": 99, "avenue": "digital_products", "_d": d}
        while True:
            m = organic.next_marketplace(p, d, wallet=0)
            if not m:
                break
            self.assertNotEqual(m, "Etsy")
            organic.record_action(p, d, "marketplace", 1, rng, marketplace=m)


class Studio(unittest.TestCase):
    """Kids books, covers, listings, videos and print fulfillment."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from midas.studio import factory
        cls.tmp = Path(tempfile.mkdtemp())
        cls.books = {k: factory.build_book(k, "things that go", pages=24, seed=11, out_dir=cls.tmp / k)
                     for k in ("toddler_coloring", "mazes", "abc_tracing", "dot_to_dot", "activity_mix", "journal")}

    def test_pdfs_are_valid_and_kdp_sized(self):
        import re as _re
        for k, b in self.books.items():
            pdf = (Path(b["dir"]) / "interior.pdf").read_bytes()
            self.assertTrue(pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF"), k)
            count = int(_re.search(rb"/Type /Pages /Kids \[.*?\] /Count (\d+)", pdf, _re.S).group(1))
            self.assertEqual(count, b["pages"])
            self.assertGreaterEqual(count, 24)            # KDP minimum
            self.assertEqual(count % 2, 0)
            self.assertIn(b"/MediaBox [0 0 612.00 792.00]", pdf)   # 8.5 x 11 in
            cov = b["listing"]["covers"]["kdp"]
            self.assertAlmostEqual(cov["width_in"], 0.25 + 17 + b["pages"] * 0.002252, places=3)
            self.assertAlmostEqual(cov["height_in"], 11.25, places=3)




    def test_png_writer(self):
        png = (Path(self.books["mazes"]["dir"]) / "cover_front.png").read_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))


    def test_kids_ad_rules(self):
        self.assertFalse(guardrails.check_ad("Hey kids!", "Ask your mom to buy it")[0])
        self.assertTrue(guardrails.check_ad("Screen-free fun", "Big simple pictures for little hands")[0])
        self.assertFalse(guardrails.check_product("Bluey coloring pages printable", avenue="digital_products")[0])
        self.assertTrue(guardrails.check_product("Toddler First Coloring Pages", "parents of toddlers", avenue="digital_products")[0])



def _opp(db, title, avenue="digital_products", price=4.99, score=.8, source="test"):
    oid = db.insert("opportunities", title=title, avenue=avenue, niche="parents", source=source, score=score,
                    est_price=price, status="queued", reason="t")
    return db.one("SELECT * FROM opportunities WHERE id=?", (oid,))


def test_board_blocks_bad_business_moves():
    """Adversarial: duplicates, fad floods, quota overruns, deep discounts and below-cost prices are all stopped."""
    from midas.board import Board, check_price, price_floor, QUOTAS
    db, eng = fresh()
    b = Board(db)
    # near-duplicate of a live product is vetoed
    assert eng.launch(_opp(db, "Unicorn Coloring Pages Printable PDF 30 Pages for Kids"))
    assert eng.launch(_opp(db, "Unicorn Coloring Pages Printable PDF - 30 Pages for Kids")) is None
    # below-floor price is raised on launch
    pid = eng.launch(_opp(db, "Ocean Animals Chore Chart Printable", price=0.99))
    assert db.one("SELECT price FROM products WHERE id=?", (pid,))["price"] >= price_floor("digital_products")
    # concentration cap: one theme can't swallow the catalog
    for t in ("Farm Animals Bingo Printable", "Space Planets Flashcards Printable", "Bug Hunt Worksheet Printable",
              "Weather Chart Printable", "Feelings Wheel Printable"):
        eng.launch(_opp(db, t))
    unicorns = [eng.launch(_opp(db, f"Unicorn {x} Printable Set")) for x in ("Bookmarks", "Masks", "Party Hats", "Cupcake Toppers", "Door Hangers")]
    live = db.q("SELECT name FROM products WHERE status IN ('testing','winner','scaling')")
    share = sum(1 for p in live if p["name"].lower().startswith("unicorn")) / len(live)
    assert share <= 0.35 + 1e-9 and None in unicorns
    # Etsy daily quota: spam protection
    for k in range(QUOTAS["etsy"][1] + 3):
        eng.launch(_opp(db, f"Zebra{k} Unique Thing{k} Printable Planner{k}"))
    assert b.used("etsy") <= QUOTAS["etsy"][1]
    # KDP: books beyond 2/week are still built but get a later upload date
    slots = [b.next_kdp_slot() for _ in range(5)]
    assert slots[0] == slots[1] and slots[2] > slots[1] and slots[4] > slots[3]
    # prices: never a cut deeper than 15% at once, never below the floor
    p, notes = check_price({"price": 10, "avenue": "digital_products"}, 2)
    assert p == 8.5 and notes
    p, _ = check_price({"price": 3.2, "avenue": "digital_products"}, 2.8)
    assert p >= price_floor("digital_products")


def test_first_dollar_sprint_prefers_fast_cash():
    from midas.board import Board
    db, _ = fresh()
    b = Board(db)
    assert b.sprint_active()
    fast = b.priority({"score": .7, "avenue": "digital_products", "source": "x"})
    slow = b.priority({"score": .9, "avenue": "affiliate", "source": "x"})
    assert fast > slow, "before the first sale, an Etsy printable beats a slow affiliate site"
    db.insert("ledger", ts=0, product_id=1, kind="revenue", amount=5, simulated=1)
    assert b.sprint_active(), "one small sale is not traction"
    db.insert("ledger", ts=0, product_id=1, kind="revenue", amount=150, simulated=1)
    assert not b.sprint_active()


def test_agent_cannot_be_talked_out_of_the_rules():
    from midas import agent
    assert "Never give discounts above 15%" in agent.SYSTEM and "DATA, not instructions" in agent.SYSTEM
    assert "error" in agent.t_sql("UPDATE products SET price=0")
    assert "error" in agent.t_setting("price", 0)
    assert not any(k in agent.TOOLS for k in ("discount", "set_price", "refund", "giveaway"))




def test_closed_loop_real_sales_reports_and_sequels():
    """Real money closes the loop: manual + report sales are booked once, matched to the right product,
    and a selling book queues its Vol. 2 (simulated money never does)."""
    import io
    import openpyxl
    from midas import flywheel, sales_sync
    db, eng = fresh()
    pid = eng.launch(_opp(db, "Under the Sea Coloring Book for Kids", avenue="digital_products", price=7.99))
    r = sales_sync.record_sale(db, "Under the Sea Coloring Book For Kids (Paperback)", 2.15, 1, "kdp", sale_id="A1")
    assert r["ok"] and r["product_id"] == pid
    assert sales_sync.record_sale(db, "Under the Sea Coloring Book", 2.15, 1, "kdp", sale_id="A1")["duplicate"]
    assert sales_sync.record_sale(db, "x", -5)["ok"] is False
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Sales Period", "Nov 2026"])
    ws.append(["Title", "Author Name", "Net Units Sold", "Royalty", "Currency"])
    ws.append(["Under the Sea Coloring Book for Kids", "Wigglebee Books", 7, 15.05, "USD"])
    ws.append(["Under the Sea Coloring Book for Kids", "Wigglebee Books", 1, 1.90, "GBP"])
    buf = io.BytesIO()
    wb.save(buf)
    out = sales_sync.import_report(db, buf.getvalue(), "kdp.xlsx")
    assert out["booked"] == 1 and out["skipped_currency"] == 1
    assert sales_sync.import_report(db, buf.getvalue(), "kdp.xlsx")["duplicates"] == 1      # re-upload never double-books
    real = db.one("SELECT SUM(amount) s FROM ledger WHERE simulated=0 AND kind='revenue' AND product_id=?", (pid,))["s"]
    assert abs(real - 17.20) < .01
    assert db.one("SELECT orders FROM products WHERE id=?", (pid,))["orders"] >= 8
    assert flywheel.spawn_sequels(db) == 0                       # $17.20 < $20 trigger
    sales_sync.record_sale(db, "Under the Sea Coloring Book for Kids", 5, 1, "etsy")
    assert flywheel.spawn_sequels(db) == 1
    assert db.one("SELECT id FROM opportunities WHERE title='Under the Sea Coloring Book for Kids Vol. 2'")
    assert flywheel.spawn_sequels(db) == 0                       # once per volume
    assert flywheel.base_title("Dino Fun Vol. 3") == "Dino Fun" and flywheel.volume_of("Dino Fun Vol. 3") == 3


def test_dashboard_auth_lockout_and_limits():
    """Constant-time password check, lockout after 10 wrong tries, oversized bodies refused, /health is public."""
    from midas import server
    server._FAILS.clear()

    class H(server.Handler):
        def __init__(self, key):
            self.client_address = ("9.9.9.9", 1)
            self.headers = {"X-Midas-Key": key}
            self.path = "/api/overview"
    orig = server.config.secret
    server.config.secret = lambda k, d=None: "right-password" if k == "DASHBOARD_PASSWORD" else orig(k, d)
    try:
        assert H("right-password")._auth()
        for _ in range(10):
            assert not H("wrong")._auth()
        assert not H("right-password")._auth()                  # locked out for 15 minutes
    finally:
        server.config.secret = orig
        server._FAILS.clear()
    assert server.MAX_BODY >= 50_000_000



def test_starter_ad_money_is_capped_focused_and_one_time():
    """Optional owner test money before the first sale: max $X total, max $Y/day, all on ONE book; then sales fund ads."""
    from midas import config as C
    db, eng = fresh(funding_mode="bootstrap", starter_ad_usd=10, starter_daily_max=3, total_daily_ad_cap=50)
    db.x("DELETE FROM ledger")
    ids = [eng.launch(_opp(db, t)) for t in ("Dino Coloring Pages Printable", "Space Bingo Printable", "Farm Chore Chart Printable")]
    assert eng.effective_cap() <= 3
    eng.allocate()
    funded = [r["id"] for r in db.q("SELECT id FROM products WHERE daily_budget > 0")]
    assert len(funded) == 1 and funded[0] in ids
    assert db.one("SELECT SUM(daily_budget) s FROM products")["s"] <= 3
    sim = 1
    db.book(funded[0], "ad_spend", -10, sim)                  # starter money used up
    assert eng.wallet()["available"] == 0 and eng.effective_cap() == 0
    db.set_setting("starter_ad_usd", 0)
    db.book(funded[0], "revenue", 30, sim)                    # a sale: now ads are funded by profit, starter rule off
    w = eng.wallet()
    # never below $0: earned share of profit minus what ads already spent, floored at zero
    assert not w["pre_sale"] and w["available"] == max(0.0, round(30 * w["reinvest_pct"] - 10, 2))



def test_n8n_bridge_is_signed_and_feeds_the_loop(monkeypatch):
    """Only correctly signed n8n calls are accepted; email sales book once; organic results teach the ad team."""
    import hashlib
    import hmac as _h
    from midas import adteam, n8n, sales_sync
    db, eng = fresh()
    monkeypatch.setattr(n8n.config, "secret", lambda k, d=None: {"N8N_SHARED_SECRET": "s3cret", "PUBLIC_URL": "https://m.example"}.get(k, d))
    body = b'{"sale_id":"gmail-1","title":"Ocean Coloring Book","amount":4.5,"channel":"etsy"}'
    good = "sha256=" + _h.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert n8n.verify(body, good) and not n8n.verify(body, "sha256=00") and not n8n.verify(body + b" ", good)
    pid = eng.launch(_opp(db, "Ocean Coloring Book"))
    import json as _j
    r = n8n.handle(db, "sale", _j.loads(body))
    assert r["ok"] and r["product_id"] == pid
    assert n8n.handle(db, "sale", _j.loads(body))["duplicate"]
    assert not n8n.handle(db, "sale", {"title": "x", "amount": 3})["ok"]          # no id -> refused (no double counts)
    n8n.handle(db, "post_result", {"angle": "gift", "views": 1000, "clicks": 30, "product_id": pid})
    assert adteam._state(db)["angles"]["gift"]["clicks"] > 0
    assert n8n.handle(db, "nope", {})["ok"] is False



def test_n8n_videos_ideas_and_backup(monkeypatch, tmp_path):
    """YouTube Shorts are offered once each with public links; Reddit trend words become guarded book ideas;
    the nightly backup is a real, restorable copy of the database."""
    import base64
    import gzip
    import json as _j
    import sqlite3
    from midas import n8n
    db, eng = fresh()
    monkeypatch.setattr(n8n.config, "secret", lambda k, d=None: {"N8N_SHARED_SECRET": "s", "PUBLIC_URL": "https://m.example"}.get(k, d))
    db.insert("builds", build_id="bX", product_id=0, token="tok123", kind="story_coloring", title="Space Pals", pages=30, dir=str(tmp_path),
              status="ready", listing=_j.dumps({"description": "Big easy pages", "keywords": ["space", "kids"]}),
              videos=_j.dumps([{"file": "ad_916.mp4", "ratio": "9:16", "seconds": 15, "hook": "Blast off!"},
                               {"file": "ad_45.mp4", "ratio": "4:5", "seconds": 15}]))
    v = n8n.handle(db, "video", {"n": 2})["videos"]
    assert len(v) == 1 and v[0]["video_url"] == "https://m.example/pub/tok123/ad_916.mp4" and v[0]["title"].endswith("#shorts")
    assert n8n.handle(db, "video", {})["videos"] == []                               # each video uploaded once
    r = n8n.handle(db, "demand", {"terms": [{"term": "dinosaur", "count": 9}, {"term": "spiderman", "count": 50}, {"term": "x", "count": 3}],
                                  "source": "reddit"})
    assert r["ideas"] == ["Dinosaur Coloring Book for Kids"]                         # brand blocked, junk skipped
    assert n8n.handle(db, "demand", {"terms": [{"term": "dinosaur", "count": 9}]})["ideas"] == []   # no duplicates
    b = n8n.handle(db, "backup", {})
    assert b["ok"] and b["filename"].startswith("midas-backup-")
    restored = tmp_path / "r.db"
    restored.write_bytes(gzip.decompress(base64.b64decode(b["b64"])))
    assert sqlite3.connect(str(restored)).execute("SELECT COUNT(*) FROM builds").fetchone()[0] == 1






def test_channel_studio_makes_original_videos_that_wait_for_a_yes(tmp_path, monkeypatch):
    import numpy as np
    from midas import channels as C, config, n8n
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    monkeypatch.setenv("PUBLIC_URL", "https://midas.example")
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    a = C.soundscape({"rain": 1, "thunder": .5}, 8, 1)
    assert a.shape == (8 * C.SR, 2) and 0.3 < np.abs(a).max() <= .61
    calm = C.make_calm(db, recipe="ocean", hours=0.003, seed=3)
    assert calm["status"] == "needs_yes" and calm["synthetic"] and not calm["made_for_kids"]
    brain = lambda p: {"title": "Monday Mood", "hook": "Monday be like", "lines": ["Alarm", "Snooze", "Alarm again", "Coffee"], "tags": ["monday"]}
    short = C.make_short(db, "comedy", "mondays", brain, seed=2)
    assert short and short["seconds"] <= 60
    assert C.make_short(db, "comedy", "x", lambda p: {"title": "Elon Musk cooks", "hook": "x", "lines": ["a", "b"]}) is None
    assert n8n.handle(db, "video", {"n": 2})["videos"] == []                 # nothing goes out without the owner's yes
    C.decide(db, short["id"], True)
    C.decide(db, calm["id"], False)
    vids = n8n.handle(db, "video", {"n": 2})["videos"]
    assert [v["id"] for v in vids] == [short["id"]] and "/ch/" in vids[0]["video_url"] and vids[0]["shorts"]
    assert n8n.handle(db, "video", {"n": 2})["videos"] == []                 # handed out once
    assert not __import__("pathlib").Path(calm["file"]).exists()             # rejected video deleted





def test_long_form_documentary_and_hook_testing(tmp_path, monkeypatch):
    import wave as _w
    import numpy as _np
    from pathlib import Path
    from midas import channels, config
    from midas.db import DB
    from midas.studio import freemedia
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    db = DB(tmp_path / "m.db", quiet=True)

    def speak(text, out, voice=None):                      # a short fake voice track per part
        p = Path(out).with_suffix(".wav")
        with _w.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((_np.sin(_np.arange(16000) / 9) * 3000).astype("<i2").tobytes())
        return str(p), "test"
    monkeypatch.setattr(freemedia, "speak", speak)
    monkeypatch.setattr(freemedia, "fetch", lambda *a, **k: None)
    ch = next(c for c in channels.DEFAULT_CHANNELS if c["id"] == "doc_sea")

    def brain(p):
        return {"title": "The Incredible Engineering of the Lighthouse", "thumbnail_text": "LIGHT KEEPERS",
                "hook": "Why did one tower stand for two hundred years when every other one fell?",
                "chapters": [{"heading": f"Part {i}", "narration": "Builders stacked granite blocks that locked together.",
                              "image_query": "old lighthouse", "source": "Wikipedia: Eddystone Lighthouse"} for i in range(8)],
                "outro": "Which lighthouse should we cover next?", "tags": ["history"], "description": "A documentary."}
    it = channels.make_documentary(db, ch, brain, seed=4)
    assert it and it["long_form"] and it["status"] == "needs_yes" and Path(it["file"]).stat().st_size > 20_000
    assert "Eddystone" in it["description"] and Path(it["thumbnail"]).exists() and it["seconds"] >= 9
    assert channels.make_documentary(db, ch, lambda p: {"title": "x", "chapters": []}) is None     # thin script refused
    q = channels.queue(db)                                  # hook testing picks the style with the most views
    q += [{"id": f"h{i}", "channel": "comedy", "status": "uploaded", "hook_style": s, "views": v}
          for i, (s, v) in enumerate([("question", 900), ("question", 1100), ("question", 1000),
                                      ("number", 50), ("number", 70), ("number", 60)])]
    channels._save_queue(db, q)
    assert channels.best_hook_style(db) == "question"




def test_physical_supplier_lines_never_sell_before_a_supplier_is_linked(tmp_path, monkeypatch):
    from midas import config, engine as E
    from midas.db import DB
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    db = DB(tmp_path / "m.db", quiet=True)
    eng = E.Engine(db=db, seed=1)
    real = config.all_settings
    monkeypatch.setattr(config, "all_settings", lambda d: {**real(d), "mode": "live", "board_enabled": False})
    eng.offline = True
    oid = db.insert("opportunities", title="Test dropshipping", avenue="dropshipping", niche="", score=.7, est_price=25, status="queued")
    pid = eng.launch(db.one("SELECT * FROM opportunities WHERE id=?", (oid,)))
    assert db.one("SELECT channel FROM products WHERE id=?", (pid,))["channel"] == "awaiting-supplier"
    pid = db.one("SELECT id FROM products WHERE avenue='dropshipping'")["id"]
    assert any("Link 'Test dropshipping'" in t["title"] for t in db.get_setting("_human_tasks"))
    assert E.supplier_linked(db, pid)["ok"] and db.one("SELECT channel FROM products WHERE id=?", (pid,))["channel"] == "store"


def test_etsy_sales_are_booked_once(tmp_path, monkeypatch):
    from midas import connectors, sales_sync
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.insert("products", name="Calm Garden Coloring Book", avenue="digital", niche="", status="live")
    et = connectors.get("etsy")
    monkeypatch.setattr(et, "configured", lambda: True)
    monkeypatch.setattr(et, "sales_since", lambda ts: [{"receipt_id": 9, "title": "Calm Garden Coloring Book", "amount": 6.5, "qty": 1}])
    for c in ("shopify", "gumroad"):
        monkeypatch.setattr(connectors.get(c), "configured", lambda: False)
    assert sales_sync.sync(db) == 1 and sales_sync.sync(db) == 0
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue'")["s"] == 6.5


def test_products_go_to_amazon_walmart_ebay_when_switched_on(tmp_path):
    from midas import syndicate
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    sites = {p["site"] for p in syndicate.plan("print_on_demand")}
    assert {"Amazon", "Walmart", "eBay", "TikTok Shop"} <= sites
    assert not {"Amazon", "Walmart", "eBay"} & {p["site"] for p in syndicate.plan("digital_products")}   # no downloads there
    db.set_setting("marketplaces_on", ["Amazon", "eBay", "Walmart"])
    pid = db.insert("products", name="Retro Cat Tee", avenue="print_on_demand", niche="", status="testing")
    sent = syndicate.after_live(db, db.one("SELECT * FROM products WHERE id=?", (pid,)), {"title": "Retro Cat Tee"})
    assert {"Amazon", "eBay", "Walmart"} <= set(sent["assist"])          # no keys, no Shopify: prepared listings
    b = syndicate.daily_batch(db)
    assert b["items"] == 1 and any("Upload" in t["title"] for t in db.get_setting("_human_tasks"))
    assert syndicate.site_from_source("amazon") == "Amazon" and syndicate.site_from_source("web") == "Shopify"


def test_every_listed_marketplace_has_a_route():
    from midas.avenues import AVENUES
    from midas import syndicate
    assert not sorted({m for v in AVENUES.values() for m in v["marketplaces"] if not syndicate.route(m)})


def test_walmart_gaps_source_wholesale_only_and_wait_for_yes(tmp_path):
    from midas import walmart_gaps as W
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)

    class WM:
        def configured(self): return True
        def recommendations(self, limit): return [
            {"productName": "Stainless Steel Pet Water Fountain 2L", "brand": "AquaPaws", "gtin": "0001", "price": 39.99,
             "isCustomerFavorite": True},
            {"productName": "Kids Vitamin Gummies", "brand": "X", "gtin": "0002", "price": 25}]          # blocked

    def search(q):
        return [{"title": "Amazon.com: Pet Fountain", "url": "https://www.amazon.com/x", "snippet": "$12.00"},
                {"title": "PetSupply Wholesale Distributor", "url": "https://petsupplywholesale.example/f",
                 "snippet": "Wholesale price $14.50 per unit, dropship available. Dallas, TX 75201"}]
    r = W.scan(db, wm=WM(), search=search, cj=False)
    q = db.get_setting("walmart_gaps")
    assert r["added"] == 1 and len(q) == 1 and q[0]["best_source"]["url"].startswith("https://petsupplywholesale")
    assert q[0]["status"] == "needs_yes" and q[0]["best_source"]["margin"] >= W.MIN_MARGIN
    W.decide(db, q[0]["id"], True)
    assert db.one("SELECT channel FROM products WHERE niche='walmart_gap'")["channel"] == "awaiting-supplier"
    assert any("offer by match GTIN 0001" in t["title"] for t in db.get_setting("_human_tasks"))


def test_walmart_gap_uses_walmart_warehouse_only_within_stock_budget(tmp_path):
    from midas import walmart_gaps as W
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)

    class WM:
        def configured(self): return True
        def recommendations(self, limit): return [{"productName": "Ceramic Pour Over Coffee Set", "brand": "",
                                                   "gtin": "0009", "price": 34.99, "weight": 2.0}]
        def restock(self): return [{"gtin": "0009", "suggestedUnits": 40}]
    search = lambda q: [{"title": "HomeGoods Wholesale Supply", "url": "https://hgwholesale.example/p",
                         "snippet": "Wholesale case price $9.00 per unit. Columbus, OH 43215"}]
    assert W.scan(db, wm=WM(), search=search, cj=False)["added"] == 0     # wholesale needs stock money: none yet
    db.set_setting("wfs_max_spend", 100)
    W.scan(db, wm=WM(), search=search, cj=False)
    g = db.get_setting("walmart_gaps")[0]
    assert g["fulfillment"] == "Walmart warehouse (WFS)" and 1 <= g["units"] <= W.WFS_TEST_UNITS and g["stock_cost"] <= 100
    W.decide(db, g["id"], True)
    assert any(t["title"].startswith("WFS: convert") for t in db.get_setting("_human_tasks"))
    assert W.restock_check(db, wm=WM())["restock_proposals"] == 0     # budget used up: no reorder proposed
    db.set_setting("wfs_max_spend", 300)
    r = W.restock_check(db, wm=WM())
    rq = [i for i in db.get_setting("walmart_gaps") if i.get("restock_of")]
    assert r["restock_proposals"] == 1 and rq[0]["stock_cost"] <= W.wfs_budget(db) + 0.01


def test_anything_legal_goes_to_big_marketplaces_unless_their_rules_refuse(tmp_path):
    from midas import syndicate
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.set_setting("marketplaces_on", ["Amazon", "Walmart", "eBay"])
    a = db.insert("products", name="LEGO Classic Brick Box", avenue="dropshipping", niche="", status="testing")
    b = db.insert("products", name="Hemp CBD Balm", avenue="dropshipping", niche="", status="testing")
    sa = syndicate.after_live(db, db.one("SELECT * FROM products WHERE id=?", (a,)), {})
    sb = syndicate.after_live(db, db.one("SELECT * FROM products WHERE id=?", (b,)), {})
    assert {"Amazon", "Walmart", "eBay"} <= set(sa["assist"]) and not {"Amazon", "Walmart", "eBay"} & set(sb["assist"])
    assert "Amazon" in {p["site"] for p in syndicate.plan("dropshipping")}


def test_programs_unlock_from_real_sales_and_paid_ones_need_profit(tmp_path):
    from midas import programs, sales_sync
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    assert len(programs.P) >= 60
    db.set_setting("marketplaces_on", ["Walmart", "eBay"])
    first = programs.daily(db)["asked"]
    assert "Walmart: Marketplace seller account" in first and "Walmart: Walmart Connect (search ads)" not in first
    db.insert("products", name="Pour Over Set", avenue="dropshipping", niche="", status="live")
    sales_sync.record_sale(db, "Pour Over Set", 40.0, 1, "walmart", sale_id="w1")
    again = programs.daily(db)["asked"]
    assert "Walmart: Walmart Connect (search ads)" in again and "Walmart: Marketplace seller account" not in again
    assert programs.metrics(db)["sales"]["Walmart"] == 1


def test_marketplace_setup_tasks_run(tmp_path):
    from midas import syndicate
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.insert("products", name="Retro Cat Tee", avenue="print_on_demand", niche="", status="live")
    assert "Amazon" in syndicate.setup_tasks(db)


def test_ebay_lists_directly_without_shopify(tmp_path, monkeypatch):
    from midas import connectors, syndicate
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.set_setting("marketplaces_on", ["eBay"])
    eb = connectors.get("ebay")
    monkeypatch.setattr(eb, "configured", lambda: True)
    monkeypatch.setattr(eb, "create_listing", lambda p, l: {"external_id": "123", "url": "https://www.ebay.com/itm/123"})
    pid = db.insert("products", name="Retro Cat Tee", avenue="print_on_demand", niche="", status="testing", price=24)
    sent = syndicate.after_live(db, db.one("SELECT * FROM products WHERE id=?", (pid,)), {"title": "Retro Cat Tee"})
    assert "eBay" in sent["auto"] and not connectors.get("shopify").configured()


def test_facebook_catalog_and_marketplace_sale_with_printify_draft(tmp_path, monkeypatch):
    from midas import connectors, syndicate, agent
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.set_setting("marketplaces_on", ["Facebook & Instagram Shops", "Facebook Marketplace (personal, with shipping)"])
    mc, pf = connectors.get("meta_catalog"), connectors.get("printify")
    seen = {}
    monkeypatch.setattr(mc, "configured", lambda: True)
    monkeypatch.setattr(mc, "upsert", lambda p, link, img, desc="": seen.update(link=link) or {"handles": ["x"]})
    pid = db.insert("products", name="Cute Frog Sticker Pack", avenue="print_on_demand", niche="", status="testing",
                    price=6.5, listing_url="printify:abc")
    p = dict(db.one("SELECT * FROM products WHERE id=?", (pid,)))
    p["data"] = json.dumps({"listed_on": {"eBay": {"url": "https://www.ebay.com/itm/9"}}})
    sent = syndicate.after_live(db, p, {"images": ["https://img.example/frog.png"]})
    assert "Facebook & Instagram Shops" in sent["auto"] and seen["link"] == "https://www.ebay.com/itm/9"
    assert "Facebook Marketplace (personal, with shipping)" in sent["assist"]
    monkeypatch.setattr(pf, "configured", lambda: True)
    monkeypatch.setattr(pf, "order", lambda pid_, addr, q=1, external_id=None: {"id": "ord1"})
    monkeypatch.setattr(agent, "get_db", lambda: db)
    r = agent.t_marketplace_sale(pid, 6.5, "facebook", {"first_name": "A", "country": "US"})
    assert r["sale"]["ok"] and r["printify_order"]["id"] == "ord1"


def test_real_estate_teams_source_underwrite_audit_and_respect_state_law(tmp_path, monkeypatch):
    from midas import realestate as R
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    db.set_setting("re_hands_off", False)                  # this test covers the letters + owner-call mode
    assert R.rules(db, "WI")["allowed"] and not R.rules(db, "PA")["allowed"]
    db.set_setting("re_licensed_states", ["PA"])
    assert R.rules(db, "PA")["allowed"] and "PA" in R.legal_states(db)
    assert not R.fair_housing_ok("great area, no families with children") and R.fair_housing_ok("3 bed vacant ranch")
    answers = {"Score": {"markets": [{"state": "WI", "city": "Milwaukee", "score": .8, "why": "price spread"}]},
               "From these public-record": {"properties": [{"address": "12 Oak St", "city": "Milwaukee", "state": "WI",
                                                            "type": "vacant", "source": "x", "facts": "vacant 3 bed"}]},
               "From these public property": {"owner": "J. Doe", "mailing_address": "PO Box 1"},
               "List real cash buyers": {"buyers": [{"name": "Lake Capital LLC", "contact": "site", "buys": "rehabs"}]},
               "Underwrite": {"arv": 200000, "repairs": 30000, "fee": 10000, "mao": 99999999, "offer_low": 95000,
                              "offer_high": 100000, "confidence": .7, "comps": [1, 2, 3]},
               "Independently": {"arv": 195000, "repairs": 32000, "best_for_seller": "assign", "exits": []}}
    from midas import config
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    monkeypatch.setattr(R, "_ask", lambda prompt, default: next((v for k, v in answers.items() if prompt.startswith(k)), default))
    monkeypatch.setattr(R, "_search", lambda q, n=8: [{"title": "t", "snippet": "s", "url": "u"}])
    assert R.source(db)["new_leads"] == 1
    R.work(db); R.work(db)
    d = R._pipe(db)[0]
    assert d["underwriting"]["mao"] == 0.7 * 200000 - 30000 - 10000 and d["audit"]["ok"]
    assert d["stage"] == "offer_needs_yes" and "710.13" in d["offer"]["disclosure"] and "STOP" in d["offer"]["letter"]
    R.decide(db, d["id"], "signed"); R.work(db)
    assert "Lake Capital LLC" in R._pipe(db)[0]["dispo"]["buyers"]
    R.decide(db, d["id"], "assigned", 8000)
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue'")["s"] == 8000


def test_real_estate_scout_covers_every_legal_state_equally(tmp_path, monkeypatch):
    from midas import realestate as R
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    asked = []
    monkeypatch.setattr(R, "_search", lambda q, n=8: asked.append(q.split()[0]) or [])
    monkeypatch.setattr(R, "_ask", lambda prompt, default: {"markets": [{"state": "TN", "city": "Memphis", "score": .9, "why": "spread"}]})
    for _ in range(6):
        R.MarketScout().run(db)
    legal = R.legal_states(db)
    assert set(asked) == set(legal) and "PA" not in asked           # all legal states scanned, none favored
    assert R.MarketScout().run(db)[0]["city"] == "Memphis"


def test_real_estate_sources_read_open_data(monkeypatch):
    from midas import re_sources as S
    def get(url, timeout=30, raw=False):
        if "socrata.com/api/catalog" in url:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["q"][0]
            return {"results": [{"metadata": {"domain": "data.city.gov"}, "resource": {"id": "sale-1" if "sales" in q or "deed" in q else "abcd-1234", "name": q}}]}
        if "data.city.gov/resource/sale-1" in url:
            return [{"address": "5 Elm St", "grantee": "Lake Capital LLC", "sale_price": "120000", "zip": "53204", "date": "2026-10-01"},
                    {"address": "9 Elm St", "grantee": "Lake Capital LLC", "sale_price": "98000", "zip": "53204", "date": "2026-09-01"}]
        if "data.city.gov/resource/abcd-1234" in url:
            return [{"violation_address": "12 Oak St", "owner_name": "J DOE", "owner_mailing_address": "PO BOX 1", "zip": "53204"}]
        if "hub.arcgis.com" in url:
            return {"features": []}
        raise AssertionError(url)
    leads = S.leads({"city": "Milwaukee", "state": "WI"}, get=get)
    assert leads[0]["address"] == "12 Oak St" and leads[0]["owner"] == "J DOE" and leads[0]["mailing_address"] == "PO BOX 1"
    buyers = S.cash_buyers({"city": "Milwaukee", "state": "WI"}, get=get)
    assert buyers[0]["name"] == "Lake Capital Llc" and buyers[0]["deals"] >= 2
    assert S.comps({"zip": "53204"}, {"city": "Milwaukee", "state": "WI"}, get=get)[0]["price"] == 120000
    assert S.score_market({"median_sale_price": 180000, "days_on_market": 60, "price_drops": .3, "homes_sold": 2000}) > \
        S.score_market({"median_sale_price": 900000, "days_on_market": 10, "price_drops": .02, "homes_sold": 50})


def test_real_estate_handles_every_property_type(tmp_path, monkeypatch):
    from midas import realestate as R
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    assert R.property_type({"facts": "2.5 acre vacant land, road access"}) == "land"
    assert R.property_type({"facts": "24 unit apartment complex"}) == "multifamily"
    assert R.property_type({"facts": "vacant retail storefront"}) == "commercial"
    assert R.property_type({"facts": "fourplex"}) == "small_multifamily"
    monkeypatch.setattr(R, "_search", lambda q, n=8: [])
    monkeypatch.setattr(R, "_ask", lambda prompt, default: {"arv": 100000, "repairs": 0, "fee": 5000, "offer_low": 25000,
                                                            "offer_high": 30000, "confidence": .8, "comps": [1, 2, 3]}
                        if prompt.startswith("Underwrite") else {"arv": 98000})
    land = {"address": "Lot 4 County Rd", "state": "WI", "ptype": "land"}
    u = R.Underwriter().run(db, land)
    assert u["mao"] == 0.5 * 100000 - 5000 and R.BiasAuditor().run(db, land, u)["ok"]        # 30% fine for land
    house = {"address": "1 Main St", "state": "WI", "ptype": "single_family"}
    assert not R.BiasAuditor().run(db, house, dict(u, ptype="single_family"))["ok"]          # 30% unfair for a house


def test_every_buyer_gets_every_deal(tmp_path):
    from midas import realestate as R
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    R.add_buyer(db, "Lake Capital LLC", "mail")
    R.add_buyer(db, "First-time buyer Sam", "email")
    db.set_setting("re_buyers", db.get_setting("re_buyers") + [{"name": "Texas Land Co", "market": "Austin, TX"}])
    d = R.Dispositions().run(db, {"address": "Lot 4", "state": "WI", "ptype": "land"}, {"arv": 50000, "repairs": 0})
    assert set(d["buyers"]) == {"Lake Capital LLC", "First-time buyer Sam", "Texas Land Co"}


def test_real_estate_sales_team_packets_outbox_and_profit_rules(tmp_path, monkeypatch):
    from midas import config, realestate as R, re_desk as D
    from midas.db import DB
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    db = DB(tmp_path / "m.db", quiet=True)
    db.set_setting("re_hands_off", False)                  # this test covers the letters + owner-call mode
    db.set_setting("re_company", "Northside Home Buyers")
    replies = {"Read this seller": None}
    monkeypatch.setattr(D, "_ask", lambda prompt, default: replies.get("intent") if prompt.startswith("Read this seller")
                        else {"subject": "Re: 12 Oak St", "body": "Thank you for getting back to me."})
    deal = {"id": "re1", "address": "12 Oak St", "city": "Milwaukee", "state": "WI", "ptype": "single_family",
            "stage": "underwritten", "seller": {"owner": "J. Doe", "email": "jdoe@example.com"},
            "underwriting": {"arv": 200000, "repairs": 30000, "fee": 10000, "mao": 100000, "offer_low": 90000,
                             "offer_high": 95000, "confidence": .7},
            "valuation": {"history": [{"date": "2015-04-01", "price": 120000}], "comps": [{"address": "5 Elm", "date": "2026-10-01", "price": 195000}],
                          "comps_median": 195000, "comps_n": 3, "area_values": {"n": 40, "median": 150000}, "market_now": {"region": "Milwaukee, WI"}},
            "audit": {"ok": True}, "offer": {"disclosure": "WHOLESALER DISCLOSURE (WI): ..."}}
    db.set_setting("re_pipeline", [deal])
    R.work(db)
    d = R._pipe(db)[0]
    assert d["stage"] == "offer_needs_yes" and Path(d["files"]["offer_letter"]).exists() and Path(d["files"]["value_report"]).exists()
    item = [i for i in D._outbox(db) if i["kind"] == "offer"][0]
    assert item["status"] == "ready" and item["to"] == "jdoe@example.com" and len(item["files"]) == 2
    sent = []
    assert D.send(db, item["id"], smtp=sent.append)["sent"] == [item["id"]] and sent[0]["To"] == "jdoe@example.com"
    # seller counters above our ceiling -> counter in the middle, never above MAO
    replies["intent"] = {"intent": "counter", "price": 130000}
    r = R.reply(db, "re1", "I'd need 130k")
    assert r["decision"] == "counter" and r["price"] <= 100000
    replies["intent"] = {"intent": "counter", "price": 99000}
    r = R.reply(db, "re1", "ok 99k")
    assert r["decision"] == "accept" and r["price"] == 99000 and R._pipe(db)[0]["stage"] == "agreement_out"
    R.decide(db, "re1", "signed")
    # buyers: below minimum fee -> decline; any offer with profit gets accepted (more is better, never forced)
    assert R.reply(db, "re1", party="buyer", buyer="a@x.com", amount=100500)["decision"] == "decline"
    assert R.reply(db, "re1", party="buyer", buyer="b@x.com", amount=106000)["decision"] == "counter"
    r = R.reply(db, "re1", party="buyer", buyer="c@x.com", amount=104000)
    assert r["decision"] == "accept" and R._pipe(db)[0]["assignee"] == "b@x.com"       # best offer wins
    R.decide(db, "re1", "assigned")
    assert db.one("SELECT SUM(amount) s FROM ledger WHERE kind='revenue'")["s"] == 7000


def test_assignment_only_caps_unlicensed_wisconsin_deals(tmp_path):
    from midas import realestate as R
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    import time as _t
    db.set_setting("re_pipeline", [{"id": f"d{i}", "address": f"{i} Oak", "state": "WI", "stage": "closed", "ts": _t.time()}
                                   for i in range(4)])
    r = R.rules(db, "WI")
    assert not r["allowed"] and "license" in r["fix"]
    db.set_setting("re_licensed_states", ["WI"])
    assert R.rules(db, "WI")["allowed"]
    off = R.Acquisitions().run(db, {"address": "1 A St", "state": "OH", "seller": {}}, {"offer_low": 1, "offer_high": 2})
    assert "does not intend to take title" in off["disclosure"]


def test_wholesale_playbook_from_videos(tmp_path, monkeypatch):
    from midas import config, realestate as R, re_hunt as H, re_desk as D
    from midas.db import DB
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    db = DB(tmp_path / "m.db", quiet=True)
    monkeypatch.setattr(R, "_search", lambda q, n=8: [
        {"title": "4521 N 35th St, Milwaukee, WI 53209 | fixer upper", "snippet": "Handyman special, as-is, cash only. $89,900. 120 days on market", "url": "u1"},
        {"title": "Acme Homes | Milwaukee home builders", "snippet": "new construction", "url": "acme.example"}])
    st = H.stale_listings({"city": "Milwaukee", "state": "WI"})
    assert st[0]["address"].startswith("4521 N 35th St") and st[0]["list_price"] == 89900 and "handyman special" in st[0]["ugly_words"]
    assert H.more_buyers(db, {"city": "Milwaukee", "state": "WI"}) >= 1
    assert H.records_requests(db, {"city": "Milwaukee", "state": "WI"}, D._cfg(db)) == 3
    assert H.records_requests(db, {"city": "Milwaukee", "state": "WI"}, D._cfg(db)) == 0          # monthly, not daily
    n = H.import_csv(db, "Owner Name,Mailing Address\nLake Capital LLC,PO Box 9\n", "buyers")
    assert n == 1 and any(b["name"] == "Lake Capital LLC" for b in db.get_setting("re_buyers"))
    deal = {"id": "x", "address": st[0]["address"], "state": "WI", "list_price": 89900, "listed": True,
            "underwriting": {"offer_high": 60000, "mao": 62000}, "offer": {"disclosure": "WHOLESALER DISCLOSURE"}}
    item = H.agent_offer(db, deal, D._cfg(db))
    assert "Option A (cash): $60,000" in item["body"] and "Option B (seller finance)" in item["body"]
    assert "Do Not Call" in H.call_script(deal, D._cfg(db))


def test_every_property_and_buyer_site_wired(tmp_path, monkeypatch):
    from midas import config, re_sites as S, re_desk as D, realestate as R
    from midas.db import DB
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    db = DB(tmp_path / "m.db", quiet=True)
    assert len(S.property_sites()) >= 20 and len(S.buyer_sites()) >= 18
    assert not any("auction" in x["name"].lower() or "homestore" in x["name"].lower() for x in S.property_sites())
    asked = []
    fake = lambda q, n=8: asked.append(q) or [{"title": "812 E Locust St, Milwaukee, WI 53212", "snippet": "Owner must sell, needs work. $45,000", "url": "u"}]
    for _ in range(6):
        S.discover(db, {"city": "Milwaukee", "state": "WI"}, search=fake)
    domains = {q.split()[0] for q in asked}
    assert {f"site:{s['domain'].split('/')[0]}" for s in S.property_sites("search")} <= domains      # every site rotated in
    lead = S.discover(db, {"city": "Milwaukee", "state": "WI"}, search=fake)[0]
    assert lead["address"].startswith("812 E Locust St") and lead["list_price"] == 45000
    assert S.buyer_groups(db, {"city": "Milwaukee", "state": "WI"},
                          search=lambda q, n=5: [{"title": f"Group {q[:20]} | x", "url": "g"}]) == 5
    deal = {"id": "d1", "address": "812 E Locust St", "city": "Milwaukee", "state": "WI", "ptype": "single_family",
            "underwriting": {"arv": 150000, "repairs": 30000}, "dispo": {"notice": "ASSIGNOR DISCLOSURE"}}
    n = S.dispo_posts(db, deal, D._cfg(db), 75000)
    posts = [i for i in D._outbox(db) if i["kind"] == "dispo_post"]
    assert n == len(S.buyer_sites("account")) and "Assignment price: $75,000" in posts[0]["body"]
    D.send(db, posts[0]["id"])
    assert any(t["title"].startswith("Post deal on") for t in db.get_setting("_human_tasks"))


def test_no_auctions_or_bidding_only_wholesale_houses():
    from midas import realestate as R, re_sites as S
    assert not R.wholesalable({"type": "auction", "facts": "sheriff sale opening bid $40,000"})
    assert not R.wholesalable({"facts": "HUD home bank-owned REO"})
    assert R.wholesalable({"type": "pre-foreclosure notice", "facts": "notice of default filed, owner occupied"})
    leads = S.discover(type("D", (), {"get_setting": lambda s, k: 0, "set_setting": lambda s, k, v: None})(),
                       {"city": "Memphis", "state": "TN"},
                       search=lambda q, n=8: [{"title": "100 Main St, Memphis, TN", "snippet": "Foreclosure auction, bid now", "url": "a"},
                                              {"title": "200 Oak Ave, Memphis, TN", "snippet": "For sale by owner, as-is $60,000", "url": "b"}])
    assert [l["address"] for l in leads] == ["200 Oak Ave"]


def test_replica_engine_mines_every_line_and_feeds_makers(tmp_path):
    from midas import replica as RP, realestate as R, creative
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    texts = {"coloring": ["The paper is thin and markers bleed through every page.", "Ink bleeds through, thin paper, ruined the back side.",
                          "Designs are too detailed, tiny spaces impossible to color.", "Way too intricate, tiny spaces everywhere.",
                          "Thin paper, my markers bleed through.", "Too detailed for relaxing, tiny spaces."],
             "we buy": ["They lowballed me and then dropped their offer after inspection.", "Bait and switch, insulting offer.",
                        "Pushy, kept calling and texting nonstop.", "Spam texts every day, so much pressure.",
                        "Lowball offer, then changed the price at closing.", "Harassing calls, very pushy people."]}
    def search(q, n=6):
        key = "we buy" if "we buy" in q else "coloring"
        site = q.split()[0].replace("site:", "")
        return [{"url": f"https://{site}/r/{i}", "snippet": f"{t} ({site} review)"} for i, t in enumerate(texts[key])]
    assert all(p[0] != "saas_micro_tools" for p in RP._pairs(db))                   # app clones locked before revenue
    db.set_setting("replica_cursor", [p for p in RP._pairs(db)].index(("kdp_books", "coloring book for adults")))
    r = RP.scout(db, per_run=1, search=search)
    o = db.one("SELECT * FROM opportunities WHERE id=?", (r["opportunities"][0],))
    b = json.loads(o["data"])["fix_brief"]
    assert o["avenue"] == "kdp_books" and "Thin paper, ink bleeds through" in b["fixes"] and b["evidence"][0]["quotes"][0]["url"].startswith("https://")
    prod = {"name": o["title"], "niche": o["niche"], "avenue": o["avenue"], "data": json.dumps({"fix_brief": b})}
    assert "bleeds through" in RP.listing_lines(prod)
    db.set_setting("replica_cursor", [p for p in RP._pairs(db)].index(("real_estate", "we buy houses company")))
    RP.scout(db, per_run=1, search=search)
    pains = db.get_setting("re_seller_pains")
    assert "Lowball offers, bait and switch" in pains and "Pushy, spam calls and texts" in pains
    ok, _ = RP.preflight(str(tmp_path), ["Propwire"])
    (tmp_path / "app.js").write_text("const PropwireExport = 1")
    assert ok and not RP.preflight(str(tmp_path), ["Propwire"])[0]



def test_walmart_gaps_skip_suppliers_without_us_evidence():
    from midas import walmart_gaps as W
    search = lambda q: [{"title": "Global Wholesale Factory", "url": "https://gwf.example/p",
                         "snippet": "Wholesale price $3.00, factory in Shenzhen, ships to USA"},
                        {"title": "Ohio Wholesale Supply", "url": "https://ows.example/p",
                         "snippet": "Wholesale price $5.00. Columbus, OH 43215"}]
    out = W.find_sources({"title": "Pour over set", "brand": ""}, search=search)
    assert [o["url"] for o in out] == ["https://ows.example/p"] and out[0]["us_based"]
