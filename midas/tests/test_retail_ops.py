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


def supplier(db, cid, verified=True, exact=True, stock=100, fulfillment_model="supplier_direct_dropship"):
    return retail_ops.add_supplier(db, {
        "candidate_id": cid,
        "supplier_name": "Example Wholesale LLC",
        "country": "US",
        "supplier_url": "https://supplier.example/product",
        "unit_cost": 30,
        "shipping_total": 10,
        "stock_qty": stock,
        "moq": 10,
        "lead_days": 5,
        "fulfillment_model": fulfillment_model,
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





def test_supplier_inventory_model_must_be_supplier_owned_and_direct_fulfilled(db):
    c = candidate(db)
    supplier(db, c["id"], fulfillment_model="unknown")
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    row = db.one("SELECT status,fulfillment_model FROM retail_suppliers")
    assert row["status"] == "needs_review"
    assert row["fulfillment_model"] == "unknown"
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


def high_ticket_candidate(db, **overrides):
    data = {
        "marketplace": "amazon",
        "segment": "high_ticket",
        "title": "Professional industrial laser measurement system",
        "category": "commercial equipment",
        "product_url": "https://www.amazon.com/dp/PREMIUM-EXAMPLE",
        "sale_price": 2000,
        "sold_30d": 20,
        "stockout_days": 14,
        "seller_count": 2,
        "evidence_urls": [
            "https://sales-proof.example/item",
            "https://stockout-proof.example/item",
            "https://price-history.example/item",
        ],
    }
    data.update(overrides)
    return retail_ops.add_candidate(db, data)["candidate"]


def high_ticket_supplier(db, cid, **overrides):
    data = {
        "candidate_id": cid,
        "supplier_name": "Authorized Commercial Equipment Distributor",
        "country": "US",
        "supplier_url": "https://authorized-distributor.example/product",
        "unit_cost": 800,
        "shipping_total": 100,
        "stock_qty": 20,
        "moq": 1,
        "lead_days": 7,
        "fulfillment_model": "supplier_direct_dropship",
        "verified": True,
        "exact_match": True,
        "evidence_url": "https://distributor-stock.example/availability",
    }
    data.update(overrides)
    return retail_ops.add_supplier(db, data)["supplier"]


def test_high_ticket_intake_requires_premium_price_sales_scarcity_and_three_domains(db):
    with pytest.raises(ValueError, match=r"at least \$500"):
        high_ticket_candidate(db, sale_price=499)
    with pytest.raises(ValueError, match="at least 5"):
        high_ticket_candidate(db, sold_30d=4)
    with pytest.raises(ValueError, match="at least 7"):
        high_ticket_candidate(db, stockout_days=6)
    with pytest.raises(ValueError, match="3 independent domains"):
        high_ticket_candidate(db, evidence_urls=["https://one.example/a", "https://one.example/b", "https://two.example/c"])


def test_high_ticket_lane_uses_stricter_profit_roi_and_pilot_capital_gates(db):
    c = high_ticket_candidate(db)
    high_ticket_supplier(db, c["id"])
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 1
    handoff = db.one("SELECT * FROM retail_handoffs WHERE candidate_id=?", (c["id"],))
    assert handoff["quantity"] <= 3
    # Supplier retains ownership and ships direct; no store-owned inventory purchase is modeled.
    assert handoff["listing_draft"] and handoff["status"] == "owner_review_required"


def test_high_ticket_supplier_moq_over_pilot_cap_never_qualifies(db):
    c = high_ticket_candidate(db)
    high_ticket_supplier(db, c["id"], moq=4, unit_cost=800, shipping_total=100)
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0


def test_high_ticket_low_profit_margin_and_roi_never_qualify(db):
    c = high_ticket_candidate(db)
    high_ticket_supplier(db, c["id"], unit_cost=1500, shipping_total=100)
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0


def test_repeated_discovery_across_independent_intents_improves_scout_rank(db):
    first = retail_ops.add_candidate(db, {
        "marketplace": "walmart",
        "title": "High demand cordless workshop vacuum",
        "product_url": "https://www.walmart.com/ip/EXAMPLE-1",
        "evidence_urls": ["https://www.walmart.com/ip/EXAMPLE-1"],
        "scout_signal_type": "bestseller",
    })["candidate"]
    first_score = retail_ops.score_candidate(first)
    repeated = retail_ops.add_candidate(db, {
        "marketplace": "walmart",
        "title": "High demand cordless workshop vacuum",
        "product_url": "https://www.walmart.com/ip/EXAMPLE-1",
        "evidence_urls": ["https://www.walmart.com/ip/EXAMPLE-1"],
        "scout_signal_type": "scarcity",
    })
    assert repeated["duplicate_seen"] is True
    assert repeated["candidate"]["scout_hits"] == 2
    assert set(repeated["candidate"]["scout_signal_types"]) == {"bestseller", "scarcity"}
    assert retail_ops.score_candidate(repeated["candidate"]) > first_score


def test_scarcity_alone_does_not_outscore_verified_sales(db):
    scarce_only = {
        "sold_30d": 0, "stockout_days": 30, "seller_count": 2,
        "price_trend_pct": 0, "evidence_urls": ["https://one.example/a", "https://two.example/b"],
        "scout_hits": 4, "scout_signal_types": ["scarcity", "bestseller", "velocity", "price_power"],
    }
    proven_sales = {
        "sold_30d": 120, "stockout_days": 2, "seller_count": 3,
        "price_trend_pct": 8, "evidence_urls": ["https://one.example/a", "https://two.example/b"],
    }
    assert retail_ops.score_candidate(proven_sales) > retail_ops.score_candidate(scarce_only)


def test_candidate_intake_supports_stores_resale_and_liquidation_channels(db):
    cases = [
        ("target", "https://www.target.com/p/example-product"),
        ("mercari", "https://www.mercari.com/us/item/m123456789/"),
        ("bulq", "https://www.bulq.com/example-lot"),
        ("amazon_renewed", "https://www.amazon.com/dp/EXAMPLE-RENEWED"),
        ("facebook_marketplace", "https://www.facebook.com/marketplace/item/123456789"),
    ]
    for index, (channel, url) in enumerate(cases):
        result = retail_ops.add_candidate(db, {
            "marketplace": channel,
            "title": f"Cross-channel test product {index}",
            "product_url": url,
        })
        assert result["candidate"]["marketplace"] == channel


def test_candidate_rejects_domain_mismatch_for_registered_channel(db):
    with pytest.raises(ValueError, match="domain"):
        retail_ops.add_candidate(db, {
            "marketplace": "target",
            "title": "Wrong domain test product",
            "product_url": "https://www.ebay.com/itm/123456",
        })


def test_scout_directory_covers_more_than_original_three_marketplaces():
    channels = {agent["marketplace"] for agent in retail_ops.AGENTS if agent["marketplace"] != "all"}
    assert len(channels) >= 50
    assert {"target", "mercari", "bulq", "amazon_renewed"} <= channels


def test_stale_supplier_verification_never_qualifies(db):
    c = candidate(db)
    s = supplier(db, c["id"], verified=True, exact=True)
    db.x("UPDATE retail_suppliers SET verified_at=? WHERE id=?",
         (retail_ops.time.time() - 73 * 3600, s["id"]))
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0
    assert db.one("SELECT status FROM retail_suppliers")["status"] == "needs_review"


def test_missing_owner_verification_timestamp_never_qualifies(db):
    c = candidate(db)
    s = supplier(db, c["id"], verified=True, exact=True)
    db.x("UPDATE retail_suppliers SET verified_at=0 WHERE id=?", (s["id"],))
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0


def test_economics_includes_conservative_downside_and_break_even(db):
    c = candidate(db)
    supplier(db, c["id"])
    row_c = db.one("SELECT * FROM retail_candidates WHERE id=?", (c["id"],))
    row_s = db.one("SELECT * FROM retail_suppliers WHERE candidate_id=?", (c["id"],))
    result = retail_ops._economics(row_c, row_s, 0.2)
    assert result["downside_sale_price"] == 90.0
    assert result["downside_profit_unit"] < result["profit_unit"]
    assert result["downside_margin"] < result["margin"]
    assert result["break_even_price"] > 0


def test_downside_unprofitable_offer_is_blocked(db):
    c = candidate(db)
    supplier(db, c["id"], stock=100)
    db.x("UPDATE retail_suppliers SET unit_cost=90, shipping_total=100 WHERE candidate_id=?", (c["id"],))
    result = retail_ops.run_cycle(db)
    assert result["qualified_supplier_matches"] == 0
    assert db.one("SELECT COUNT(*) n FROM retail_handoffs")["n"] == 0
    assert db.one("SELECT status FROM retail_suppliers")["status"] == "needs_review"


def test_suppliers_outside_the_us_are_refused_and_unconfirmed_ones_cannot_qualify(tmp_path):
    import pytest
    db = DB(tmp_path / "us.db", quiet=True)
    retail_ops.ensure(db)
    now = 1.0
    db.x("""INSERT INTO retail_candidates(marketplace,title,product_url,status,created,updated)
            VALUES('walmart','Item','https://walmart.com/i','new',?,?)""", (now, now))
    with pytest.raises(ValueError):
        retail_ops.add_supplier(db, {"candidate_id": 1, "supplier_name": "Shenzhen Co", "country": "CN"})
    s = retail_ops.add_supplier(db, {"candidate_id": 1, "supplier_name": "Lead Co"})["supplier"]
    assert not s["us_based"]


def test_printify_prints_with_a_us_provider_only():
    import pytest
    from midas.connectors import Printify
    provs = [{"id": 3, "location": {"country": "CN"}}, {"id": 29, "location": {"country": "US"}}]
    assert Printify.us_provider({}, 6, 99, get=lambda url: provs) == 29
    assert Printify.us_provider({}, 6, 29, get=lambda url: provs) == 29
    with pytest.raises(ValueError):
        Printify.us_provider({}, 6, 99, get=lambda url: provs[:1])
