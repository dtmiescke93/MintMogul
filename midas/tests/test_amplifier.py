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
