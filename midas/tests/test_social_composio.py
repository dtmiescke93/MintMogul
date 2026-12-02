from midas import social_composio as sc
from midas.db import DB


def _setup(tmp_path, monkeypatch, calls, fail=None):
    db = DB(tmp_path / "s.db", quiet=True)
    pid = db.insert("products", name="Dino coloring book", avenue="kdp_books", niche="kids coloring", status="live")
    monkeypatch.setattr(sc.config, "secret", lambda k: "ck_test" if k == "COMPOSIO_CONNECT_KEY" else None)
    monkeypatch.setattr(sc, "_media", lambda db, pid, cid=None: ("https://x.test/pub/t/mockup_1.png", "https://x.test/pub/t/a.mp4"))

    def fake(slug, args, opener=None):
        calls.append((slug, args))
        if fail and fail in slug:
            return False, "No active connection for toolkit"
        return True, {"FACEBOOK_LIST_MANAGED_PAGES": {"data": [{"id": "99", "name": "Northvale Supply Co."}]},
                      "INSTAGRAM_GET_USER_INFO": {"id": "17841"},
                      "INSTAGRAM_POST_IG_USER_MEDIA": {"id": "c1"}}.get(slug, {"id": "p1"})
    from midas import gmail_composio
    monkeypatch.setattr(gmail_composio, "execute", fake)
    return db, {"id": 1, "product_id": pid, "title": "Dinosaur Coloring Book", "body": "50 big pages"}


def test_everything_off_by_default_keeps_drafts(tmp_path, monkeypatch):
    calls = []
    db, c = _setup(tmp_path, monkeypatch, calls)
    assert sc.cross_post(db, c, "https://shop.test/p/1") == {}
    assert calls == []                                               # nothing posted while off
    assert {d["platform"] for d in db.get_setting("social_drafts")} == set(sc.PLATFORMS)


def test_live_posts_each_platform_and_respects_caps(tmp_path, monkeypatch):
    calls = []
    db, c = _setup(tmp_path, monkeypatch, calls)
    for p in sc.PLATFORMS:
        sc.set_live(db, p, True)
    out = sc.cross_post(db, c, "https://shop.test/p/1")
    assert set(out) == set(sc.PLATFORMS)
    slugs = [s for s, _ in calls]
    assert "FACEBOOK_CREATE_PHOTO_POST" in slugs and "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH" in slugs
    ig = next(a for s, a in calls if s == "INSTAGRAM_POST_IG_USER_MEDIA")
    assert ig["image_url"].endswith(".jpg") and "link in bio" in ig["caption"]
    tk = next(a for s, a in calls if s == "TIKTOK_PUBLISH_VIDEO")
    assert tk["privacy_level"] == "SELF_ONLY"                       # private until TikTok audits the app
    tw = next(a for s, a in calls if s == "TWITTER_CREATION_OF_A_POST")
    assert len(tw["text"]) <= 280
    for _ in range(10):
        sc.cross_post(db, c, "")
    assert sc.status(db)["facebook"]["posted_today"] == sc.DAILY_CAP["facebook"]


def test_not_connected_pauses_instead_of_failing(tmp_path, monkeypatch):
    calls = []
    db, c = _setup(tmp_path, monkeypatch, calls, fail="TWITTER")
    sc.set_live(db, "x", True)
    assert sc.cross_post(db, c, "") == {}
    assert sc.status(db)["x"]["paused_until"] > 0
    n = len(calls)
    sc.cross_post(db, c, "")
    assert len(calls) == n                                           # paused: doesn't keep hammering
