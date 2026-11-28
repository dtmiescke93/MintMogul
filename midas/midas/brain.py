"""The learning brain: remembers what wins and steers every future decision.

Each finished test (killed or promoted) updates win statistics for its avenue,
niche, product type and price band. New ideas are scored with those learned
lifts, the offline idea generator samples from them (Thompson sampling), and
the Bayesian priors for new products start from them. It gets sharper with
every product it tests.
"""
import json
import random
import time

DIMS = ("avenue", "niche", "ptype", "price_band")


def ptype_of(title):
    t = title.split(" for ")[0].split(" in ")[0].split(" (")[0].split(" #")[0]
    return t.strip().lower()[:60]


def price_band(price):
    p = float(price or 0)
    for hi, name in ((10, "<$10"), (25, "$10-25"), (50, "$25-50"), (100, "$50-100")):
        if p < hi:
            return name
    return "$100+"


def keys_for(p):
    return {"avenue": p.get("avenue"), "niche": (p.get("niche") or "").lower() or None,
            "ptype": ptype_of(p.get("name") or p.get("title") or ""), "price_band": price_band(p.get("price") or p.get("est_price"))}


def record(db, product, won, profit):
    d = json.loads(product.get("data") or "{}")
    if d.get("learned"):
        return
    for dim, key in keys_for(product).items():
        if not key:
            continue
        db.x("""INSERT INTO learnings(dim,key,n,wins,spend,profit,updated) VALUES(?,?,1,?,?,?,?)
                ON CONFLICT(dim,key) DO UPDATE SET n=n+1, wins=wins+excluded.wins, spend=spend+excluded.spend,
                profit=profit+excluded.profit, updated=excluded.updated""",
             (dim, key, 1.0 if won else 0.0, product.get("spend", 0), profit, time.time()))
    d["learned"] = "win" if won else "loss"
    db.update("products", product["id"], data=d)


def _global(db):
    r = db.one("SELECT COALESCE(SUM(n),0) n, COALESCE(SUM(wins),0) w FROM learnings WHERE dim='avenue'")
    return (r["w"] + 1) / (r["n"] + 8)   # weak prior ~ 1 in 8


def lift(db, item):
    """Multiplicative score adjustment from everything learned. 1.0 = no evidence."""
    base = _global(db)
    total, cnt = 0.0, 0
    for dim, key in keys_for(item).items():
        if not key:
            continue
        r = db.one("SELECT n, wins FROM learnings WHERE dim=? AND key=?", (dim, key))
        if not r:
            continue
        alpha = 4.0   # shrink small samples toward the base rate
        rate = (r["wins"] + alpha * base) / (r["n"] + alpha)
        total += rate / base
        cnt += 1
    if not cnt:
        return 1.0
    return max(0.5, min(1.8, total / cnt))


def thompson_pick(db, dim, options, rng=None):
    rng = rng or random
    rows = {r["key"]: r for r in db.q("SELECT key, n, wins FROM learnings WHERE dim=?", (dim,))}
    best, best_v = None, -1
    for o in options:
        r = rows.get(o.lower() if isinstance(o, str) else o)
        a, b = (r["wins"] + 1, r["n"] - r["wins"] + 7) if r else (1, 7)
        v = rng.betavariate(a, max(b, 0.5))
        if v > best_v:
            best, best_v = o, v
    return best


def summary(db):
    out = {}
    base = _global(db)
    for dim in DIMS:
        rows = db.q("SELECT key, n, wins, spend, profit FROM learnings WHERE dim=? AND n>=1", (dim,))
        for r in rows:
            r["win_rate"] = round(r["wins"] / r["n"], 3) if r["n"] else 0
            r["lift"] = round(max(0.5, min(1.8, ((r["wins"] + 4 * base) / (r["n"] + 4)) / base)), 2)
            r["profit"] = round(r["profit"], 2)
            r["spend"] = round(r["spend"], 2)
        rows.sort(key=lambda r: (-r["lift"], -r["n"]))
        out[dim] = rows
    tested = db.one("SELECT COALESCE(SUM(n),0) n, COALESCE(SUM(wins),0) w FROM learnings WHERE dim='avenue'")
    cr = db.q("""SELECT platform, angle, SUM(impressions) imp, SUM(clicks) clk, SUM(orders) ord, SUM(spend) spend
                 FROM creatives WHERE impressions>0 GROUP BY platform, angle""")
    plat, ang = {}, {}
    for r in cr:
        for bucket, k in ((plat, r["platform"]), (ang, r["angle"])):
            x = bucket.setdefault(k, {"key": k, "imp": 0, "clk": 0, "ord": 0, "spend": 0})
            for f in ("imp", "clk", "ord", "spend"):
                x[f] += r[f] or 0
    for bucket in (plat, ang):
        for x in bucket.values():
            x["ctr"] = round(x["clk"] / x["imp"], 4) if x["imp"] else 0
            x["cpa"] = round(x["spend"] / x["ord"], 2) if x["ord"] else None
    out["platform"] = sorted(plat.values(), key=lambda x: -x["ctr"])
    out["angle"] = sorted(ang.values(), key=lambda x: -x["ctr"])
    out["tests"] = tested["n"]
    out["wins"] = tested["w"]
    out["base_rate"] = round(base, 3)
    return out
