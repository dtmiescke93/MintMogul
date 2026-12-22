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
    assert len(pins) == 3 and pins[0]["payload"]["args"]["board_id"] == toplists.BOARDS["Gift Ideas"]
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


def test_comment_number_gets_that_picks_link_once(db, monkeypatch):
    from midas import engagement
    sc.set_live(db, "facebook", True)
    sc.set_live(db, "instagram", True)
    db.set_setting("facebook_page_id", "PAGE")
    lst = {"id": 1, "ts": __import__("time").time(), "title": "Top 10 Air Fryers", "fb_post_id": "PAGE_1", "ig_media_id": "IG1",
           "items": [{"name": f"Fryer {i}", "price": 50, "image": "x", "url": f"https://www.ebay.com/itm/{i}?campid=1",
                      "source": "eBay"} for i in range(1, 11)]}
    db.set_setting("_toplists", [lst])
    sent = []

    def ex(slug, args):
        if slug == "FACEBOOK_GET_COMMENTS":
            return True, {"data": [{"id": "c1", "message": "3!", "from": {"id": "u1"}},
                                   {"id": "c2", "message": "love these", "from": {"id": "u2"}},
                                   {"id": "c3", "message": "link?", "from": {"id": "u3"}},
                                   {"id": "c4", "message": "#5", "from": {"id": "PAGE"}}]}
        if slug == "INSTAGRAM_GET_IG_MEDIA_COMMENTS":
            return True, {"data": [{"id": "i1", "text": "number 7 please", "username": "amy"}]}
        sent.append((slug, args))
        return True, {}
    assert engagement.tick(db, execute=ex)["replied"] == 3
    msgs = {a.get("object_id") or a.get("ig_comment_id"): a["message"] for _, a in sent}
    assert "Fryer 3" in msgs["c1"] and "itm/3" in msgs["c1"] and "Fryer 1" in msgs["c3"] and "itm/7" in msgs["i1"]
    assert "c2" not in msgs and "c4" not in msgs                       # chatter and our own comments are left alone
    sent.clear()
    assert engagement.tick(db, execute=ex)["replied"] == 0             # never answers the same comment twice
    assert engagement._pick("$25 is a great price", 10) == 0 and engagement._pick("2", 10) == 2


def test_no_replies_while_platform_is_off(db):
    from midas import engagement
    db.set_setting("_toplists", [{"id": 1, "ts": __import__("time").time(), "fb_post_id": "P_1", "items": []}])
    calls = []
    engagement.tick(db, execute=lambda s, a: calls.append(s) or (True, {}))
    assert calls == []


def test_owner_amazon_picks_lead_the_list_with_amazons_rules(db):
    from midas import commission_lane
    commission_lane.add(db, {"title": "Soundcore Wireless Earbuds", "owner_pick": True,
                             "url": "https://www.amazon.com/dp/B0TEST0001?tag=northvalesupp-20"}, "amazon_associates")
    commission_lane.add(db, {"title": "Cast Iron Skillet", "owner_pick": True,
                             "url": "https://www.amazon.com/dp/B0TEST0002?tag=northvalesupp-20"}, "amazon_associates")
    picks = topsources.amazon_picks(db, "wireless earbuds")
    assert [p["title"] for p in picks] == ["Soundcore Wireless Earbuds"] and picks[0]["price"] is None
    topic = {"title": "Top 10 Wireless Earbuds Under $50", "query": "wireless earbuds", "max_price": 50, "board": "Gift Ideas"}
    r = toplists.build(db, topic, find=lambda q, n, lo, hi: ([item(i) for i in range(10)], []), picks=picks,
                       ask=lambda p: {"intro": "Ten worth it.", "names": [f"Brand{i} Earbuds" for i in range(10)]})
    assert r["ok"] and r["list"]["items"][0]["source"] == "Amazon" and len(r["list"]["items"]) == 10
    drafts = db.get_setting("social_drafts")
    fb = next(d for d in drafts if d["platform"] == "facebook")["payload"]["args"]
    assert "As an Amazon Associate I earn from qualifying purchases." in fb["message"]
    assert "1. Brand0 Earbuds: https://www.amazon.com/dp/B0TEST0001?tag=northvalesupp-20" in fb["message"]  # no price
    assert fb["url"].startswith("https://i.ebayimg.com")                     # photo comes from an API item
    pins = [d for d in drafts if d["platform"] == "pinterest"]
    assert len(pins) == 3 and all("amazon" not in p["payload"]["args"]["link"] for p in pins)
    ig = next(d for d in drafts if d["platform"] == "instagram")["payload"]["args"]["caption"]
    assert "Amazon Associate" in ig
    assert topsources.amazon_picks(db, "wireless earbuds") == []             # not repeated for a few days


def test_owner_amazon_link_passes_without_api_data_but_fakes_still_blocked(db):
    from midas import commission_lane
    assert commission_lane.evaluate(db, {"title": "Bamboo Cutting Board Set", "owner_pick": True})[0]
    ok, why, _ = commission_lane.evaluate(db, {"title": "AAA replica designer bag", "owner_pick": True})
    assert not ok and why


def test_owner_go_switches_posting_on_once(db):
    toplists._owner_go(db)
    assert all(sc.live(db, p) for p in ("facebook", "instagram", "pinterest"))
    sc.set_live(db, "pinterest", False)                 # the owner turns one off later: it stays off
    toplists._owner_go(db)
    assert not sc.live(db, "pinterest") and sc.live(db, "facebook")
