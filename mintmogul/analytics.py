"""Finance, customer intelligence and learning. Every figure is split into REAL (external,
verified) vs SIMULATED (paper) — they are never summed together."""
from __future__ import annotations

from .db import DB, now
from .intelligence import calibrate


def own_addresses() -> set[str]:
    """Addresses that are MintMogul's own (payout + MINTMOGUL_OWN_ADDRESSES, comma-separated). Payments from them
    are the business paying itself (tests, monitoring, bootstrapping) and are never counted as revenue."""
    import os
    vals = [os.environ.get("MINTMOGUL_PAY_TO_EVM", "")] + os.environ.get("MINTMOGUL_OWN_ADDRESSES", "").split(",")
    return {v.strip().lower() for v in vals if v.strip()}


def finance(db: DB) -> dict:
    out = {}
    own = own_addresses()
    self_paid = sum(float(r["amount"]) for r in db.q(
        "SELECT l.amount, o.buyer_id FROM ledger l JOIN orders o ON o.id=l.order_id "
        "WHERE l.kind='revenue' AND l.simulated=0") if str(r["buyer_id"] or "").lower() in own) if own else 0.0
    for label, sim in (("real", 0), ("simulated", 1)):
        def row(kind, sim=sim):
            return float(db.one("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind=? AND simulated=?", (kind, sim))[0])
        revenue, fees, cost, refunds = row("revenue"), row("marketplace_fee"), row("delivery_cost"), row("refund")
        if sim == 0:
            revenue -= self_paid  # our own wallets paying us is not income
        commissions = row("affiliate_commission")
        spend = float(db.one("SELECT COALESCE(SUM(amount),0) FROM spend")[0]) if sim == 0 else 0.0
        out[label] = {"verified_revenue": round(revenue, 6), "marketplace_fees": round(-fees, 6),
                      "delivery_costs": round(-cost, 6), "refunds": round(-refunds, 6), "operating_spend": round(spend, 6),
                      "affiliate_commissions": round(-commissions, 6),
                      "net_profit": round(revenue + fees + cost + refunds + commissions - spend, 6),
                      "orders": db.one("SELECT COUNT(*) FROM orders WHERE simulated=?", (sim,))[0],
                      "verified_payments": db.one("SELECT COUNT(*) FROM payments WHERE status='verified' AND simulated=?",
                                                  (sim,))[0],
                      "deliveries": db.one("SELECT COUNT(*) FROM deliveries WHERE status IN ('delivered','confirmed') "
                                           "AND simulated=?", (sim,))[0],
                      "customers": db.one("SELECT COUNT(DISTINCT buyer_id) FROM orders WHERE simulated=? AND status IN "
                                          "('paid','delivered')", (sim,))[0],
                      "repeat_customers": db.one("""SELECT COUNT(*) FROM (SELECT buyer_id FROM orders WHERE simulated=?
                                                    AND status IN ('paid','delivered') GROUP BY buyer_id HAVING COUNT(*)>1)""",
                                                 (sim,))[0]}
    out["real"]["self_paid_excluded"] = round(self_paid, 6)
    return out


def product_performance(db: DB) -> list[dict]:
    rows = db.q("""SELECT p.slug, p.version, p.category, p.price_usd, p.quality_score, p.status, p.experimental,
          (SELECT COALESCE(SUM(views),0) FROM listings l WHERE l.product_id=p.id) AS views,
          (SELECT COUNT(*) FROM inquiries i WHERE i.product_id=p.id) AS inquiries,
          (SELECT COUNT(DISTINCT agent) FROM free_trials t WHERE t.slug=p.slug) AS trial_agents,
          (SELECT COUNT(*) FROM orders o WHERE o.product_id=p.id AND o.simulated=0 AND o.status IN ('paid','delivered')) AS real_sales,
          (SELECT COUNT(*) FROM orders o WHERE o.product_id=p.id AND o.simulated=1 AND o.status IN ('paid','delivered')) AS paper_sales,
          (SELECT COALESCE(SUM(amount),0) FROM ledger g WHERE g.product_id=p.id AND g.simulated=0) AS real_net,
          (SELECT COUNT(*) FROM refunds r JOIN orders o ON o.id=r.order_id WHERE o.product_id=p.id AND r.simulated=0) AS refunds,
          (SELECT COUNT(*) FROM deliveries d WHERE d.product_id=p.id AND d.status='failed_retryable') AS delivery_failures
          FROM products p ORDER BY p.slug, p.id""")
    out = []
    for r in rows:
        d = dict(r)
        d["conversion_rate"] = round(d["real_sales"] / d["inquiries"], 3) if d["inquiries"] else None
        out.append(d)
    return out


def learn(db: DB, stale_days: int = 30) -> dict:
    """Update calibration from real outcomes, flag false-positive opportunities, record lessons."""
    mult = calibrate(db)
    fp = db.q("""SELECT o.id, o.title FROM opportunities o JOIN products p ON p.opportunity_id=o.id
                 JOIN listings l ON l.product_id=p.id AND l.status='published' AND l.marketplace!='paper'
                 WHERE julianday('now') - julianday(l.updated_at) > ?
                 AND NOT EXISTS (SELECT 1 FROM orders ord WHERE ord.product_id=p.id AND ord.simulated=0
                                 AND ord.status IN ('paid','delivered'))""", (stale_days,))
    for r in fp:
        db.x("UPDATE opportunities SET status='false_positive_candidate', updated_at=? WHERE id=?", (now(), r["id"]))
    cats = db.q("""SELECT p.category, COUNT(DISTINCT o.id) AS sales, COALESCE(SUM(CASE WHEN g.kind='revenue' THEN g.amount END),0) AS rev
                   FROM products p LEFT JOIN orders o ON o.product_id=p.id AND o.simulated=0 AND o.status IN ('paid','delivered')
                   LEFT JOIN ledger g ON g.order_id=o.id AND g.simulated=0 GROUP BY p.category ORDER BY rev DESC""")
    return {"calibration": mult, "false_positive_candidates": [dict(r) for r in fp],
            "category_performance": [dict(r) for r in cats],
            "note": "learning uses real (non-simulated) outcomes only; no real sales yet means priors are unchanged"
            if not any(c["sales"] for c in cats) else ""}
