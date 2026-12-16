import pytest

from midas import social_router as SR
from midas.db import DB


def test_niche_routing_one_brand_per_product(tmp_path, monkeypatch):
    db = DB(tmp_path / "s.db", quiet=True)
    assert SR.account_for(db, {"id": 1, "title": "Dino Coloring Pages"}) == "A"
    SR.set_routes(db, b_niches="gifts, mugs", b_label="Cozy Gifts")
    assert SR.account_for(db, {"id": 2, "title": "Funny coffee mugs"}) == "B"
    assert SR.account_for(db, {"id": 3, "title": "Space stickers"}) == "A"
    assert SR.claim(db, 2, "B") and not SR.claim(db, 2, "A")       # never posted by both brands
    assert SR.account_for(db, {"id": 2, "title": "kids coloring"}) == "B"   # stays with its first brand
    with pytest.raises(ValueError):
        SR.set_routes(db, a_niches="kids, gifts")                 # a niche can't belong to both


def test_brand_b_goes_to_n8n(tmp_path, monkeypatch):
    db = DB(tmp_path / "s.db", quiet=True)
    SR.set_routes(db, b_niches="gifts")
    sent = {}
    import midas.n8n as N
    monkeypatch.setattr(N, "emit", lambda ev, data: sent.update(ev=ev, **data) or True)
    out = SR.send_to_n8n(db, "B", "pinterest", {"id": 9, "title": "Gift box"}, {"text": "hi"})
    assert "n8n" in out and sent["ev"] == "social_post" and sent["account"] == "B" and sent["channel"] == "pinterest"


def test_router_reads_real_product_rows(tmp_path):
    db = DB(tmp_path / "r.db", quiet=True)
    SR.set_routes(db, b_niches="mugs")
    pid = db.insert("products", name="Funny coffee mugs", avenue="pod", niche="", status="live")
    assert SR.account_for(db, dict(db.one("SELECT * FROM products WHERE id=?", (pid,)))) == "B"
