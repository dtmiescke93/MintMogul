"""The owner's focus: Walmart, Amazon, eBay and Etsy. Everything else is kept but on hold."""
from midas import brandline, sellsites
from midas.db import DB


def test_only_four_sites_on_and_owner_can_turn_one_back(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    assert all(sellsites.on(s, db) for s in ("Walmart", "Amazon KDP", "eBay", "Etsy", "amazon associates"))
    assert not any(sellsites.on(s, db) for s in ("Gumroad", "TikTok", "custom_integration", "factory", "youtube"))
    assert sellsites.label("Gumroad", db) == "On hold" and sellsites.label("eBay", db) is None
    db.set_setting("sell_sites", ["walmart", "amazon", "ebay", "etsy", "tiktok"])
    assert sellsites.on("TikTok Shop", db)


def test_brand_line_skips_held_stores(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    shops = brandline._shops(lambda u: [{"id": 1, "title": "Northvale Supply Co", "sales_channel": "ebay"},
                                        {"id": 2, "title": "Pop-Up", "sales_channel": "custom_integration"},
                                        {"id": 3, "title": "TikTok", "sales_channel": "tiktok"},
                                        {"id": 4, "title": "Etsy shop", "sales_channel": "etsy"}], db)
    assert sorted(s["id"] for s in shops) == [1, 4]
