import time

from midas import scorecard
from midas.db import DB


def test_scorecard_grow_and_drop(tmp_path):
    db = DB(tmp_path / "s.db", quiet=True)
    old = time.time() - 30 * 86400
    a = db.insert("products", name="Dino book", avenue="digital_products", niche="dinosaurs", created=old, status="live")
    b = db.insert("products", name="Car mug", avenue="pod", niche="cars", created=old, status="live")
    db.book(a, "revenue", 12.0, 0)
    db.book(b, "revenue", 50.0, 1)                     # simulated money never counts
    s = scorecard.build(db)
    assert s["revenue_7d"] == 12.0 and s["grow"] == ["dinosaurs"] and "cars" in s["drop"]
