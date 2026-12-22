"""The owner's focus: Walmart, Amazon, eBay, Etsy + Gumroad and Payhip for digital. Everything else is kept but on hold."""
from midas import sellsites
from midas.db import DB


def test_only_four_sites_on_and_owner_can_turn_one_back(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    assert all(sellsites.on(s, db) for s in ("Walmart", "Amazon", "eBay", "Etsy", "amazon associates", "Gumroad", "Payhip"))
    assert not any(sellsites.on(s, db) for s in ("TikTok", "custom_integration", "youtube"))
    assert sellsites.label("TikTok", db) == "On hold" and sellsites.label("eBay", db) is None
    db.set_setting("sell_sites", ["walmart", "amazon", "ebay", "etsy", "tiktok"])
    assert sellsites.on("TikTok Shop", db)


