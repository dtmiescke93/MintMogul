import json
import random
import time

from midas import amplifier, market_intel as mi
from midas.db import DB

DAY = 86400


def _db(tmp_path):
    db = DB(tmp_path / "a.db", quiet=True)
    mi.ensure(db)
    return db


def test_finds_heroes_and_market_best_sellers(tmp_path, monkeypatch):
    db = _db(tmp_path)
    now = time.time()
    hero = db.insert("products", name="Dino Coloring Book", avenue="kdp_books", niche="dinosaurs", status="live")
    db.book(hero, "revenue", 40.0, 0)
    fake = db.insert("products", name="Paper Book", avenue="kdp_books", niche="x", status="live")
    db.book(fake, "revenue", 999.0, 1)                                  # simulated money never makes a hero
    star = db.insert("products", name="Weighted Blanket for Kids", avenue="dropshipping", niche="weighted blanket", status="live")
    db.x("""INSERT INTO intel_topics(topic,label,first_seen,last_seen,opportunity,stage) VALUES(?,?,?,?,0.6,'rising')""",
         (mi.topic_key("weighted blanket kids"), "weighted blanket kids", now, now))
    found = amplifier.find(db, now)
    assert found[hero]["tier"] == "hero" and fake not in found and found[star]["tier"] == "rising"


def test_heavy_posting_respects_daily_ceiling_and_no_duplicates(tmp_path, monkeypatch):
    db = _db(tmp_path)
    from midas import council
    monkeypatch.setattr(council, "providers", lambda: [])               # offline: template captions
    for i in range(6):
        pid = db.insert("products", name=f"Sticker Pack {i}", avenue="print_on_demand", niche=f"stickers {i}", status="live")
        db.book(pid, "revenue", 10.0 + i, 0)
    db.set_setting("amplifier_max_posts", 7)
    out = amplifier.run(db, live=False, rng=random.Random(3), publish=False)
    assert out["posts_made"] == 7 and len(out["new_heroes"]) == 6
    again = amplifier.run(db, live=False, rng=random.Random(3), publish=False)
    assert again["posts_made"] == 0 and again["new_heroes"] == []      # ceiling for today, no repeat pings
    assert amplifier.boost(db) and set(amplifier.boost(db).values()) == {2}


def test_ad_team_puts_amplified_first(tmp_path):
    db = _db(tmp_path)
    db.set_setting("amplified", {"5": {"tier": "hero"}, "7": {"tier": "rising"}})
    assert amplifier.boost(db) == {5: 2, 7: 1}


def test_learns_best_posting_hours(tmp_path):
    db = _db(tmp_path)
    t = time.mktime((2026, 12, 1, 15, 0, 0, 0, 0, -1))
    for _ in range(30):
        amplifier.record_result(db, "pinterest", t, 12)                 # 3pm posts do great
    picks = [amplifier.best_hours(db, "pinterest", 1, random.Random(i))[0] for i in range(50)]
    assert picks.count(15) > 40


def test_scheduled_posts_publish_when_due(tmp_path, monkeypatch):
    db = _db(tmp_path)
    from midas import publisher
    sent = []
    monkeypatch.setattr(publisher, "publish", lambda db, cid: sent.append(cid))
    now = time.time()
    a = db.insert("content", ts=now - 60, product_id=1, channel="pinterest", title="a", body="", status="scheduled")
    db.insert("content", ts=now + 3600, product_id=1, channel="pinterest", title="b", body="", status="scheduled")
    assert amplifier.publish_due(db, now) == 1 and sent == [a]


def test_spinoffs_for_winners_but_not_books(tmp_path, monkeypatch):
    db = _db(tmp_path)
    from midas import council
    monkeypatch.setattr(council, "providers", lambda: [])
    mug = db.insert("products", name="Retro Camping Mug", avenue="print_on_demand", niche="camping", status="live", price=18)
    book = db.insert("products", name="Dino Coloring Book", avenue="kdp_books", niche="dinosaurs", status="live")
    assert amplifier.spinoffs(db, mug) == 3 and amplifier.spinoffs(db, mug) == 0        # once per 14 days
    assert amplifier.spinoffs(db, book) == 0
    rows = db.q("SELECT title,source,status FROM opportunities")
    assert len(rows) == 3 and all(r["source"] == "spinoff" and r["status"] == "queued" for r in rows)


def test_creatives_rotate_and_losers_pause(tmp_path):
    names = ["cover_front.png", "pin_1.png", "mockup_a.png", "a.mp4"]
    assert [amplifier.creative_variant(i, names) for i in range(3)] == ["mockup_a.png", "pin_1.png", "cover_front.png"]
    db = _db(tmp_path)
    now = time.time()
    dud = db.insert("products", name="Glow Socks", avenue="print_on_demand", niche="socks", status="live")
    for i in range(16):
        db.insert("content", ts=now - i * 3600, product_id=dud, channel="pinterest", title=f"t{i}", body="", status="posted")
    paused = amplifier.losers(db, now)
    assert str(dud) in paused and amplifier.boost(db)[dud] == -1


def test_promo_video_is_real_and_public(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        return
    from PIL import Image
    db = _db(tmp_path)
    d = tmp_path / "build"
    d.mkdir()
    for i, c in enumerate(["#1F2A44", "#C7782F"]):
        Image.new("RGB", (800, 800), c).save(d / f"mockup_{i}.png")
    pid = db.insert("products", name="Retro Camping Mug", avenue="print_on_demand", niche="camping", status="live")
    db.insert("builds", build_id="b1", product_id=pid, token="tok", dir=str(d))
    path = amplifier.make_video(db, pid, size=(360, 640), seconds=1.0)
    assert path and path.endswith(f"promo_{pid}.mp4")
    import re
    from midas.n8n import PUBLIC_RE
    assert re.match(PUBLIC_RE, f"promo_{pid}.mp4")                     # a public link the social posters use
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    assert probe == "360,640"


def test_ad_experiment_drives_live_headline_and_learns(tmp_path):
    from midas import adteam, experiments
    db = _db(tmp_path)
    pid = db.insert("products", name="Dino Coloring Book", avenue="kdp_books", niche="dinosaurs", status="live")
    e = experiments.create(db, pid, "ad_copy", ["Old headline", "Screen-free afternoons"])
    experiments.record(db, e["id"], 0, views=500, orders=2)
    experiments.record(db, e["id"], 1, views=500, orders=25)
    cd = adteam.CreativeDirector()
    cd.db = db
    book = {"id": pid, "name": "Dino Coloring Book", "niche": "dinosaurs", "listing": json.dumps({"ages": [3, 6]}),
            "pages": 30, "videos": "[]", "build_id": "b", "listing_url": "https://x"}
    heads = [cd.make(book, "screen_free")["headline"] for _ in range(30)]
    assert heads.count("Screen-free afternoons") > 20
    assert cd.make(book, "screen_free")["exp"][0] == e["id"]
