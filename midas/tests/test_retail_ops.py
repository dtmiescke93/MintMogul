import pytest

from midas.db import DB
from midas import retail_ops


@pytest.fixture
def db():
    return DB(":memory:", quiet=True)


def candidate(db):
    return retail_ops.add_candidate(db, {
        "marketplace": "amazon",
        "title": "Example exact-match home product",
        "category": "home",
        "product_url": "https://www.amazon.com/dp/EXAMPLE",
        "sale_price": 100,
        "sold_30d": 100,
        "stockout_days": 10,
        "seller_count": 2,
        "evidence_urls": [
            "https://sold.example/item",
            "https://stockout.example/item",
        ],
    })["candidate"]


def supplier(db, cid, verified=True, exact=True, stock=100):
    return retail_ops.add_supplier(db, {
        "candidate_id": cid,
        "supplier_name": "Example Wholesale LLC",
        "supplier_url": "https://supplier.example/product",
        "unit_cost": 30,
        "shipping_total": 10,
        "stock_qty": stock,
        "moq": 10,
        "lead_days": 5,
        "verified": verified,
        "exact_match": exact,
        "evidence_url": "https://supplier.example/inventory",
    })["supplier"]


def test_candidate_requires_marketplace_and_evidence(db):
    with pytest.raises(ValueError):
        retail_ops.add_candidate(db, {"marketplace": "unknown", "title": "Test product"})
    with pytest.raises(ValueError):
        retail_ops.add_candidate(db, {"marketplace": "amazon", "title": "Firearm accessory"})
    c = candidate(db)
    assert c["status"] == "new"
    assert retail_ops.score_candidate({**c, "evidence_urls": c["evidence_urls"]}) > 0


def test_full_loop_qualifies_supplier_and_creates_draft_handoff(db):
    c = candidate(db)
    supplier(db, c["id"])
    result = retail_ops.run_cycle(db)
    assert result["candidates_seen"] == 1
    assert result["qualified_supplier_matches"] == 1
    assert result["handoffs_created"] == 1
    handoff = db.one("SELECT * FROM retail_handoffs WHERE candidate_id=?", (c["id"],))
    assert handoff["status"] == "owner_review_required"
    assert handoff["expected_revenue"] > 0
    assert handoff["expected_profit"] > 0
    assert "NOT_PUBLISHED" in handoff["listing_draft"]
    # Re-running is idempotent: no duplicate handoff is created.
    again = retail_ops.run_cycle(db)
    assert again["handoffs_created"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 1


def test_unverified_or_nonmatching_supplier_never_qualifies(db):
    c = candidate(db)
    supplier(db, c["id"], verified=False, exact=False)
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT status FROM retail_suppliers")["status"] == "needs_review"
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0


def test_owner_approval_is_manual_only_and_outcome_is_separate(db):
    c = candidate(db)
    supplier(db, c["id"])
    retail_ops.run_cycle(db)
    hid = db.one("SELECT id FROM retail_handoffs")["id"]
    approved = retail_ops.decide_handoff(db, {
        "handoff_id": hid, "decision": "approve_for_manual_review"
    })
    assert approved["status"] == "approved_for_manual_review"
    assert "No order" in approved["message"]
    outcome = retail_ops.record_outcome(db, {
        "handoff_id": hid, "units_sold": 3, "actual_revenue": 270,
        "actual_cost": 120, "returns": 0
    })
    assert outcome["outcome"]["actual_profit"] == 150
    assert db.one("SELECT status FROM retail_handoffs WHERE id=?", (hid,))["status"] == "outcome_recorded"
    learned = db.one("SELECT samples,units_sold,planned_units FROM retail_learning WHERE marketplace='amazon'")
    assert learned["samples"] == 1
    assert learned["units_sold"] == 3
    assert learned["planned_units"] > 0


def test_zero_stock_supplier_does_not_pass(db):
    c = candidate(db)
    supplier(db, c["id"], stock=0)
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0
