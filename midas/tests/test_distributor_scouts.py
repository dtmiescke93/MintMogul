import time
import json

from midas import distributor_scouts as ds, sourcing_graph as sg
from midas.db import DB

GOOD = {"title": "Lakeshore Team Sports Wholesale", "url": "https://lakeshoreteam.com",
        "snippet": "Authorized distributor of team sports and athletic apparel. Wholesale for retailers, resale "
                   "certificate required. Est. 2004. Chicago, IL"}


def _fake(table):
    def search(q, n=8):
        for k, v in table.items():
            if k in q:
                return v
        return []
    return search


def test_scoring_rejects_fakes_overseas_and_red_flags():
    assert ds.score("Designer bags AAA quality replica wholesale", "https://bagsdeal.com")[0] == 0
    assert ds.score("Wholesale stickers", "https://www.aliexpress.com/item/1")[0] == 0
    assert ds.score("Acme wholesale — counterfeit goods lawsuit", "https://acme.com")[0] == 0
    good, us, year, _ = ds.score(GOOD["snippet"], GOOD["url"])
    assert us and year == 2004 and good >= ds.VETTED_SCORE


def test_needs_independent_corroboration_before_vetted(tmp_path):
    db = DB(tmp_path / "d.db", quiet=True)
    search = _fake({"sporting goods distributor": [GOOD, {"title": "Cheap Jerseys", "url": "https://cheapjerseys.biz",
                                                           "snippet": "1:1 replica jerseys wholesale"}]})
    out = ds.run_scout(db, "sports", search=search)
    assert out["added"] == 1 and out["rejected"] >= 1
    row = db.one("SELECT * FROM distributors WHERE domain='lakeshoreteam.com'")
    assert row["status"] == "lead"                                   # only its own site so far
    search2 = _fake({'"Lakeshore Team Sports Wholesale" BBB': [{
        "title": "Lakeshore Team Sports Wholesale | BBB", "url": "https://www.bbb.org/us/il/chicago/lakeshore",
        "snippet": "Lakeshore Team Sports Wholesale LLC is a BBB Accredited Business with an A+ rating."}]})
    row = ds.verify(db, row, search=search2)
    assert row["status"] == "vetted" and row["confidence"] >= 2 and "bbb_accredited" in json.loads(row["signals"])
    flagged = ds.verify(db, row, search=_fake({"reviews complaints": [{
        "title": "Lakeshore Team Sports Wholesale scam?", "url": "https://complaints.example.org/x",
        "snippet": "Lakeshore Team Sports Wholesale scam - paid and never received order"}]}))
    assert flagged["status"] == "flagged"


def test_owner_decisions_teach_signal_weights(tmp_path):
    db = DB(tmp_path / "w.db", quiet=True)
    ds.ensure(db)
    db.x("INSERT INTO distributors(name,domain,status,score,signals,areas,us_confirmed) VALUES('A','a.com','vetted',80,?,?,1)",
         (json.dumps(["resale_cert", "us"]), json.dumps(["sports"])))
    before = ds._weights(db)["resale_cert"]
    ds.set_status(db, 1, "approved", search=lambda q, n=8: [])
    assert ds._weights(db)["resale_cert"] > before


def test_every_industry_covered_and_new_niches_get_scouts(tmp_path):
    db = DB(tmp_path / "n.db", quiet=True)
    assert len(ds.SCOUTS) >= 30 and {"toys_games", "pets", "auto", "beauty", "electronics"} <= set(ds.SCOUTS)
    assert not any(w in " ".join(ds.SCOUTS) for w in ("firearm", "tobacco", "vape", "alcohol", "cbd"))
    db.insert("products", name="Pickleball paddle", avenue="dropshipping", niche="pickleball", status="live")
    db.insert("products", name="Dog bowl", avenue="dropshipping", niche="dog bowls", status="live")
    assert ds.sync_niche_scouts(db) == ["niche_pickleball"]


def test_demand_drives_schedule_and_budget_caps_searches(tmp_path):
    db = DB(tmp_path / "p.db", quiet=True)
    for i in range(5):
        db.insert("products", name=f"Dog toy {i}", avenue="dropshipping", niche="dog toys", status="live")
    assert ds.plan(db, 1) == ["pets"]
    db.set_setting("scout_search_budget", 2)
    calls = []
    ds.run_team(db, search=lambda q, n=8: calls.append(q) or [])
    assert len(calls) == 2


def test_products_and_distributors_link_both_ways(tmp_path):
    db = DB(tmp_path / "g.db", quiet=True)
    from midas import retail_ops
    retail_ops.ensure(db)
    ds.ensure(db)
    db.x("INSERT INTO distributors(name,domain,status,score,areas,signals,us_confirmed) "
         "VALUES('Lakeshore','lakeshoreteam.com','approved',85,?,'[]',1)",
         (json.dumps(["sports"]),))
    now = 1.0
    db.x("""INSERT INTO retail_candidates(marketplace,title,category,product_url,status,created,updated)
            VALUES('walmart','Youth Hockey Stick Junior','sports','https://walmart.com/x','new',?,?)""", (now, now))
    hit = [{"title": "Youth Hockey Stick Junior - Lakeshore", "url": "https://lakeshoreteam.com/p/youth-hockey-stick"}]
    out = sg.link_candidates(db, search=lambda q, n=6: hit if "site:lakeshoreteam.com" in q else [])
    assert out["carries"] == 1
    assert db.one("SELECT match FROM sourcing_links")["match"] == "carries"
    assert db.one("SELECT COUNT(*) c FROM retail_suppliers")["c"] == 1           # became a supplier lead
    dist = db.one("SELECT * FROM distributors WHERE id=1")
    found = sg.scan_distributor(db, dist, search=lambda q, n=6: hit)
    assert found["found"] >= 1 and sg.ideas(db)[0]["distributor"] == "Lakeshore"


def test_verify_reads_the_distributors_own_site_with_obscura(tmp_path):
    db = DB(tmp_path / "d.db", quiet=True)
    ds.run_scout(db, "sports", search=_fake({"sporting goods distributor": [GOOD]}))
    row = db.one("SELECT * FROM distributors WHERE domain='lakeshoreteam.com'")
    seen = []

    def reader(url, dump="text", timeout=20):
        seen.append(url)
        if url.endswith("/contact"):
            return "Lakeshore Team Sports. 1200 W Lake St, Chicago, IL 60607. Wire transfer only, no refunds."
        return ""
    row = ds.verify(db, row, search=_fake({}), reader=reader)
    assert "https://lakeshoreteam.com" in seen and "https://lakeshoreteam.com/contact" in seen
    flags = json.loads(row["red_flags"])
    # own-site claims add signals / red flags but never count as independent corroboration
    assert row["confidence"] == 1 and flags


def test_us_evidence_needs_a_us_business_address():
    assert ds.us_evidence("Lakeshore Supply, 1200 W Lake St, Chicago, IL 60607")[0] == "address"
    assert ds.us_evidence("Acme Wholesale LLC, Dallas, Texas 75201")[0] == "address"
    assert ds.us_evidence("We ship to the USA from our Shenzhen factory")[0] is None   # shipping there isn't being there
    level, overseas = ds.us_evidence("Factory in Yiwu, sells to USA retailers")
    assert level != "address" and overseas
    assert ds.us_evidence("x", "https://www.bbb.org/us/il/chicago/acme")[0] == "address"


def test_overseas_supplier_is_flagged_never_vetted_and_cannot_be_approved(tmp_path):
    db = DB(tmp_path / "o.db", quiet=True)
    ds.ensure(db)
    now = time.time()
    db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,status,found_by,evidence,first_seen,
            last_checked,signals,sources,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
         ("Global Sports Supply", "globalsports.example", "https://globalsports.example", '["sports"]', 75, 0, "lead",
          "sports", "{}", now, now, '["wholesale","us"]', '["globalsports.example"]', 1))
    row = db.one("SELECT * FROM distributors WHERE domain='globalsports.example'")
    search = _fake({"BBB": [{"title": "Global Sports Supply reviews", "url": "https://reviews.example.org/g",
                             "snippet": "Global Sports Supply wholesale, factory in Guangzhou, ships to USA. Est. 2010"}]})
    out = ds.verify(db, row, search=search, reader=lambda u, dump="text", timeout=20: "")
    assert out["status"] == "flagged" and out["us_confirmed"] == 0 and "based overseas" in out["red_flags"]
    import pytest
    with pytest.raises(ValueError):
        ds.set_status(db, out["id"], "approved")
