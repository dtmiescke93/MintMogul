import json

from midas import distributor_scouts as ds
from midas.db import DB


def test_scoring_rejects_fakes_and_overseas_bulk_sites():
    assert ds.score("Designer bags AAA quality replica wholesale", "https://bagsdeal.com")[0] == 0
    assert ds.score("Wholesale stickers", "https://www.aliexpress.com/item/1")[0] == 0
    good, us, year, why = ds.score(
        "Acme Supply — authorized distributor of sporting goods. Wholesale to retailers. "
        "Resale certificate required. Serving retailers since 1998. Milwaukee, WI", "https://acmesupply.com")
    assert us and year == 1998 and good >= ds.VETTED_SCORE
    no_us, us2, _, _ = ds.score("wholesale distributor of sporting goods", "https://somewhere.com")
    assert not us2 and no_us < good


def test_team_shares_finds_across_related_stores(tmp_path):
    db = DB(tmp_path / "d.db", quiet=True)
    results = {
        "authorized sporting goods distributor USA wholesale": [
            {"title": "Lakeshore Team Sports Wholesale", "url": "https://lakeshoreteam.com",
             "snippet": "Authorized distributor of team sports and athletic apparel. Wholesale for retailers, resale "
                        "certificate required. Est. 2004. Chicago, IL"},
            {"title": "Cheap Jerseys", "url": "https://cheapjerseys.biz", "snippet": "1:1 replica jerseys wholesale"}],
    }
    out = ds.run_scout(db, "sports", search=lambda q, n=8: results.get(q, []))
    assert out["added"] == 1 and out["rejected"] == 1
    row = db.one("SELECT * FROM distributors WHERE domain='lakeshoreteam.com'")
    assert row["status"] == "vetted" and {"sports", "apparel"} <= set(json.loads(row["areas"]))
    # the apparel stores (e.g. Printify) see it too, because the find matched apparel
    assert any(r["domain"] == "lakeshoreteam.com" for r in ds.for_store(db, "Printify"))
    assert ds.set_status(db, row["id"], "approved")["status"] == "approved"
    ds.run_scout(db, "sports", search=lambda q, n=8: results.get(q, []))       # re-finding never undoes approval
    assert db.one("SELECT status FROM distributors WHERE id=?", (row["id"],))["status"] == "approved"


def test_rotation_and_relations(tmp_path):
    db = DB(tmp_path / "r.db", quiet=True)
    first = [r["scout"] for r in ds.run_team(db, search=lambda q, n=8: [])]
    second = [r["scout"] for r in ds.run_team(db, search=lambda q, n=8: [])]
    assert len(first) == 4 and not set(first) & set(second)
    assert "general_dropship" in ds.related_areas("stickers_print")         # both sell on the Northvale site


def test_every_industry_covered_and_new_niches_get_scouts(tmp_path):
    db = DB(tmp_path / "n.db", quiet=True)
    assert len(ds.SCOUTS) >= 30 and {"toys_games", "pets", "auto", "beauty", "electronics"} <= set(ds.SCOUTS)
    assert not any(w in " ".join(ds.SCOUTS) for w in ("firearm", "tobacco", "vape", "alcohol", "cbd"))
    db.insert("products", name="Pickleball paddle", avenue="dropshipping", niche="pickleball", status="live")
    db.insert("products", name="Dog bowl", avenue="dropshipping", niche="dog bowls", status="live")   # pets scout covers it
    keys = ds.sync_niche_scouts(db)
    assert keys == ["niche_pickleball"] and "niche_pickleball" in ds.SCOUTS
