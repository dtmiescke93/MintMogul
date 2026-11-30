"""One coordinator for MIDAS physical-retail sourcing and marketplace operations.

Coordinates existing modules instead of creating duplicate agents. Research and seller
operations remain separate from MintMogul's AI-agent digital-product checkout: inventory,
payments, fulfillment, and compliance have different semantics.
"""
from __future__ import annotations

import time


def sourcing_tick(db, external_scan: bool = False) -> dict:
    """Run retail discovery -> evidence -> supplier economics -> owner-review."""
    from . import retail_ops

    result = retail_ops.run_cycle(db, external_scan=external_scan)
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
