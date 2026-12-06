from midas.db import DB
from midas import commerce_loop


def test_commerce_loop_snapshot_exposes_end_to_end_stages_and_guardrails():
    db = DB(":memory:", quiet=True)
    snapshot = commerce_loop.snapshot(db)
    assert set(snapshot["stages"]) >= {
        "discovered", "evidence_pending", "sourcing", "owner_review",
        "handoffs_pending", "outcomes_recorded", "rejected",
    }
    assert set(snapshot["programs"]) == {"tracked", "locally_qualified", "owner_tasks_queued"}
    assert snapshot["policy"]["auction_sources"] is False
    assert snapshot["policy"]["zero_spend_research"] is True
    assert snapshot["policy"]["autonomous_purchasing"] is False
    assert snapshot["policy"]["autonomous_supplier_contact"] is False
    assert snapshot["policy"]["autonomous_listing_publication"] is False
    assert snapshot["policy"]["estimates_count_as_actual_sales"] is False
    db.close()


def test_sourcing_tick_runs_existing_retail_pipeline_without_external_actions():
    db = DB(":memory:", quiet=True)
    result = commerce_loop.sourcing_tick(db, external_scan=False)
    assert result["ok"] is True
    assert result["candidates_seen"] == 0
    assert result["handoffs_created"] == 0
    assert result["summary"]["spending_enabled"] is False
    assert result["summary"]["publishing_enabled"] is False
    assert "pipeline" in result
    db.close()



def test_daily_commerce_stages_are_routed_through_guard(monkeypatch):
    from midas import programs, realestate, re_global, replica, syndicate, walmart_gaps

    calls = []
    def fake(name):
        return lambda db: calls.append(name) or {"ok": True}

    monkeypatch.setattr(syndicate, "daily_batch", fake("syndicate"))
    monkeypatch.setattr(syndicate, "setup_tasks", fake("marketplace_setup"))
    monkeypatch.setattr(walmart_gaps, "scan", fake("walmart_gaps"))
    monkeypatch.setattr(walmart_gaps, "restock_check", fake("wfs_restock"))
    monkeypatch.setattr(programs, "daily", fake("programs"))
    monkeypatch.setattr(realestate, "run", fake("real_estate"))
    monkeypatch.setattr(re_global, "run", fake("real_estate_global"))
    monkeypatch.setattr(replica, "scout", fake("replica"))
    monkeypatch.setattr(replica, "learn", fake("replica_learn"))

    db = DB(":memory:", quiet=True)
    guarded_calls = []
    def guarded(name, fn, *args):
        guarded_calls.append(name)
        return fn(*args)

    result = commerce_loop.daily_live(db, guarded)
    expected = [
        "syndicate", "marketplace_setup", "walmart_gaps", "wfs_restock",
        "programs", "real_estate", "real_estate_global", "replica", "replica_learn",
    ]
    assert calls == expected
    assert guarded_calls == expected
    assert "pipeline" in result
    db.close()



def test_program_registry_publishes_idempotent_goldloop_events(monkeypatch, tmp_path):
    from hq import outbox

    monkeypatch.setattr(outbox, "DEFAULT_DB", tmp_path / "events.sqlite3")
    db = DB(":memory:", quiet=True)
    published = commerce_loop._publish_program_events(db)
    stats = outbox.stats()
    assert published >= 180
    assert stats["pending"] >= 180
    # Re-running the same daily status emits no duplicate outbox rows.
    second = commerce_loop._publish_program_events(db)
    assert second >= 180  # stable event keys are submitted again but deduplicated by the outbox
    assert outbox.stats()["pending"] == stats["pending"]
    db.close()


def test_retail_candidate_events_enter_goldloop_outbox(monkeypatch, tmp_path):
    from hq import outbox
    from midas import retail_ops

    monkeypatch.setattr(outbox, "DEFAULT_DB", tmp_path / "retail-events.sqlite3")
    db = DB(":memory:", quiet=True)
    retail_ops.add_candidate(db, {
        "marketplace": "amazon",
        "title": "Evidence Test Widget",
        "product_url": "https://www.amazon.com/dp/B000000001",
        "sale_price": 49.99,
        "sold_30d": 4,
        "stockout_days": 3,
        "evidence_urls": [],
    })
    result = commerce_loop.sourcing_tick(db, external_scan=False)
    assert result["events_attempted"] >= 3
    assert outbox.stats()["pending"] >= 3
    db.close()



def test_retail_supplier_requires_supplier_owned_direct_fulfillment():
    from midas import retail_ops

    db = DB(":memory:", quiet=True)
    candidate = retail_ops.add_candidate(db, {
        "marketplace": "amazon",
        "title": "Supplier Direct Test Product",
        "product_url": "https://www.amazon.com/dp/B000000002",
        "sale_price": 100.0,
        "sold_30d": 50,
        "stockout_days": 10,
        "seller_count": 2,
        "evidence_urls": ["https://research.example/evidence-a", "https://market.example/evidence-b"],
    })["candidate"]

    supplier = retail_ops.add_supplier(db, {
        "candidate_id": candidate["id"],
        "supplier_name": "Unverified fulfillment model supplier",
        "country": "US",
        "supplier_url": "https://supplier.example/catalog/item",
        "unit_cost": 30.0,
        "shipping_total": 5.0,
        "stock_qty": 100,
        "moq": 1,
        "verified": True,
        "exact_match": True,
        "evidence_url": "https://supplier.example/stock-proof",
    })["supplier"]
    blocked = retail_ops._analyse_supplier(db, candidate, supplier)
    assert blocked["status"] == "needs_review"
    assert any("supplier-owned" in flag for flag in blocked["flags"])

    db.x("UPDATE retail_suppliers SET fulfillment_model='supplier_direct_dropship' WHERE id=?",
         (supplier["id"],))
    supplier = db.one("SELECT * FROM retail_suppliers WHERE id=?", (supplier["id"],))
    approved_model = retail_ops._analyse_supplier(db, candidate, supplier)
    assert approved_model["status"] == "qualified"
    db.close()
