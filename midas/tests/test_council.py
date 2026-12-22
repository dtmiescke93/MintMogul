import json
import time

from midas import council
from midas.db import DB

DAY = 86400


def _db(tmp_path):
    db = DB(tmp_path / "c.db", quiet=True)
    council.ensure(db)
    return db


def fake_models(ideas_by_model, judge_scores=None, verdicts=None):
    """m0 = judge, last model = critic, every model proposes."""
    def ask(provider, system, prompt, temp=0.7):
        assert "BUSINESS DATA" in system                       # every model is grounded
        if "Score each candidate" in prompt:
            return {"scores": judge_scores or []}
        if "ruthless critic" in prompt:
            return {"verdicts": verdicts or []}
        return {"items": ideas_by_model.get(provider, [])}
    return ask


def test_agreement_judge_and_guardrails(tmp_path):
    db = _db(tmp_path)
    idea = {"title": "Pickleball Paddle Cover Set", "avenue": "print_on_demand", "niche": "pickleball", "price": 19}
    ideas = {"m0": [idea, {"title": "Mickey Mouse Paddle", "avenue": "print_on_demand"}],
             "m1": [dict(idea, title="Pickleball paddle cover set")],
             "m2": [idea, {"title": "Desk Cable Organizer", "avenue": "print_on_demand"}]}
    out = council.ideate(db, [{"term": "pickleball", "source": "x"}], ["print_on_demand"], 5,
                         ask=fake_models(ideas, judge_scores=[{"i": 0, "total": 8}, {"i": 1, "total": 6}]))
    titles = [o["title"] for o in out]
    assert titles[0].lower().startswith("pickleball") and "3 models" in out[0]["why"]
    assert not any("Mickey" in t for t in titles)              # trademark never survives
    assert db.one("SELECT COUNT(*) c FROM council_decisions")["c"] == len(out)


def test_judge_fatal_and_critic_drop_or_fix(tmp_path):
    db = _db(tmp_path)
    ideas = {"m0": [{"title": "Glow Slime Kit", "avenue": "dropshipping"}, {"title": "Cat Window Perch", "avenue": "dropshipping"},
                    {"title": "Plant Mister", "avenue": "dropshipping"}]}
    ask = fake_models(ideas, judge_scores=[{"i": 0, "total": 9, "fatal": "choking hazard recalls"}, {"i": 1, "total": 7},
                                           {"i": 2, "total": 6}],
                      verdicts=[{"i": 1, "decision": "fix", "fixed": {"title": "Self-Watering Plant Mister Set"}},
                                {"i": 0, "decision": "keep"}])
    out = council.ideate(db, [], ["dropshipping"], 5, ask=lambda p, s, q, t=0.7: ask("m0", s, q, t))
    titles = [o["title"] for o in out]
    assert "Glow Slime Kit" not in titles and "Self-Watering Plant Mister Set" in titles


def test_ad_copy_respects_limits_and_claims(tmp_path):
    db = _db(tmp_path)
    ideas = {"m0": [{"title": "Guaranteed to make kids smarter", "headline": "Guaranteed smarter kids", "body": "x"},
                    {"title": "Screen-free afternoons", "headline": "Screen-free afternoons", "body": "50 dino pages kids color for hours."},
                    {"title": "x" * 60, "headline": "x" * 60, "body": "too long headline"}]}
    best = council.ad_copy(db, {"name": "Dino Coloring Book", "niche": "dinosaurs"}, "screen_free", "Old", "Old body",
                           ask=fake_models(ideas, judge_scores=[{"i": 0, "total": 7}]))
    assert best["headline"] == "Screen-free afternoons"


def test_real_sales_grade_the_models(tmp_path):
    db = _db(tmp_path)
    old = time.time() - 40 * DAY
    db.x("INSERT INTO council_decisions(ts,task,fp,title,proposers,score) VALUES(?,?,?,?,?,?)",
         (old, "product", council.fingerprint("Axolotl Night Light"), "Axolotl Night Light", json.dumps(["cerebras"]), 0.8))
    pid = db.insert("products", name="Axolotl Night Light", avenue="dropshipping", niche="axolotl", created=old + DAY, status="live")
    db.book(pid, "revenue", 30.0, 0)
    assert council.learn(db) == 1
    assert council.weights(db)["cerebras"] > 1.0


def test_no_models_means_fallback(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(council, "providers", lambda: [])
    assert council.ideate(db, [], ["print_on_demand"], 5) == []
    assert council.ad_copy(db, {"name": "x"}, "gift", "h", "b") is None
