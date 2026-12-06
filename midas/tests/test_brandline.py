"""The owner's Northvale coffee and candle line: every roast, flavor and scent, labelled with the brand, 3 a day."""
from midas import brandline, podcatalog
from midas.db import DB


def test_line_covers_every_roast_flavor_and_scent_with_brand_labels():
    assert len(brandline.LINE) == (len(brandline.COFFEE_ROASTS) + len(brandline.COFFEE_FLAVORS) + len(brandline.CANDLE_SCENTS)
                                   + 2 * len(brandline.DRINKWARE_PHRASES) + len(brandline.PET_PHRASES) * len(brandline.PET_KINDS))
    for p in brandline.LINE:
        assert podcatalog.kind_of(p["title"]) == p["kind"], p["title"]
        label = brandline.label_for(p["title"])
        if p["kind"] in ("mug", "tumbler") or p["kind"].startswith("pet_"):   # the owner's rule: no company name on drinkware designs
            assert "northvale" not in (label + p["title"] + brandline._description(p)).lower()
        else:
            assert label.startswith(("Northvale Coffee Co.", "Northvale Candle Company"))
    assert podcatalog.kind_of("Funny Coffee Mug For Dad") == "mug"          # a coffee MUG is still a mug


def test_tick_lists_each_product_in_every_fitting_store(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    shops = [{"id": 1, "title": "Northvale Supply Co", "sales_channel": "ebay"}, {"id": 2, "title": "Etsy shop", "sales_channel": "etsy"},
             {"id": 3, "title": "Northvale Candle Company", "sales_channel": "custom_integration"}]
    made = []
    r = brandline.tick(db, shops=shops, make=lambda prod, lst, shop: made.append((lst["title"], shop)) or {"external_id": "x"})
    coffee = [m for m in made if "Coffee Co." in m[0]]
    assert len({m[0] for m in made}) == len(brandline.LINE) and coffee and all(s != "3" for _, s in coffee)   # coffee skips the candle store
    made.clear()
    brandline.tick(db, shops=shops, make=lambda prod, lst, shop: (_ for _ in ()).throw(RuntimeError("limit")))
    assert len(db.get_setting("_brandline_listed")) == len(brandline.LINE)


def test_shops_one_per_marketplace_prefers_northvale_and_candle_page_lists_scents():
    shops = brandline._shops(lambda u: [{"id": 1, "title": "Midas", "sales_channel": "ebay"},
                                        {"id": 2, "title": "Northvale Supply Co", "sales_channel": "ebay"},
                                        {"id": 3, "title": "x", "sales_channel": "disconnected"}])
    assert [s["id"] for s in shops] == [2]
    page = brandline.candle_page()
    assert "Cedar &amp; Smoke" in page and "etsy.com/search" in page and "Coffee Co" not in page and "Roast" not in page
