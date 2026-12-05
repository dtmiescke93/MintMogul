import json

from midas import bestsellers as bs, config, market_intel as mi, retail_ops
from midas.db import DB


def _db(tmp_path):
    db = DB(tmp_path / "b.db", quiet=True)
    mi.ensure(db)
    return db


def _keys(monkeypatch, **vals):
    monkeypatch.setattr(config, "secret", lambda k: vals.get(k, ""))


def test_feeds_cover_every_channel_midas_sells_on():
    channels = " ".join(f["channel"] for f in bs.FEEDS.values())
    for c in ("Walmart", "Amazon", "Etsy", "eBay", "TikTok", "Google Shopping", "Pinterest", "Redbubble", "Gumroad",
              "Facebook", "KDP", "Best Buy"):
        assert c in channels
    assert all(f["kind"] in ("api", "assist", "via market_intel") for f in bs.FEEDS.values())


def test_feeds_without_keys_say_not_set_up(tmp_path, monkeypatch):
    _keys(monkeypatch)
    from midas import connectors
    monkeypatch.setattr(connectors.get("walmart"), "configured", lambda: False)
    out = bs.collect(_db(tmp_path))
    assert set(out) == set(bs.API) and all(v == "not set up" for v in out.values())


def test_api_feeds_become_intel_observations(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _keys(monkeypatch, BESTBUY_API_KEY="k", MERCHANT_ID="1", ETSY_API_KEY="e", KEEPA_KEY="kp")
    from midas import connectors
    monkeypatch.setattr(connectors.get("walmart"), "configured", lambda: False)
    fetchers = {
        "bestbuy_trending": lambda kind: {"results": [{"names": {"title": "Wireless Earbuds"}, "prices": {"current": 49}}]},
        "google_shopping_best_sellers": lambda q: {"results": [{"bestSellersProductClusterView": {
            "title": "Stanley Quencher Tumbler", "relativeDemand": "VERY_HIGH", "relativeDemandChange": "RISER"}}]},
        "etsy_popular": lambda n: {"results": [{"title": "Custom Soccer Sticker Pack", "num_favorers": 900}]},
        "amazon_bestsellers": lambda kind, arg: ({"bestSellersList": {"asinList": ["B01"]}} if kind == "bestsellers"
                                                 else {"products": [{"asin": "B01", "title": "Dinosaur Coloring Book"}]}),
    }
    out = bs.collect(db, fetchers)
    assert out["bestbuy_trending"] == 2 and out["google_shopping_best_sellers"] == 1 and out["etsy_popular"] >= 1
    srcs = {r["source"] for r in db.q("SELECT DISTINCT source FROM intel_obs")}
    assert {"bestsellers:bestbuy_trending", "bestsellers:google_shopping_best_sellers"} <= srcs
    top = db.one("SELECT value FROM intel_obs WHERE term LIKE 'Stanley%'")
    assert top["value"] > 2.0                                    # very high demand and rising


def test_aliexpress_requests_are_signed(monkeypatch):
    sig = bs._ali_sign({"b": "2", "a": "1"}, "secret")
    assert len(sig) == 64 and sig == sig.upper()


def test_weekly_checklist_is_one_task_and_respects_joined_sites(tmp_path, monkeypatch):
    db = _db(tmp_path)
    tasks = []
    from midas import board
    monkeypatch.setattr(board.Board, "add_human_task", lambda self, kind, text: tasks.append(text))
    steps = bs.checklist(db)
    feeds = {s["feed"] for s in steps}
    assert "tiktok_top_products" in feeds and "ebay_product_research" not in feeds   # not on eBay yet
    bs.checklist(db)
    assert len(tasks) == 1
    db.set_setting("marketplaces_on", ["eBay"])
    assert "ebay_product_research" in {s["feed"] for s in bs.checklist(db, live=False)}


def test_owner_import_with_real_sold_numbers_feeds_candidates(tmp_path):
    db = _db(tmp_path)
    retail_ops.ensure(db) if hasattr(retail_ops, "ensure") else None

    def ask(prompt, text, image):
        return json.dumps({"items": [{"term": "Retro Soccer Jersey Sticker", "sold": 640, "price": 4.99},
                                     {"term": "Golf Divot Tool", "sold": 20}]})
    n = bs.import_results(db, "ebay_product_research", text="pasted", ask=ask)
    assert n == 2
    if db.one("SELECT name FROM sqlite_master WHERE name='retail_candidates'"):
        row = db.one("SELECT * FROM retail_candidates WHERE title LIKE 'Retro Soccer%'")
        assert row["sold_30d"] == 640 and row["marketplace"] == "eBay"


def test_import_without_ai_reads_one_product_per_line(tmp_path):
    db = _db(tmp_path)
    n = bs.import_results(db, "tiktok_top_products", text="Heatless curling rod\nMini waffle maker\n\nx",
                          ask=lambda p, t, i: "")
    assert n == 2
    assert bs.status(db)[0]["feed"] in bs.FEEDS
