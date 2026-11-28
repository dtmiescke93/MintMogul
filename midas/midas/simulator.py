"""Market simulator (SIMULATION mode and the Lab).

A deliberately hard, realistic market so strategies that win here have a real
chance outside:
  - heavy-tailed product appeal: most products lose, a few explode
  - every ad creative has hidden quality; platforms differ in CPC and buyer intent,
    and each product fits some platforms better than others
  - diminishing returns: bigger budgets reach colder audiences at higher CPC
  - creative fatigue and audience saturation over time
  - price elasticity, so price tests have real trade-offs
  - organic traffic that builds slowly for content-led avenues
Every simulated dollar is flagged simulated=1 and labelled in the dashboard.
"""
import json
import math
import random

from . import avenues, organic, stats

MARKET_EFFICIENCY = 0.9
PLATFORMS = {  # cpc multiplier, conversion multiplier, base CTR
    "meta": (1.0, 1.0, 0.014),
    "tiktok": (0.7, 0.8, 0.011),
    "pinterest": (0.65, 0.85, 0.009),
    "google": (1.5, 1.55, 0.035),
}


def ensure_hidden(product, rng):
    d = json.loads(product.get("data") or "{}") if isinstance(product.get("data"), str) else dict(product.get("data") or {})
    if "appeal" not in d:
        base = d.get("score", 0.5)
        d["appeal"] = max(0.03, min(3.0, rng.lognormvariate(-1.05 + base * 0.7, 0.75)))
        d["organic"] = rng.random()
        d["elasticity"] = rng.uniform(0.4, 2.2)
        d["fit"] = {k: rng.lognormvariate(0, 0.35) for k in PLATFORMS}
        d["age"] = 0
    d.setdefault("cq", {})
    return d


def creative_quality(d, cid, rng, parent_q=None):
    k = str(cid)
    if k not in d["cq"]:
        if parent_q is not None:   # bred from a winner: inherits quality with mutation
            d["cq"][k] = max(0.2, min(3.0, parent_q * rng.lognormvariate(0.05, 0.25)))
        else:
            d["cq"][k] = max(0.2, min(3.0, rng.lognormvariate(-0.1, 0.45)))
    return d["cq"][k]


def simulate_day(product, creatives, shares, rng=None, price_test=None, cycle=0):
    """product: row; creatives: live creative rows; shares: creative id -> share of paid budget.
    Returns totals, per-creative stats, per-price-arm stats and updated hidden data."""
    rng = rng or random
    prof = avenues.AVENUES[product["avenue"]]
    d = ensure_hidden(product, rng)
    d["age"] = d.get("age", 0) + 1
    age = d["age"]
    fatigue = max(0.5, 1 - age * 0.006)
    appeal = d["appeal"] * fatigue
    budget = product["daily_budget"] or 0
    price = product["price"] or 0
    per_cr, arms = {}, {"A": {"clicks": 0, "orders": 0, "revenue": 0.0}, "B": {"clicks": 0, "orders": 0, "revenue": 0.0}}
    tot = {"spend": 0.0, "revenue": 0.0, "cogs": 0.0, "orders": 0, "clicks": 0, "impressions": 0,
           "paid_clicks": 0, "paid_orders": 0}

    def sell(n_clicks, cvr_mult):
        """Convert clicks into orders/revenue, splitting traffic across price arms if testing."""
        orders = rev = 0
        if product["avenue"] == "content_monetization":
            views = n_clicks * 6   # a promoted view/click leads to a few organic follow-on views
            return 0, round(views / 1000 * rng.uniform(*prof["rpm"]) * (1 - prof["fee_pct"]), 2)
        # higher prices convert worse: real buyers are price sensitive
        ref = prof["price"][0] + (prof["price"][1] - prof["price"][0]) * 0.3
        price_pen = min(1.3, (ref / price) ** 0.8) if price and ref else 1.0
        base_cvr = prof["base_cvr"] * MARKET_EFFICIENCY * appeal * cvr_mult * price_pen
        if price_test:
            half = n_clicks // 2
            for arm, n, pr in (("A", n_clicks - half, price), ("B", half, price_test)):
                cvr = base_cvr * (pr / price) ** (-d["elasticity"]) if price else base_cvr
                o = stats.binomial(rng, n, cvr * rng.uniform(0.75, 1.25))
                r = o * (pr * sum(prof["commission"]) / 2 if "commission" in prof else pr)
                arms[arm]["clicks"] += n
                arms[arm]["orders"] += o
                arms[arm]["revenue"] += r
                orders += o
                rev += r
            return orders, rev
        o = stats.binomial(rng, n_clicks, base_cvr * rng.uniform(0.75, 1.25))
        r = o * (price * sum(prof["commission"]) / 2 if "commission" in prof else price)
        if product["avenue"] in ("saas_micro_tools", "memberships_newsletters"):
            r *= 3   # subscriptions: ~3 months average retention per signup
        return o, r

    # ---- paid traffic, split across creatives (each on its platform)
    dim = math.sqrt(1 + budget / stats.DIM_RETURNS_K)
    for c in creatives:
        b = budget * shares.get(c["id"], 0)
        if b <= 0:
            continue
        cpc_m, cvr_m, base_ctr = PLATFORMS.get(c["platform"], PLATFORMS["meta"])
        q = creative_quality(d, c["id"], rng) * (1.35 if c.get("video") else 1.0)   # real video ads outperform statics
        cfat = max(0.45, 1 - (c.get("impressions") or 0) / 400000)   # creative wear-out
        fit = d["fit"].get(c["platform"], 1.0)
        cpc = max(0.05, prof["base_cpc"]) * cpc_m * dim * rng.uniform(0.8, 1.25) / max(0.5, min(1.8, (appeal * q * fit) ** 0.35))
        clicks = int(b / max(cpc, 0.01))
        ctr = max(0.002, base_ctr * q * cfat * fit ** 0.5 * min(1.6, appeal ** 0.4))
        imps = int(clicks / ctr) if clicks else int(b * 60)
        orders, rev = sell(clicks, cvr_m * q ** 0.3 * fit ** 0.5)
        spend = round(clicks * cpc, 2) if clicks else round(b, 2)
        per_cr[c["id"]] = {"impressions": imps, "clicks": clicks, "orders": orders, "spend": spend, "revenue": round(rev, 2)}
        for k, v in (("spend", spend), ("revenue", rev), ("orders", orders), ("clicks", clicks), ("impressions", imps),
                     ("paid_clicks", clicks), ("paid_orders", orders)):
            tot[k] += v

    # ---- organic traffic: generated by the assets the organic engine created (listings, posts, articles...)
    organic.state(d)
    tot["organic_revenue"] = 0.0
    partner_cost = 0.0
    visitors = tot["clicks"]
    for ch, n in organic.traffic(product, d, cycle, rng, appeal).items():
        o, r = sell(n, organic.CHANNELS[ch]["intent"] * (0.25 + 0.6 * d["organic"]))
        st = d["org_stats"].setdefault(ch, {"actions": 0, "clicks": 0, "orders": 0, "revenue": 0.0})
        st["clicks"] += n
        st["orders"] += o
        st["revenue"] = round(st["revenue"] + r, 2)
        if ch == "partners":
            partner_cost += r * organic.PARTNER_COMMISSION
        tot["organic_revenue"] += r
        tot["orders"] += o
        tot["revenue"] += r
        tot["clicks"] += n
        tot["impressions"] += n * 25
        visitors += n
    d["subs"] = d.get("subs", 0) + int(visitors * 0.02 + rng.random())   # opt-in rate of visitors

    if product["avenue"] not in ("affiliate", "content_monetization", "social_commerce_affiliate"):
        tot["cogs"] = round(tot["orders"] * (product["unit_cost"] or 0) + tot["revenue"] * prof["fee_pct"], 2)
    tot["cogs"] = round(tot["cogs"] + partner_cost, 2)
    tot = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in tot.items()}
    return {**tot, "per_creative": per_cr, "arms": arms if price_test else None, "data": d}
