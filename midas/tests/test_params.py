"""Every rule number in one place: readable, changeable within limits, never contradictory, and the setup check finds
whatever would stop listing, stock or orders."""
import pytest

from midas import db as dbm, fulfill, hub, params, restock, stock


@pytest.fixture
def db(tmp_path):
    d = dbm.DB(str(tmp_path / "p.db"))
    yield d
    d.set_setting("params", {})
    params.apply(d)                                    # put module values back for other tests


def test_every_rule_reads_and_has_a_meaning(db):
    v = params.view(db)
    keys = [r["key"] for rows in v["groups"].values() for r in rows]
    assert set(keys) == set(params.REG) and all(r["meaning"] for rows in v["groups"].values() for r in rows)
    assert params.value("min_stock") == restock.MIN_STOCK
    assert "Walmart's or the distributor's exact text" in params.brief()


def test_changes_apply_everywhere_and_bad_ones_are_refused(db):
    assert params.set_values(db, {"min_stock": 15})["ok"]
    assert restock.MIN_STOCK == 15 and stock._rules()[0] == 15
    assert "between" in params.set_values(db, {"min_stock": 0})["error"]
    assert "fewer than the minimum" in params.set_values(db, {"buffer": 20})["error"]
    assert "unknown" in params.set_values(db, {"nope": 1})["error"]
    assert restock.BUFFER == 3                         # nothing half-applied
    assert params.set_values(db, {"undercut": 1.5})["ok"] and db.get_setting("undercut") == 1.5
    assert params.set_values(db, {"min_stock": "default"})["ok"] and restock.MIN_STOCK == 10


def test_setup_check_finds_what_would_stop_selling(db):
    msgs = " | ".join(c["problem"] for c in params.setup_checks(db))
    assert "No distributor added" in msgs
    db.set_setting("suppliers", [{"name": "K", "feed_url": "https://k/feed.csv"}])
    msgs = " | ".join(c["problem"] for c in params.setup_checks(db))
    assert "isn't marked as taking returns" in msgs and "no order email or order API" in msgs


def test_supplier_form_saves_returns_stores_and_minimum(db):
    r = hub.supplier_action(db, "save", {"name": "K", "feed_url": "https://k/f.csv", "order_email": "po@k.com",
                                         "returns": True, "marketplaces": ["walmart", "ebay"], "min_stock": "25"})
    s = r["supplier"]
    assert s["returns"] is True and s["marketplaces"] == ["walmart", "ebay"] and s["min_stock"] == 25
    assert "at least one store" in hub.supplier_action(db, "save", {"name": "K", "marketplaces": []})["error"]


def test_a_suppliers_own_minimum_and_allowed_stores_are_followed(db):
    upc = "012345678905"
    db.set_setting("suppliers", [{"name": "W", "marketplaces": ["walmart"], "min_stock": 30}])
    db.set_setting("restock_targets", [{"upc": upc, "sku": f"rs-{upc}", "status": "listed", "ebay_offer": "O", "title": "x"}])
    stock.refresh(db, {"W": [{"upc": upc, "stock": 25, "cost": 5, "ship": 3}]})
    assert stock.plan(db)[0]["want"] == {"walmart": 0, "ebay": 0}          # under W's own 30
    stock.refresh(db, {"W": [{"upc": upc, "stock": 40, "cost": 5, "ship": 3}]})
    assert stock.plan(db)[0]["want"] == {"walmart": 10, "ebay": 0}         # W doesn't allow eBay
    assert fulfill.sources(db, upc, 1, "ebay") == [] and fulfill.sources(db, upc, 1, "walmart")
