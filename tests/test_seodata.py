"""hq.seodata answers DataForSEO-shaped requests from free sources (sources stubbed: no network in tests)."""
import base64
import json
import threading
import urllib.request

import pytest

from hq.seodata import core, endpoints, metrics, server, sources, volume

SERP = [{"title": f"Result {i}", "url": u, "snippet": "s", "engine": "google"} for i, u in enumerate([
    "https://www.etsy.com/market/soccer_stickers", "https://www.amazon.com/s?k=soccer+stickers",
    "https://www.stickermule.com/soccer", "https://soccerblog.example.com/best-stickers"])]


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "serp", lambda q, n=10, store=None: SERP[:n])
    monkeypatch.setattr(sources, "wiki_views", lambda q, store=None: ("Association football", 600000, [600000] * 12)
                        if q in ("soccer", "football") else (None, 0, []))
    monkeypatch.setattr(sources, "related_terms", lambda q, limit=40, store=None: [f"{q} stickers", f"{q} ball"])
    monkeypatch.setattr(sources, "brain_ideas", lambda q, limit=40: [f"custom {q} stickers", f"{q} gifts for kids"])
    monkeypatch.setattr(sources, "page_rank", lambda d, store=None: {x: 6.5 for x in d})
    monkeypatch.setattr(sources, "pagespeed", lambda url, mobile=False, store=None: {"categories": {"seo": {"score": 0.9}},
                                                                                    "requestedUrl": url})
    monkeypatch.setattr(sources, "ads_configured", lambda: False)
    monkeypatch.delenv("SEODATA_DAILY_USD_CAP", raising=False)
    return core.Store(tmp_path / "s.db")


def _ok(resp):
    assert resp["status_code"] == 20000 and resp["tasks"], resp
    t = resp["tasks"][0]
    assert t["status_code"] in (20000, 20100) and isinstance(t["path"], list) and t["cost"] == 0
    return t


def test_keyword_overview_has_dataforseo_fields_and_marks_estimates(store):
    t = _ok(endpoints.handle("POST", "/v3/dataforseo_labs/google/keyword_overview/live",
                             [{"keywords": ["soccer", "soccer sticker pack for kids"], "location_code": 2840,
                               "language_code": "en"}], store))
    items = t["result"][0]["items"]
    head, tail = items
    assert head["keyword_info"]["search_volume"] > tail["keyword_info"]["search_volume"] > 0
    assert len(head["keyword_info"]["monthly_searches"]) == 12
    assert tail["search_intent_info"]["main_intent"] == "transactional"
    assert head["keyword_info"]["volume_source"] == "estimate" and 0 <= head["keyword_properties"]["keyword_difficulty"] <= 100


def test_suggestions_contain_the_seed_and_return_seed_data(store):
    t = _ok(endpoints.handle("POST", "/v3/dataforseo_labs/google/keyword_suggestions/live",
                             [{"keyword": "soccer", "limit": 10, "include_seed_keyword": True}], store))
    r = t["result"][0]
    assert r["seed_keyword_data"]["keyword"] == "soccer"
    assert all("soccer" in i["keyword"] for i in r["items"]) and r["items"]


def test_serp_live_and_competitors_use_real_results(store):
    t = _ok(endpoints.handle("POST", "/v3/serp/google/organic/live/advanced", [{"keyword": "soccer stickers", "depth": 10}], store))
    items = t["result"][0]["items"]
    assert [i["rank_absolute"] for i in items] == [1, 2, 3, 4] and items[0]["domain"] == "etsy.com"
    comp = _ok(endpoints.handle("POST", "/v3/dataforseo_labs/google/serp_competitors/live",
                                [{"keywords": ["soccer stickers"], "limit": 5}], store))["result"][0]["items"]
    assert comp[0]["domain"] == "etsy.com" and comp[0]["avg_position"] == 1


def test_rank_tasks_post_then_get(store):
    post = endpoints.handle("POST", "/v3/serp/google/organic/task_post",
                            [{"keyword": "soccer stickers", "tag": "k1:desktop", "depth": 10}], store)
    task = post["tasks"][0]
    assert task["status_code"] == 20100 and task["data"]["tag"] == "k1:desktop"
    got = _ok(endpoints.handle("GET", f"/v3/serp/google/organic/task_get/advanced/{task['id']}", None, store))
    assert got["id"] == task["id"] and got["result"][0]["items"][0]["domain"] == "etsy.com"


def test_backlinks_summary_lighthouse_and_user_data(store):
    s = _ok(endpoints.handle("POST", "/v3/backlinks/summary/live", [{"target": "https://example.com/"}], store))["result"][0]
    assert s["target"] == "example.com" and s["rank"] == 650 and s["referring_domains"] > 0 and s["estimate"]
    lh = _ok(endpoints.handle("POST", "/v3/on_page/lighthouse/live/json", [{"url": "https://example.com"}], store))
    assert lh["result"][0]["categories"]["seo"]["score"] == 0.9
    u = _ok(endpoints.handle("GET", "/v3/appendix/user_data", None, store))
    assert u["result"][0]["money"]["balance"] > 0


def test_thin_endpoints_are_honest_and_paid_fallback_is_off_by_default(store, monkeypatch):
    called = []
    monkeypatch.setattr(sources, "_post", lambda *a, **k: called.append(a) or {})
    t = _ok(endpoints.handle("POST", "/v3/backlinks/referring_domains/live", [{"target": "example.com"}], store))
    assert t["result"][0]["total_count"] == 0 and called == []
    assert endpoints.handle("POST", "/v3/nope/live", [{}], store)["status_code"] == core.NOT_FOUND


def test_results_are_cached(store, monkeypatch):
    calls = []
    monkeypatch.setattr(sources, "serp", lambda q, n=10, store=None: calls.append(q) or SERP)
    for _ in range(3):
        endpoints.handle("POST", "/v3/serp/google/organic/live/advanced", [{"keyword": "mugs"}], store)
    assert calls == ["mugs"]


def test_prior_refits_from_google_evidence(store):
    f = {"wiki": 0, "words": 3, "commercial": 1}
    before = volume.estimate(store, "zz unseen phrase", f)["volume"]
    for i in range(20):
        volume.add_evidence(store, f"alpha{i} beta{i} gamma{i}", "planner_exact", 5000, 0.03, f)
    after = volume.estimate(store, "zz unseen phrase", f)["volume"]
    assert after > before * 5


def test_planner_range_bounds_the_estimate(store):
    f = {"wiki": 600000, "words": 1, "commercial": 0}
    free = volume.estimate(store, "soccer", f)
    volume.add_range(store, "soccer", 1000, 10000)
    bounded = volume.estimate(store, "soccer", f)
    assert free["volume"] > 10000 >= bounded["volume"] >= 1000 and "planner_range" in bounded["parts"]


def test_search_console_impressions_become_volume_evidence(store):
    assert volume.gsc_to_volume(900, 2.1) == (900, volume.SD["gsc_top"], "gsc")
    assert volume.gsc_to_volume(60, 15)[0] == 1000          # page 2 is seen on ~6% of searches
    assert volume.gsc_to_volume(500, 40) is None             # too deep to say anything
    n = volume.add_gsc_rows(store, [{"query": "Soccer Sticker Pack", "impressions": 280, "position": 1.4},
                                    {"query": "deep query", "impressions": 5, "position": 55}], days=28)
    assert n == 1
    e = volume.estimate(store, "soccer sticker pack", {"wiki": 0, "words": 3, "commercial": 1})
    assert e["source"] == "gsc" and 250 <= e["volume"] <= 350 and e["confidence"] > 0.7


def test_similar_keywords_lend_their_evidence(store):
    volume.add_evidence(store, "dinosaur coloring book", "planner_exact", 22000, 0.03)
    e = volume.estimate(store, "dinosaur coloring book for kids", {"wiki": 0, "words": 5, "commercial": 1})
    assert "neighbors" in e["parts"] and 2000 < e["volume"] < 22000


def test_keyword_planner_csv_import(store):
    text = ("Keyword Stats 2026-12-05\nAll locations\n"
            "Keyword\tCurrency\tAvg. monthly searches\tCompetition\n"
            "soccer stickers\tUSD\t1K – 10K\tHigh\nsoccer ball\tUSD\t74,000\tHigh\n")
    out = _ok(endpoints.handle("POST", "/v3/mintmogul/planner_import", [{"csv": text}], store))["result"][0]
    assert out == {"exact": 1, "ranges": 1}
    assert volume.estimate(store, "soccer ball", {"wiki": 0, "words": 2, "commercial": 0})["volume"] == 74000
    assert volume.parse_planner_volume("100K – 1M") == (100000, 1000000, False)


def test_limited_planner_numbers_are_treated_as_ranges(store):
    kd = metrics.keyword_data("soccer", store=store, exact={"search_volume": 100000, "limited": True,
                                                             "competition_index": 40, "cpc": 0.8})
    assert 100000 <= kd["keyword_info"]["search_volume"] <= 1000000
    assert kd["keyword_info"]["volume_low"] <= kd["keyword_info"]["search_volume"] <= kd["keyword_info"]["volume_high"]


def test_sync_pulls_search_console_into_the_engine(store, monkeypatch):
    monkeypatch.setattr(sources, "gsc_queries", lambda days=28, store=None: [
        {"query": "retro soccer stickers", "impressions": 120, "position": 3.0}])
    assert endpoints.sync(store) == {"search_console_rows": 1, "became_evidence": 1}


def test_http_server_requires_the_login(store, monkeypatch):
    monkeypatch.setenv("SEODATA_LOGIN", "me")
    monkeypatch.setenv("SEODATA_PASSWORD", "pw")
    server.Handler.store = store
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/v3/appendix/user_data"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url)
        assert e.value.code == 401
        req = urllib.request.Request(url, headers={"Authorization": "Basic " + base64.b64encode(b"me:pw").decode()})
        with urllib.request.urlopen(req) as r:
            assert json.loads(r.read())["status_code"] == 20000
    finally:
        srv.shutdown()
