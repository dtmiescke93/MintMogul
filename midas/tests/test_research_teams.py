import pytest
import json

from midas import demand_feeds as df
from midas import research_teams as rt
from midas import restock
from midas.db import DB


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "LESSONS", tmp_path / "knowledge" / "research.jsonl")
    monkeypatch.setattr(rt, "_browser", lambda: (_ for _ in ()).throw(RuntimeError("offline in tests")))
    monkeypatch.setattr(rt, "google", lambda q, n=10, fetch=None: [])
    monkeypatch.setattr(rt, "bing", lambda q, n=10, fetch=None: [])
    monkeypatch.setattr(rt, "PAUSE", 0)
    monkeypatch.setattr(df, "_get", lambda url, fetch=None: (fetch or (lambda u: (_ for _ in ()).throw(
        RuntimeError("offline"))))(url))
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
    assert r["niches"] == 2 and r["articles"] == 2                     # any page is read
    m = db.q("SELECT data FROM research WHERE channel='ebay'")
    data = json.loads(m[0]["data"])
    assert data["market"][0]["sellers"][0] == "bigseller"
    lesson = json.loads(rt.LESSONS.read_text().splitlines()[-1])
    assert lesson["id"] == "research-ebay" and "ship from US distributors" in lesson["tool"]["steps"][0]
    assert {"shower", "chair"} <= rt.keywords(db)
    assert db.one("SELECT COUNT(*) c FROM intel_obs WHERE source LIKE 'research:ebay%'")["c"] >= 2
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


def test_reads_any_page_official_seller_pages_first():
    def s(q, domains=None):
        return [{"url": "https://www.walmart.com/ip/123", "title": "shop", "content": "x"},
                {"url": "https://www.amazon.com/Some-Thing/dp/B0X", "title": "shop", "content": "x"},
                {"url": "https://www.walmart.com/shop/best-sellers", "title": "shop", "content": "x"},
                {"url": "https://randomblog.example/post", "title": "blog", "content": "x"},
                {"url": "https://www.marketplacepulse.com/articles/a", "title": "data", "content": "x"},
                {"url": "https://marketplacelearn.walmart.com/guides/x", "title": "official", "content": "x"}]
    urls = [p["url"] for p in rt.web("walmart", search=s, extract=lambda u, q="": {})]
    assert urls[0].startswith("https://marketplacelearn.walmart.com") and any("marketplacepulse" in u for u in urls[:3])
    assert any("/ip/" in u for u in urls) and any("best-sellers" in u for u in urls)


def test_runs_at_midnight_6_noon_6_central_once_per_slot(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    noon_ct = 1796839200          # 2026-12-09 12:00 CST
    assert rt.due(db, noon_ct + 60) and not rt.due(db, noon_ct + 3 * 3600)    # once in the noon slot
    assert rt.due(db, noon_ct + 6 * 3600 + 5)                                  # 6 pm slot
    assert not rt.due(db, noon_ct + 11 * 3600) and rt.due(db, noon_ct + 12 * 3600 + 1)   # then midnight


def _pages(q, domains=None):
    return [{"url": f"https://news.example/{abs(hash(q)) % 999}-{i}", "title": f"Shower chair sales soar {i}",
             "content": "shower chair with arms is a top seller"} for i in range(3)]


def test_deep_read_budget_evidence_trends(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    read = []

    def extract(urls, query=""):
        read.extend(urls)
        return {u: "Full article: the shower chair with arms keeps selling out; resistance bands too." for u in urls}

    rep = {"winning_products": ["shower chair with arms", "glow in the dark yo-yo"], "top_sellers": [],
           "tactics": [], "weaknesses": [], "edge": []}
    r = rt.run_site(db, "ebay", ebay=fake_ebay, search=_pages, extract=extract, ask=lambda p: rep)
    assert read and all(len(read) <= 6 for _ in [0])                      # best pages read in full
    proven = {x["product"]: x for x in r["proven"]}
    assert proven["shower chair with arms"]["confidence"] == "high"
    assert proven["glow in the dark yo-yo"]["confidence"] == "low"        # nothing backs it
    assert {t["state"] for t in r["trends"]} == {"new"}
    r2 = rt.run_site(db, "ebay", ebay=fake_ebay, search=_pages, extract=extract, ask=lambda p: rep)
    assert any(t["state"] == "steady" for t in r2["trends"])
    assert [x["product"] for x in r["proven"] if x["popular"]] == ["shower chair with arms"]   # only popular counts
    assert rt.popular("Padded Shower Chair with Arms", db) and not rt.popular("Glow Yo-Yo", db)


def test_free_first_and_never_paid_without_budget(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)

    class FreeWeb:
        def search_all(self, q, n):
            return [{"title": "Best selling shower chairs", "url": "https://free.example/a", "snippet": "best seller"}], {}

        def scan(self, urls, chars=4000):
            return {u: "Full free text about shower chairs selling out. " * 20 for u in urls}
    monkeypatch.setattr(rt, "_browser", lambda: FreeWeb())

    def paid(*a, **k):
        raise AssertionError("paid search used without a budget")
    monkeypatch.setattr(rt, "_tavily", paid)
    monkeypatch.setattr(rt, "_extract", paid)
    pages = rt.web("ebay", db=db)
    assert pages and pages[0]["deep"]                                     # found and read in full, for free

    class NoWeb(FreeWeb):
        def search_all(self, q, n):
            return [], {}
    monkeypatch.setattr(rt, "_browser", lambda: NoWeb())
    assert all(p.get("returning") for p in rt.web("ebay", db=db))        # free search empty + $0 budget: no paid call
                                                                           # (only the free resource pages are read)


def test_council_moves_become_the_edge(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)

    def cask(provider, system, prompt, temp):
        if "Score each candidate" in prompt:
            return {"scores": [{"i": 0, "total": 9}, {"i": 1, "total": 3}]}
        if "ruthless critic" in prompt:
            return {"verdicts": [{"i": 0, "decision": "keep"}]}
        return {"moves": [{"move": "List shower chairs with 2-day shipping", "why": "top sellers ship slow",
                           "how": "ask Essential Pet for feed"}, {"move": "Buy fake reviews", "why": "", "how": ""}]}
    rep = {"winning_products": ["shower chair"], "top_sellers": [], "tactics": [], "weaknesses": ["slow shipping"],
           "edge": []}
    r = rt.run_site(db, "ebay", ebay=fake_ebay, search=_pages, extract=lambda u, q="": {}, ask=lambda p: rep,
                    council_ask=cask)
    assert r["council_moves"][0]["move"].startswith("List shower chairs") and r["edge"][0].startswith("List shower")


def test_cross_store_winners_grow_the_focus(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    sites = [{"channel": c, "proven": [{"product": "Shower Chair with Arms", "evidence": 3}], "trends": []}
             for c in ("walmart", "ebay")] + [{"channel": "etsy", "proven": [{"product": "Knit scarf", "evidence": 2}],
                                              "trends": [{"product": "knit scarf", "state": "rising", "evidence": 2}]}]
    cross = rt.synthesize(db, sites)
    assert cross[0]["sites"] == ["ebay", "walmart"]
    f = rt.focus(db)
    assert "shower chair with arms" in f and "knit scarf" in f and len(f) <= rt.MAX_FOCUS
    assert "shower" in rt.keywords(db)
    assert any(json.loads(x)["id"] == "research-cross-store" for x in rt.LESSONS.read_text().splitlines())
    db.set_setting("research_focus_grow", "off")
    db.set_setting("research_focus_auto", [])
    rt.synthesize(db, sites)
    assert "shower chair with arms" not in rt.focus(db)


GOOGLE_HTML = ('<div><a href="/url?q=https://www.marketplacepulse.com/a&amp;sa=U"><div>Walmart best sellers 2026</div></a>'
               '<div>Top selling items this week</div></div><a href="/url?q=https://maps.google.com/x&sa=U">map</a>'
               '<a href="/url?q=https://shop.example/b&sa=U"><div>Shower chairs sell out</div></a>')
BING_HTML = ('<ol><li class="b_algo"><h2><a href="https://news.example/c" h="x">Resistance bands boom</a></h2>'
             '<p>Sales doubled</p></li><li class="b_algo"><h2><a href="https://shop.example/b">Dup</a></h2></li></ol>')


def test_top_search_pages_google_and_bing_merged_in_rank_order():
    g = rt.google("q", fetch=lambda u, h: GOOGLE_HTML)
    b = rt.bing("q", fetch=lambda u, h: BING_HTML)
    assert [x["url"] for x in g] == ["https://www.marketplacepulse.com/a", "https://shop.example/b"]
    assert b[0]["title"] == "Resistance bands boom" and b[0]["content"] == "Sales doubled"
    merged = rt._search("q", engines=(lambda q: g, lambda q: b))
    assert [x["url"] for x in merged] == ["https://www.marketplacepulse.com/a", "https://news.example/c",
                                         "https://shop.example/b"]
    assert rt.google("q", fetch=lambda u, h: "<html>Our systems have detected unusual traffic</html>") == []


AMZ = ('<div id="gridItemRoot"><div data-asin="B0ABCDEF12"><img alt="Adjustable Dumbbell Set 25 lb" src="x"></div></div>'
       '<div id="gridItemRoot"><div data-asin="B0ABCDEF13"><img alt="Grab Bar for Bathroom Shower" src="y"></div></div>')
WAL = ('<script id="__NEXT_DATA__" type="application/json">' + json.dumps({"props": {"items": [
    {"usItemId": "1", "name": "Shower Chair with Arms", "numberOfReviews": 3100, "averageRating": 4.6,
     "availabilityStatusV2": {"value": "OUT_OF_STOCK"}, "sellerName": "VIVE", "price": 39.99},
    {"usItemId": "2", "name": "Bath Mat", "numberOfReviews": 40, "averageRating": 4.1,
     "availabilityStatusV2": {"value": "IN_STOCK"}, "sellerName": "Walmart.com", "price": 9.99}]}}) + "</script>")
EBAY = ('<ul><li class="s-item s-item__pl-on-bottom"><div class="s-item__title"><span role="heading">Resistance '
        'Bands Set 5 pack</span></div><span class="s-item__quantitySold">1,204 sold</span></li></ul>')


def test_store_lists_parse_and_blocks_return_nothing():
    a = df.amazon_list("movers-and-shakers", "sporting-goods", fetch=lambda u: AMZ)
    assert [x["signal"] for x in a] == ["mover", "mover"] and a[0]["title"] == "Adjustable Dumbbell Set 25 lb"
    w = df.walmart_page("https://www.walmart.com/search?q=x", "instock", fetch=lambda u: WAL, niche="shower chair")
    assert w[0]["out_of_stock"] and w[0]["reviews"] == 3100 and w[0]["seller"] == "VIVE" and w[1]["signal"] == "instock"
    assert df.restock_leads(w)[0]["title"] == "Shower Chair with Arms"       # empty shelf + proven demand
    e = df.ebay(["resistance bands"], fetch=lambda u: EBAY)
    assert e[0]["sold"] == 1204
    assert df.amazon_list("bestsellers", "kitchen", fetch=lambda u: "<html>Robot Check: enter the captcha</html>") == []


def test_store_lists_feed_demand_leads_and_walmart_market(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    lists = df.walmart_page("u", "instock", fetch=lambda u: WAL, niche="shower chair") + [
        {"title": "Shower Chair with Arms and Back", "store": "amazon", "signal": "bestseller", "url": "a"}]
    rep = {"winning_products": ["shower chair with arms"], "top_sellers": [], "tactics": [], "weaknesses": [],
           "edge": []}
    r = rt.run_site(db, "walmart", search=lambda q, domains=None: [], feeds=lambda ch: lists, ask=lambda p: rep,
                    extract=lambda u, q="": {})
    assert r["niches"] == 1                                    # Walmart market from its own pages (no walmart.io)
    x = r["proven"][0]
    assert x["on_lists"] >= 2 and x["popular"]                  # best-seller list + empty shelf with reviews
    assert db.get_setting("restock_leads")[0]["reviews"] == 3100
    assert rt.popular("VIVE Shower Chair with Arms, Padded", db)


def test_sites_that_block_bots_are_never_scanned(monkeypatch):
    from hq import robots
    robots.BLOCKED.clear()
    calls = []

    def fetch(u):
        calls.append(u)
        return "<html>Robot Check captcha</html>" if "amazon" in u else EBAY
    assert df.amazon(fetch=fetch, cats=["kitchen", "tools"]) == [] and len(calls) == 1   # blocked once
    assert "www.amazon.com" in robots.BLOCKED
    assert df.ebay(["bands"], fetch=fetch)[0]["sold"] == 1204                           # eBay still read
    assert df.amazon(fetch=fetch, cats=["kitchen"]) == [] and len(calls) == 2             # Amazon never again
    robots.BLOCKED.clear()


def test_robots_txt_decides_what_may_be_read():
    import urllib.robotparser as rp
    from hq import robots
    robots.BLOCKED.clear()
    robots._cache.clear()

    def load(scheme, h):
        p = rp.RobotFileParser()
        p.parse(["User-agent: *", "Disallow: /search", "Allow: /"])
        return p
    assert robots.allowed("https://shop.example/best-sellers", load=load)
    assert not robots.allowed("https://shop.example/search?q=x", load=load)           # disallowed for bots
    assert not robots.allowed("https://down.example/x", load=lambda s, h: None)        # robots.txt unreachable: skip
    robots.block("https://shop.example/a")
    assert not robots.allowed("https://shop.example/best-sellers", load=load)          # blocked: never again
    robots.BLOCKED.clear()
    robots._cache.clear()


def test_every_category_is_an_option_and_rotates(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    assert len(rt.categories(db)) == len(df.CATEGORIES)                                  # default: every category
    first, second = rt.category_slice(db), rt.category_slice(db)
    assert len(first) == rt.PER_RUN and not set(first) & set(second)
    db.set_setting("research_categories", ["pet-supplies", "kitchen"])
    assert set(rt.category_slice(db)) == {"pet-supplies", "kitchen"}
    assert any(c["slug"] == "pet-supplies" and c["on"] for c in rt.brief(db)["categories"])


def test_scan_before_the_scan_finds_every_site_that_allows_bots(tmp_path, monkeypatch):
    import urllib.robotparser as rp
    from hq import robots
    db = _db(tmp_path, monkeypatch)
    robots.BLOCKED.clear()
    robots._cache.clear()

    def load(scheme, h):
        p = rp.RobotFileParser()
        p.parse(["User-agent: *", "Disallow: /search" if h in ("www.google.com", "www.etsy.com") else "Allow: /"])
        return p
    m = rt.scan_check(db, load=load)
    assert set(m) == set(df.SOURCES) and m["google"]["ok"] is False and m["etsy_search"]["ok"] is False
    assert m["amazon_lists"]["ok"] and m["rss_dealnews"]["ok"]                           # every allowed one is kept
    assert db.get_setting("scan_map")["sources"]["google"]["why"] == "robots.txt says no bots"
    assert df.collect("etsy", ["mug"], fetch=lambda u: pytest.fail("etsy says no bots"), scan_map=m) == []
    robots.BLOCKED.clear()
    robots._cache.clear()


def test_useful_sites_it_finds_are_kept_and_read_again(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    pages = [{"title": "Top air fryers selling now", "url": "https://blog.example/air-fryers", "text": "air fryer"},
             {"title": "Celebrity gossip", "url": "https://gossip.example/x", "text": "nothing useful"}]
    proven = [{"product": "air fryer", "popular": True}, {"product": "rare widget", "popular": False}]
    src = rt.credit_sources(db, "walmart", pages, proven)
    assert list(src) == ["https://blog.example/air-fryers"]                             # only pages that helped
    rt.credit_sources(db, "walmart", pages, proven)
    assert rt.discovered(db, "walmart")[0]["hits"] == 2
    got = rt.web("walmart", search=lambda q, domains=None: [], db=db,
                 extract=lambda urls, q: {u: "air fryer " * 50 for u in urls})
    assert any(p["url"] == "https://blog.example/air-fryers" and p.get("deep") for p in got)  # read again


def test_every_search_option_is_used_and_merged(tmp_path, monkeypatch):
    from hq import browser
    db = _db(tmp_path, monkeypatch)
    monkeypatch.setattr(browser, "_keyed", lambda q, n: {"brave": [{"title": "b", "url": "https://b.example/1"}],
                                                          "serper": [{"title": "s", "url": "https://s.example/1"}]})
    monkeypatch.setattr(browser, "ENGINES", {"duckduckgo": lambda q, n: [{"title": "d", "url": "https://d.example/1"}],
                                             "mojeek": lambda q, n: [{"title": "m", "url": "https://m.example/1"}]})
    monkeypatch.setattr(rt, "_browser", lambda: browser)
    monkeypatch.setattr(rt, "google", lambda q: [{"title": "g", "url": "https://g.example/1"}])
    monkeypatch.setattr(rt, "bing", lambda q: [])
    monkeypatch.setattr(rt, "PAUSE", 0)
    got = {r["url"] for r in rt._search("best sellers", db=db)}
    assert got == {"https://g.example/1", "https://b.example/1", "https://s.example/1", "https://d.example/1",
                   "https://m.example/1"}                                                 # none skipped
    assert db.get_setting("search_engine_counts")["mojeek"] == 1


def test_searchpool_asks_every_provider(monkeypatch, tmp_path):
    from hq import searchpool
    monkeypatch.setenv("SEARCHPOOL_DIR", str(tmp_path))
    monkeypatch.setattr(searchpool, "configured", lambda: ["brave", "exa"])
    out = searchpool.search_every("q", 3, fn={"brave": lambda q, n: [{"url": "https://x/1"}],
                                              "exa": lambda q, n: [{"url": "https://y/1"}]})
    assert set(out) == {"brave", "exa"} and out["exa"][0]["engine"] == "exa"


def test_notable_sources_are_read_every_run_and_count_double():
    assert rt._notable("https://www.marketplacepulse.com/articles/x") and not rt._notable("https://blog.example/x")
    rep = {"winning_products": ["mini air fryer"]}
    pages = [{"title": "mini air fryer", "url": "https://www.marketplacepulse.com/a", "text": ""},
             {"title": "mini air fryer", "url": "https://blog.example/a", "text": ""}]
    assert rt.evidence(rep, [], pages)[0]["evidence"] == 3
    assert len(df.NOTABLE) >= 10 and all(k in df.SOURCES for k in ("notable_marketplacepulse", "notable_explodingtopics"))
