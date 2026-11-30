"""One coordinator for MIDAS physical-retail sourcing and marketplace operations.

Coordinates existing modules instead of creating duplicate agents. Research and seller
operations remain separate from MintMogul's AI-agent digital-product checkout: inventory,
payments, fulfillment, and compliance have different semantics.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _publish_program_events(db) -> int:
    """Publish stable discovery and qualification facts for all 90 seller programs."""
    from . import programs
    from hq.events import publish_event

    emitted = 0
    for item in programs.status(db):
        platform, name = item["site"], item["program"]
        base = f"midas:program:{platform.lower()}:{name.lower()}"
        metadata = {
            "platform": platform,
            "program": name,
            "cost_model": item["cost"],
            "activation_path": item["how"],
            "qualifies": bool(item["qualifies"]),
            "owner_task_created": bool(item["asked"]),
        }
        emitted += bool(publish_event(
            "commerce.program.discovered", "midas:program-catalog",
            {k: metadata[k] for k in ("platform", "program", "cost_model", "activation_path")},
            base + ":discovered",
        ))
        state = "qualified" if item["qualifies"] else "not_qualified"
        emitted += bool(publish_event(
            "commerce.program.qualification_changed", "midas:program-qualification",
            metadata, base + ":qualification:" + state,
        ))
        if item["asked"]:
            emitted += bool(publish_event(
                "commerce.program.owner_task_created", "midas:program-qualification",
                metadata, base + ":owner-task-created",
            ))
    return int(emitted)


def _publish_sourcing_events(db, limit: int = 250) -> int:
    """Relay durable retail pipeline facts; estimates are explicitly labeled as estimates."""
    from hq.events import publish_event

    emitted = 0
    candidates = db.q(
        "SELECT id,marketplace,title,category,product_url,sale_price,sold_30d,stockout_days,"
        "seller_count,demand_score,status,evidence_urls,rejection_reason "
        "FROM retail_candidates ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 500)),)
    )
    for candidate in candidates:
        cid = int(candidate["id"])
        source = "midas:retail:" + str(candidate["marketplace"])
        common = {
            "candidate_id": cid,
            "marketplace": candidate["marketplace"],
            "title": candidate["title"],
            "category": candidate["category"],
            "product_url": candidate["product_url"],
            "reported_completed_sales_30d": int(candidate["sold_30d"] or 0),
            "reported_stockout_days": int(candidate["stockout_days"] or 0),
            "evidence_urls": json.loads(candidate["evidence_urls"] or "[]"),
            "status": candidate["status"],
        }
        emitted += bool(publish_event(
            "commerce.source.lead_detected", source, common,
            f"midas:retail:candidate:{cid}:lead",
        ))
        emitted += bool(publish_event(
            "commerce.demand.detected", source,
            {**common, "demand_score": float(candidate["demand_score"] or 0)},
            f"midas:retail:candidate:{cid}:demand",
        ))
        if int(candidate["stockout_days"] or 0) > 0:
            emitted += bool(publish_event(
                "commerce.product.stockout_signal", source, common,
                f"midas:retail:candidate:{cid}:stockout",
            ))
        if candidate["status"] == "ready_for_owner_review":
            emitted += bool(publish_event(
                "commerce.opportunity.qualified", source, common,
                f"midas:retail:candidate:{cid}:qualified",
            ))
        if candidate["status"] == "rejected":
            emitted += bool(publish_event(
                "commerce.opportunity.rejected", source,
                {**common, "reason": candidate["rejection_reason"]},
                f"midas:retail:candidate:{cid}:rejected",
            ))
        suppliers = db.q(
            "SELECT id,supplier_name,supplier_url,stock_qty,moq,verified,exact_match,evidence_url,status "
            "FROM retail_suppliers WHERE candidate_id=? ORDER BY id", (cid,)
        )
        for supplier in suppliers:
            sid = int(supplier["id"])
            supplier_payload = {
                **common, "supplier_id": sid, "supplier_name": supplier["supplier_name"],
                "supplier_url": supplier["supplier_url"], "stock_qty": int(supplier["stock_qty"] or 0),
                "moq": int(supplier["moq"] or 1), "owner_marked_verified": bool(supplier["verified"]),
                "owner_marked_exact_match": bool(supplier["exact_match"]),
                "evidence_url": supplier["evidence_url"], "supplier_status": supplier["status"],
            }
            emitted += bool(publish_event(
                "commerce.supplier.lead_detected", source, supplier_payload,
                f"midas:retail:supplier:{sid}:lead",
            ))
            if supplier["verified"] and supplier["exact_match"] and int(supplier["stock_qty"] or 0) > 0:
                emitted += bool(publish_event(
                    "commerce.supplier.exact_match_verified", source, supplier_payload,
                    f"midas:retail:supplier:{sid}:exact-match",
                ))
                emitted += bool(publish_event(
                    "commerce.supplier.stock_verified", source, supplier_payload,
                    f"midas:retail:supplier:{sid}:stock",
                ))
            if supplier["status"] == "qualified":
                emitted += bool(publish_event(
                    "commerce.supplier.qualified", source, supplier_payload,
                    f"midas:retail:supplier:{sid}:qualified",
                ))
        handoffs = db.q(
            "SELECT id,quantity,expected_revenue,expected_profit,status,listing_draft "
            "FROM retail_handoffs WHERE candidate_id=? ORDER BY id", (cid,)
        )
        for handoff in handoffs:
            hid = int(handoff["id"])
            handoff_payload = {
                **common, "handoff_id": hid, "quantity": int(handoff["quantity"]),
                "expected_revenue": float(handoff["expected_revenue"]),
                "expected_profit": float(handoff["expected_profit"]),
                "estimate_only": True, "status": handoff["status"],
            }
            emitted += bool(publish_event(
                "commerce.economics.calculated", source, handoff_payload,
                f"midas:retail:handoff:{hid}:economics",
            ))
            if handoff["listing_draft"]:
                emitted += bool(publish_event(
                    "commerce.listing.drafted", source,
                    {**handoff_payload, "draft_only": True},
                    f"midas:retail:handoff:{hid}:listing-draft",
                ))
            if handoff["status"] == "owner_review_required":
                emitted += bool(publish_event(
                    "commerce.owner_approval.requested", source, handoff_payload,
                    f"midas:retail:handoff:{hid}:owner-review",
                ))
    return int(emitted)


def sourcing_tick(db, external_scan: bool = False) -> dict:
    """Run retail discovery -> evidence -> supplier economics -> owner-review."""
    from . import retail_ops

    result = retail_ops.run_cycle(db, external_scan=external_scan)
    try:
        result["events_attempted"] = _publish_sourcing_events(db)
    except Exception as exc:
        result["events_error"] = type(exc).__name__
        db.log("warn", "commerce-loop", f"Goldloop retail event publishing failed: {exc}")
    result["pipeline"] = snapshot(db)
    db.log(
        "info",
        "commerce-loop",
        f"Retail loop #{result.get('run_id')}: {result.get('candidates_seen', 0)} candidates, "
        f"{result.get('qualified_supplier_matches', 0)} qualified supplier matches, "
        f"{result.get('handoffs_created', 0)} owner-review handoffs",
    )
    return result


def daily_live(db, guarded) -> dict:
    """Run daily marketplace operations through MIDAS's self-healing guard.

    guarded(name, fn, *args) is Engine's selfheal.guard wrapper. Each stage is
    isolated so one connector failure cannot prevent unrelated daily work.
    """
    from . import programs, realestate, re_global, replica, syndicate, walmart_gaps

    tasks = (
        ("syndicate", syndicate.daily_batch, (db,)),
        ("marketplace_setup", syndicate.setup_tasks, (db,)),
        ("walmart_gaps", walmart_gaps.scan, (db,)),
        ("wfs_restock", walmart_gaps.restock_check, (db,)),
        ("programs", programs.daily, (db,)),
        ("real_estate", realestate.run, (db,)),
        ("real_estate_global", re_global.run, (db,)),
        ("replica", replica.scout, (db,)),
        ("replica_learn", replica.learn, (db,)),
    )
    results = {}
    for name, fn, args in tasks:
        started = time.time()
        try:
            out = guarded(name, fn, *args)
            results[name] = out if out is not None else {"no_result": True, "note": "stage returned no result or its circuit breaker skipped execution"}
        except Exception as exc:
            results[name] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            db.log("error", "commerce-loop", f"{name} failed: {exc}")
        db.log("info", "commerce-loop", f"daily stage {name} invoked in {time.time()-started:.2f}s")
    try:
        results["goldloop_program_events"] = {"events_attempted": _publish_program_events(db)}
    except Exception as exc:
        results["goldloop_program_events"] = {"error": type(exc).__name__}
        db.log("warn", "commerce-loop", f"Goldloop program event publishing failed: {exc}")
    return {"stages": results, "pipeline": snapshot(db)}


def snapshot(db) -> dict:
    """Unified read-only view of the retail/program/sales lifecycle."""
    from . import programs, retail_ops

    retail_ops.ensure(db)
    counts = {r["status"]: int(r["n"]) for r in db.q(
        "SELECT status, COUNT(*) n FROM retail_candidates GROUP BY status"
    )}
    handoffs = {r["status"]: int(r["n"]) for r in db.q(
        "SELECT status, COUNT(*) n FROM retail_handoffs GROUP BY status"
    )}
    learning = db.q(
        "SELECT marketplace, category, samples, planned_units, units_sold, revenue, profit, returns "
        "FROM retail_learning ORDER BY profit DESC LIMIT 100"
    )
    last = db.one("SELECT id, started, finished, candidates_seen, candidates_qualified, "
                  "suppliers_checked, handoffs_created FROM retail_runs ORDER BY id DESC LIMIT 1") or {}
    ledger = db.one(
        "SELECT COALESCE(SUM(CASE WHEN kind='revenue' AND simulated=0 THEN amount ELSE 0 END),0) revenue, "
        "COALESCE(SUM(CASE WHEN kind IN ('cogs','fee','ad_spend') AND simulated=0 THEN amount ELSE 0 END),0) costs "
        "FROM ledger"
    ) or {"revenue": 0, "costs": 0}
    p = programs.status(db)
    return {
        "stages": {
            "discovered": sum(counts.values()),
            "evidence_pending": counts.get("needs_evidence", 0),
            "sourcing": counts.get("sourcing", 0),
            "owner_review": counts.get("ready_for_owner_review", 0),
            "handoffs_pending": sum(v for k, v in handoffs.items() if k in ("owner_review_required", "approved_for_manual_review")),
            "outcomes_recorded": handoffs.get("outcome_recorded", 0),
            "rejected": counts.get("rejected", 0) + handoffs.get("rejected", 0),
        },
        "candidate_status": counts,
        "handoff_status": handoffs,
        "programs": {
            "tracked": len(p),
            "locally_qualified": sum(1 for x in p if x["qualifies"]),
            "owner_tasks_queued": sum(1 for x in p if x["asked"]),
        },
        "actual_sales_ledger": {
            "real_revenue": round(float(ledger.get("revenue") or 0), 2),
            "real_costs": round(abs(float(ledger.get("costs") or 0)), 2),
        },
        "learning_categories": len(learning),
        "learning": learning,
        "last_run": dict(last),
        "policy": {
            "auction_sources": False,
            "zero_spend_research": True,
            "autonomous_purchasing": False,
            "autonomous_supplier_contact": False,
            "autonomous_listing_publication": False,
            "owner_approval_required": True,
            "estimates_count_as_actual_sales": False,
        },
    }
