"""Weekly scorecard to the owner's phone: what sold, which niches to grow, which to drop.

Rule from the owner's plan: a niche with no real sale in 3 weeks (and at least 3 weeks live) gets dropped;
anything selling gets more products and pins. Real money only (simulated rows are ignored).
"""
import time

DAY = 86400


def build(db, now=None):
    now = now or time.time()
    rows = db.q("""SELECT p.id, COALESCE(NULLIF(p.niche,''), p.avenue) niche, p.created,
                          COALESCE(SUM(CASE WHEN l.kind='revenue' AND l.simulated=0 AND l.ts>=? THEN l.amount END),0) week,
                          COALESCE(SUM(CASE WHEN l.kind='revenue' AND l.simulated=0 AND l.ts>=? THEN l.amount END),0) three_weeks
                   FROM products p LEFT JOIN ledger l ON l.product_id=p.id
                   GROUP BY p.id""", (now - 7 * DAY, now - 21 * DAY))
    niches = {}
    for r in rows:
        n = niches.setdefault(r["niche"] or "other", {"week": 0.0, "three_weeks": 0.0, "products": 0, "oldest": now})
        n["week"] += r["week"] or 0
        n["three_weeks"] += r["three_weeks"] or 0
        n["products"] += 1
        n["oldest"] = min(n["oldest"], r["created"] or now)
    grow = sorted((k for k, v in niches.items() if v["three_weeks"] > 0), key=lambda k: -niches[k]["three_weeks"])
    drop = sorted(k for k, v in niches.items() if v["three_weeks"] == 0 and now - v["oldest"] >= 21 * DAY)
    total = round(sum(v["week"] for v in niches.values()), 2)
    return {"revenue_7d": total, "grow": grow[:5], "drop": drop[:10], "niches": len(niches)}


def send(db):
    from . import notify
    s = build(db)
    try:                                   # every source + the total for all together (commissions included)
        from . import earnings
        lines = earnings.report(db, days=7)["text"].splitlines()
    except Exception:
        lines = [f"Sales this week: ${s['revenue_7d']:.2f}"]
    if s["grow"]:
        lines.append("Grow: " + ", ".join(s["grow"]))
    if s["drop"]:
        lines.append("Drop (no sales in 3 weeks): " + ", ".join(s["drop"]))
    if not s["grow"] and not s["drop"]:
        lines.append("Too early to call any niche yet.")
    notify.send("Weekly scorecard", "\n".join(lines)[:900], 3, ("bar_chart",))
    db.set_setting("last_scorecard", s)
    return s
