"""Canonical Goldloop event vocabulary and source-side publisher helpers.

Events represent observed facts or approval requests, never speculative estimates.
Source engines keep their own books; this stream is for orchestration and audit handoffs.
"""
from __future__ import annotations

from typing import Any

from hq import outbox

EVENT_TYPES = frozenset({
    "commerce.demand.detected",
    "commerce.source.lead_detected",
    "commerce.source.evidence_verified",
    "commerce.product.stockout_signal",
    "commerce.product.completed_sales_verified",
    "commerce.supplier.lead_detected",
    "commerce.supplier.exact_match_verified",
    "commerce.supplier.stock_verified",
    "commerce.economics.calculated",
    "commerce.risk.screened",
    "commerce.opportunity.ranked",
    "commerce.program.discovered",
    "commerce.program.qualification_changed",
    "commerce.program.owner_task_created",
    "commerce.affiliate.commission_reconciled",
    "commerce.content.draft_ready",
    "commerce.channel.health_changed",
    "commerce.opportunity.qualified",
    "commerce.opportunity.rejected",
    "commerce.product.build_requested",
    "commerce.product.qa_passed",
    "commerce.supplier.qualified",
    "commerce.owner_approval.requested",
    "commerce.owner_approval.recorded",
    "commerce.listing.drafted",
    "commerce.listing.published",
    "commerce.order.created",
    "commerce.payment.verified",
    "commerce.fulfillment.started",
    "commerce.delivery.confirmed",
    "commerce.sale.reconciled",
    "commerce.refund.requested",
    "commerce.refund.reconciled",
    "commerce.commission.reconciled",
    "commerce.payout.reconciled",
    "commerce.outcome.learned",
    "commerce.circuit_breaker.tripped",
})


def publish_event(event_type: str, source: str, payload: dict[str, Any], event_key: str) -> int:
    """Persist an allow-listed lifecycle fact before downstream processing."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unsupported Goldloop event type: {event_type}")
    if not isinstance(payload, dict):
        raise TypeError("event payload must be a dictionary")
    return outbox.publish(event_type, source, payload, event_key)


def announce_sale(business, amount, what, event_key=None):
    """Persist one verified real-sale fact before phone/n8n delivery."""
    key = event_key or f"{business.lower()}:sale:{amount}:{what}"
    return publish_event(
        "commerce.sale.reconciled",
        business.lower(),
        {"business": business, "amount": round(float(amount), 2), "title": str(what)[:500]},
        key,
    )


def new_mintmogul_sales(db_path, last_id):
    import sqlite3
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(
            "SELECT id, ts, amount, memo FROM ledger WHERE kind='revenue' AND simulated=0 AND id>? ORDER BY id LIMIT 50",
            (last_id,),
        )]
    finally:
        con.close()


def dispatch_pending(limit=25):
    """At-least-once relay; all downstream consumers must deduplicate by event key."""
    from midas import n8n, notify

    delivered = 0
    failed = 0
    for event in outbox.claim(limit=limit):
        payload = event["payload"]
        try:
            if event["event_type"] == "commerce.sale.reconciled":
                business = payload["business"]
                amount = float(payload["amount"])
                title = str(payload.get("title") or "sale")
                notify.send(f"Sale! ${amount:.2f} ({business})", title[:120], 4, ("moneybag", "tada"))
            # n8n receives the canonical event type and original stable outbox ID.
            n8n.emit(event["event_type"], {
                **payload,
                "event_id": event["id"],
                "event_key": event["event_key"],
                "source": event["source"],
            })
            if outbox.ack(event["id"], event["lease_token"]):
                delivered += 1
        except Exception as exc:
            outbox.fail(event["id"], event["lease_token"], f"{type(exc).__name__}: {exc}")
            failed += 1
    return {"delivered": delivered, "failed": failed, "outbox": outbox.stats()}
