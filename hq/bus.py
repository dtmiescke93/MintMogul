"""Goldloop event relay: durable sale events fan out to phone notifications and n8n."""
from __future__ import annotations

from hq import outbox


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


def announce_sale(business, amount, what, event_key=None):
    """Persist a real-sale fact before attempting any external notification."""
    key = event_key or f"{business.lower()}:sale:{amount}:{what}"
    return outbox.publish(
        "commerce.sale.reconciled",
        business.lower(),
        {"business": business, "amount": round(float(amount), 2), "title": str(what)[:500]},
        key,
    )


def dispatch_pending(limit=25):
    """Deliver leased events. Failures are retried and eventually dead-lettered."""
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
                n8n.emit("sale", {"business": business, "amount": amount, "title": title, "channel": business})
            else:
                raise ValueError(f"no Goldloop handler registered for {event['event_type']}")
            if outbox.ack(event["id"], event["lease_token"]):
                delivered += 1
        except Exception as exc:
            outbox.fail(event["id"], event["lease_token"], f"{type(exc).__name__}: {exc}")
            failed += 1
    return {"delivered": delivered, "failed": failed, "outbox": outbox.stats()}
