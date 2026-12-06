import json
import time

from midas import market_intel as mi
from midas.db import DB

DAY = 86400


def _db(tmp_path):
    db = DB(tmp_path / "m.db", quiet=True)
    mi.ensure(db)
    return db


def test_terms_cluster_into_one_topic(tmp_path):
    db = _db(tmp_path)
    a = mi.record(db, "Pickleball Paddles", "web_trends")
    b = mi.record(db, "pickleball paddle", "pinterest_keywords")
    assert a == b == "paddle pickleball"
    assert set(json.loads(db.one("SELECT sources FROM intel_topics")["sources"])) == {"web_trends", "pinterest_keywords"}


def test_multi_source_rising_beats_single_source_spike(tmp_path):
    db = _db(tmp_path)
    now = time.time()
    for d in range(10):                                  # real trend: several sources, steady then accelerating
        for src in ("pinterest_keywords", "marketplace", "youtube"):
            mi.record(db, "weighted blanket for kids", src, 1.0 + (2.0 if d < 4 else 0), ts=now - d * DAY)
    mi.record(db, "viral spinning top meme", "web_trends", 3.0, ts=now - 5 * DAY)   # one-off spike
    tops = mi.analyse(db, now=now)
    topics = {t["topic"]: t for t in db.q("SELECT * FROM intel_topics")}
    real = topics[mi.topic_key("weighted blanket for kids")]
    fad = topics[mi.topic_key("viral spinning top meme")]
    assert real["opportunity"] > 0.4 and real["stage"] in ("rising", "emerging", "peak", "evergreen")
    assert fad["stage"] == "fad" and fad["opportunity"] == 0
    assert tops[0]["topic"] == real["topic"]


def test_trademarks_never_become_opportunities(tmp_path):
    db = _db(tmp_path)
    for src in ("pinterest_keywords", "marketplace", "youtube"):
        mi.record(db, "Disney princess stickers", src, 2.0)
    mi.analyse(db)
    assert db.one("SELECT opportunity FROM intel_topics")["opportunity"] == 0


def test_analyst_concepts_are_guardrailed_and_feed_the_hunter(tmp_path):
    db = _db(tmp_path)
    for src in ("pinterest_keywords", "marketplace", "youtube"):
        mi.record(db, "mushroom lamp", src, 2.0)
    tops = mi.analyse(db)
    fake_llm = lambda p: {"concepts": [{"title": "Mushroom Night Light Coloring Book", "avenue": "kdp_books", "why": "x"},
                                       {"title": "Super Mario Mushroom Lamp", "avenue": "print_on_demand", "why": "y"}],
                          "counter_products": ["Mushroom lamp replacement bulbs"], "angle": "cozy", "risks": ""}
    briefs = mi.analyst(db, tops, ask=fake_llm)
    titles = [c["title"] for c in briefs[0]["concepts"]]
    assert "Mushroom Night Light Coloring Book" in titles and not any("Mario" in t for t in titles)
    sigs = mi.signals_for_hunter(db)
    assert {"market_intel", "market_intel_concept", "market_intel_counter"} <= {s["source"] for s in sigs}
    mi.feed(db, tops)
    assert any(s.get("source") == "market_intel" for s in db.get_setting("trend_seeds"))


def test_competitor_moves_become_signals(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(mi.config, "secret", lambda k: "k" if k == "ETSY_API_KEY" else None)
    comp = mi.add_competitor(db, "Rival Stickers", "etsy", "12345")
    page = {"count": 40, "results": [{"title": "Retro sunset sticker pack", "num_favorers": 100,
                                      "price": {"amount": 500, "divisor": 100}}]}
    mi.snapshot_competitor(db, comp, fetch=lambda url, h=None: page)
    db.x("UPDATE competitor_snaps SET ts=?", (time.time() - 8 * DAY,))
    page2 = {"count": 46, "results": [{"title": "Retro sunset sticker pack", "num_favorers": 180,
                                       "price": {"amount": 400, "divisor": 100}}]}
    mi.snapshot_competitor(db, comp, fetch=lambda url, h=None: page2)
    moves = mi.competitor_moves(db, comp)
    assert any("price cut" in m for m in moves) and any("new listings" in m for m in moves)
    assert db.one("SELECT COUNT(*) c FROM intel_obs WHERE source='competitor'")["c"] >= 1


def test_real_sales_grade_the_sources(tmp_path):
    db = _db(tmp_path)
    now = time.time()
    old = now - 60 * DAY
    for src in ("pinterest_keywords", "web_trends"):
        mi.record(db, "axolotl plush", src, 2.0, ts=old)
    db.x("UPDATE intel_topics SET opportunity=0.6")
    pid = db.insert("products", name="Axolotl Plush Coloring Book", avenue="kdp_books", niche="axolotl", created=old + DAY,
                    status="live")
    db.book(pid, "revenue", 20.0, 0)
    before = mi.reliability(db)["pinterest_keywords"]
    assert mi.learn(db, now=now) == 1
    assert mi.reliability(db)["pinterest_keywords"] > before


def test_full_run_with_pinterest_and_youtube(tmp_path):
    db = _db(tmp_path)

    def execute(slug, args):
        if slug == "PINTEREST_GET_KEYWORD_TRENDS":
            return True, {"trends": [{"keyword": "cottagecore picnic", "pct_growth_wow": 120}]}
        if slug == "PINTEREST_GET_PRODUCT_TRENDS":
            return True, {"items": [{"category_name": "picnic baskets", "pct_growth_mom": 60}]}
        if slug == "YOUTUBE_SEARCH_YOU_TUBE":
            return True, {"items": [{"id": {"videoId": str(i)}} for i in range(12)]}
        return False, "no"
    out = mi.run(db, execute=execute, gather=lambda: [{"term": "cottagecore picnic", "strength": 0.6, "source": "x"}],
                 ask=lambda p: None)
    assert out["collected"]["pinterest"] >= 2 and out["top"]
    assert mi.brief(db)[0]["counter_products"]                  # rule-based counters when the LLM is down
