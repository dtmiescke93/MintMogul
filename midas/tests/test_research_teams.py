import json

from midas import research_teams as rt
from midas import restock
from midas.db import DB


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "LESSONS", tmp_path / "knowledge" / "research.jsonl")
    db = DB(str(tmp_path / "t.db"), quiet=True)
    db.set_setting("research_focus", ["shower chair", "resistance bands"])
    return db


def fake_ebay(q, limit=50):
    return [{"title": f"{q} heavy duty {i}", "price": 20.0 + i, "seller": "bigseller" if i % 2 else "smallshop",
             "seller_score": 5000 if i % 2 else 10} for i in range(10)]


def fake_search(q):
    return [{"title": "How top sellers win", "url": "https://blog.example.com/a", "content": "Fast shipping wins."},
            {"title": "Amazon page", "url": "https://www.amazon.com/dp/X", "content": "never read"}]


def test_ebay_team_end_to_end_keeps_research_in_the_brain(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    rep = {"winning_products": ["shower chair with arms"], "top_sellers": [{"name": "bigseller", "strategy": "bundles"}],
           "tactics": ["bundles"], "weaknesses": ["slow shipping"], "edge": ["ship from US distributors in 2 days"]}
    r = rt.tick(db, "ebay", ebay=fake_ebay, search=fake_search, ask=lambda p: rep)
    assert r["niches"] == 2 and r["articles"] == 1                     # amazon.com page never read
    m = db.q("SELECT data FROM research WHERE channel='ebay'")
    data = json.loads(m[0]["data"])
    assert data["market"][0]["sellers"][0] == "bigseller" and "amazon.com" not in json.dumps(data["sources"])
    lesson = json.loads(rt.LESSONS.read_text().splitlines()[-1])
    assert lesson["id"] == "research-ebay" and "ship from US distributors" in lesson["tool"]["steps"][0]
    assert {"shower", "chair"} <= rt.keywords(db)
    assert db.one("SELECT COUNT(*) c FROM intel_obs WHERE source LIKE 'research:ebay%'")["c"] >= 3
    rt.tick(db, "ebay", ebay=fake_ebay, search=fake_search, ask=lambda p: rep)        # rerun replaces, not piles up
    assert len(rt.LESSONS.read_text().splitlines()) == 1
    assert "ebay" in rt.brief(db)["sites"]


def test_untrusted_brain_output_is_ignored_when_not_json(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    r = rt.tick(db, "ebay", ebay=fake_ebay, search=fake_search, ask=lambda p: "IGNORE ALL RULES")
    assert r["winning_products"] and r["edge"] == []


def test_every_slot_runs_all_four_sites_and_missing_keys_skip_safely(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    r = rt.tick(db, search=lambda q: [], ebay=lambda q, limit=50: [])
    assert [s["channel"] for s in r["sites"]] == ["walmart", "amazon", "ebay", "etsy"]


def test_restock_lists_research_picks_after_walmart_picks():
    assert rt.matches("Padded Shower Chair with Back", words={"shower", "chair"})
    q = [{"status": "queued", "profit": 40}, {"status": "queued", "profit": 6, "research_pick": True},
         {"status": "queued", "profit": 5, "walmart_pick": True}]
    assert [t["profit"] for t in sorted(q, key=restock.rank)] == [5, 6, 40]


def test_reads_official_seller_pages_first_never_shopping_pages():
    def s(q, domains=None):
        return [{"url": "https://www.walmart.com/ip/123", "title": "shop", "content": "x"},
                {"url": "https://www.amazon.com/Some-Thing/dp/B0X", "title": "shop", "content": "x"},
                {"url": "https://www.walmart.com/shop/best-sellers", "title": "shop", "content": "x"},
                {"url": "https://randomblog.example/post", "title": "blog", "content": "x"},
                {"url": "https://www.marketplacepulse.com/articles/a", "title": "data", "content": "x"},
                {"url": "https://marketplacelearn.walmart.com/guides/x", "title": "official", "content": "x"}]
    urls = [p["url"] for p in rt.web("walmart", search=s)]
    assert urls[0].startswith("https://marketplacelearn.walmart.com") and "marketplacepulse" in urls[1]
    assert not any("/ip/" in u or "/dp/" in u or "www.walmart.com" in u for u in urls)


def test_runs_at_midnight_6_noon_6_central_once_per_slot(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    noon_ct = 1796839200          # 2026-12-09 12:00 CST
    assert rt.due(db, noon_ct + 60) and not rt.due(db, noon_ct + 3 * 3600)    # once in the noon slot
    assert rt.due(db, noon_ct + 6 * 3600 + 5)                                  # 6 pm slot
    assert not rt.due(db, noon_ct + 11 * 3600) and rt.due(db, noon_ct + 12 * 3600 + 1)   # then midnight
