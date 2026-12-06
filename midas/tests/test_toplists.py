"""Top 10 lists: only good items make the list, every link is the owner's affiliate link, each platform gets its own
post shape, and nothing is posted until the owner switches a platform on."""
import pytest

from midas import social_composio as sc, toplists, topsources
from midas.db import DB


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from midas import config
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "s.json")
    for k in ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_CAMPAIGN_ID", "COMPOSIO_CONNECT_KEY"):
        monkeypatch.delenv(k, raising=False)
    return DB(str(tmp_path / "t.db"), quiet=True)


def item(n, price=30.0, pct=99.6, score=20000, title=None):
    return {"source": "eBay", "id": f"v1|{n}", "title": title or f"Brand{n} Wireless Earbuds Model {n} Bluetooth 5.3",
            "price": price, "image": f"https://i.ebayimg.com/{n}.jpg", "url": f"https://www.ebay.com/itm/{n}?campid=5339",
            "seller_pct": pct, "seller_score": score}


def test_ebay_search_uses_official_api_with_campaign_and_us_new_filters(monkeypatch):
    monkeypatch.setenv("EBAY_CAMPAIGN_ID", "5339")
    seen = {}

    def get(url, headers):
        seen["url"], seen["h"] = url, headers
        return {"itemSummaries": [{"itemId": "1", "title": "Earbuds", "price": {"value": "29.99"},
                                   "image": {"imageUrl": "https://i.ebayimg.com/a.jpg"},
                                   "itemAffiliateWebUrl": "https://www.ebay.com/itm/1?campid=5339",
                                   "seller": {"feedbackPercentage": "99.5", "feedbackScore": 12000}}]}
    r = topsources.ebay("wireless earbuds", 20, None, 50, get=get, token="t")
    assert r[0]["url"].endswith("campid=5339") and r[0]["price"] == 29.99
    assert "conditions%3A%7BNEW%7D" in seen["url"] and "itemLocationCountry%3AUS" in seen["url"]
    assert seen["h"]["X-EBAY-C-ENDUSERCTX"] == "affiliateCampaignId=5339"


def test_quality_bar_drops_weak_sellers_fakes_and_suspicious_prices():
    items = [item(i) for i in range(6)] + [item(7, pct=97), item(8, title="AirPods Pro replica 1:1"),
                                           item(9, price=5), item(10, score=800)]
    kept, dropped = topsources.quality(items)
    reasons = " ".join(w for _, w in dropped)
    assert len(kept) == 6
    assert "seller record" in reasons and "counterfeit" in reasons and "cheaper" in reasons and "electronics" in reasons


def test_build_makes_drafts_for_every_platform_and_posts_nothing(db):
    topic = {"title": "Top 10 Wireless Earbuds Under $50", "query": "wireless earbuds", "max_price": 50, "board": "Gift Ideas"}
    r = toplists.build(db, topic, find=lambda q, n, lo, hi: ([item(i) for i in range(10)], []),
                       ask=lambda p: {"intro": "Ten pairs worth the money.", "names": [f"Brand{i} Earbuds" for i in range(10)]})
    assert r["ok"] and len(r["list"]["items"]) == 10
    drafts = db.get_setting("social_drafts")
    pins = [d for d in drafts if d["platform"] == "pinterest"]
    assert len(pins) == 10 and pins[0]["payload"]["args"]["board_id"] == toplists.BOARDS["Gift Ideas"]
    assert "#affiliate" in pins[0]["payload"]["args"]["description"] and "campid" in pins[0]["payload"]["args"]["link"]
    fb = next(d for d in drafts if d["platform"] == "facebook")["payload"]["args"]["message"]
    assert "#ad" in fb and "1. Brand0 Earbuds" in fb and "campid=5339" in fb
    ig = next(d for d in drafts if d["platform"] == "instagram")["payload"]["args"]["caption"]
    assert "#ad" in ig and "http" not in ig                        # Instagram captions carry no links
    assert not any(sc.live(db, p) for p in ("pinterest", "facebook", "instagram"))


def test_too_few_good_items_means_no_list(db):
    r = toplists.build(db, {"title": "Top 10 X", "query": "x", "board": "Gift Ideas"},
                       find=lambda q, n, lo, hi: ([item(1), item(2)], [("bad", "fake")]))
    assert not r["ok"] and db.get_setting("_toplists") is None


def test_plan_falls_back_to_seasonal_and_filters_regulated(db):
    p = toplists.plan(db, ask=lambda q: {"topics": [{"title": "Top 10 Vapes", "query": "vape pen", "board": "Gift Ideas"}]})
    assert len(p["topics"]) >= 4 and all("vape" not in t["query"] for t in p["topics"])
    assert set(p["strategy"]) == {"pinterest", "facebook", "instagram"}


def test_tick_waits_for_a_product_source(db):
    assert "no product source" in toplists.tick(db)["skipped"]
