"""The owner's Northvale coffee and candle line: every roast, flavor and scent, labelled with the brand, 3 a day."""
from midas import brandline, podcatalog
from midas.db import DB


def test_line_covers_every_roast_flavor_and_scent_with_brand_labels():
    assert len(brandline.LINE) == len(brandline.COFFEE_ROASTS) + len(brandline.COFFEE_FLAVORS) + len(brandline.CANDLE_SCENTS)
    for p in brandline.LINE:
        assert podcatalog.kind_of(p["title"]) == p["kind"]
        assert brandline.label_for(p["title"]).startswith(("Northvale Coffee Co.", "Northvale Candle Company"))
    assert podcatalog.kind_of("Funny Coffee Mug For Dad") == "mug"          # a coffee MUG is still a mug


def test_tick_lists_three_a_day_and_stops_on_error(tmp_path):
    db = DB(str(tmp_path / "t.db"), quiet=True)
    made = []
    r = brandline.tick(db, make=lambda prod, lst: made.append(lst) or {"external_id": "x"})
    assert len(r["listed"]) == 3 and "Northvale" in made[0]["description"]
    r = brandline.tick(db, make=lambda prod, lst: (_ for _ in ()).throw(RuntimeError("limit")))
    assert r["listed"] == [] and r["total"] == 3
