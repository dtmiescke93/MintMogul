"""Bayesian decision layer.

Instead of reacting to noisy raw ROAS (one lucky sale looks like a winner, one
unlucky day kills a good product) every product carries a posterior belief:

    conversion rate  ~ Gamma(prior from avenue + what the brain learned  +  observed orders/clicks)
    profit-ROAS      = cvr * gross_profit_per_order / cost_per_click

From that it computes P(profitable) and P(winner), and the allocator samples
from it (Thompson sampling) to split the ad budget.
"""
import json
import math
import random

from . import avenues

DIM_RETURNS_K = 60.0   # budget scale at which CPC rises ~41% (diminishing returns)


def _gamma(rng, shape, rate):
    return rng.gammavariate(max(shape, 1e-3), 1.0 / max(rate, 1e-9))


def binomial(rng, n, p):
    n = int(n)
    if n <= 0 or p <= 0:
        return 0
    p = min(1.0, p)
    if n < 300:
        return sum(1 for _ in range(n) if rng.random() < p)
    mu, sd = n * p, math.sqrt(n * p * (1 - p))
    return max(0, min(n, int(round(rng.gauss(mu, sd)))))


def unit_economics(p):
    """Gross profit per order and the list price used, from observed data or the avenue profile."""
    prof = avenues.AVENUES.get(p["avenue"], avenues.AVENUES["digital_products"])
    d = json.loads(p.get("data") or "{}") if isinstance(p.get("data"), str) else (p.get("data") or {})
    cogs = d.get("cogs_total", 0)
    if p.get("orders", 0) >= 3 and p.get("revenue", 0) > 0:
        return max(0.01, (p["revenue"] - cogs) / p["orders"])
    price = p.get("price") or sum(prof["price"]) / 2 or 1
    if "commission" in prof:
        return price * sum(prof["commission"]) / 2
    return max(0.01, price - (p.get("unit_cost") or prof["unit_cost"]) - price * prof["fee_pct"])


def posterior(p, prior_lift=1.0, rng=None, n=300):
    """Returns dict(mean, p_profitable, p_winner, samples) for profit-ROAS at the current budget."""
    rng = rng or random
    prof = avenues.AVENUES.get(p["avenue"], avenues.AVENUES["digital_products"])
    d = json.loads(p.get("data") or "{}") if isinstance(p.get("data"), str) else (p.get("data") or {})
    paid_clicks = d.get("paid_clicks", p.get("clicks", 0))
    spend = p.get("spend", 0) or 0
    if p["avenue"] == "content_monetization" or not prof["base_cvr"]:
        # revenue-per-dollar with shrinkage toward break-even
        obs = (p.get("revenue", 0) / spend) if spend > 1 else 0.8
        w = min(1.0, spend / 40)
        m = w * obs + (1 - w) * 0.8
        samples = [max(0.0, rng.gauss(m, 0.6 * (1 - w) + 0.15)) for _ in range(n)]
    else:
        m0 = prof["base_cvr"] * 0.6 * max(0.3, min(2.5, prior_lift))
        a0 = 1.0   # weak prior: a handful of real orders outweighs it
        b0 = a0 / m0
        orders = d.get("paid_orders", p.get("orders", 0))
        cpc = (spend / paid_clicks) if paid_clicks > 5 and spend > 0 else prof["base_cpc"]
        g = unit_economics(p)
        samples = [_gamma(rng, a0 + orders, b0 + paid_clicks) * g / max(cpc, 0.01) for _ in range(n)]
    samples.sort()
    mean = sum(samples) / n
    return {"mean": round(mean, 3), "p_profitable": round(sum(s > 1.0 for s in samples) / n, 3),
            "p_winner_fn": lambda thr: sum(s > thr for s in samples) / n,
            "lo": round(samples[int(n * 0.1)], 3), "hi": round(samples[int(n * 0.9)], 3), "samples": samples}


def marginal_roas(roas_at_current, current_budget, b):
    """Marginal profit-ROAS of the next dollar at budget b, given ROAS observed at current_budget,
    under CPC growing with sqrt(1 + b/K)."""
    k = DIM_RETURNS_K
    s0 = roas_at_current * math.sqrt(1 + current_budget / k)
    return s0 * (1 + b / (2 * k)) / (1 + b / k) ** 1.5


def ctr_sample(rng, clicks, impressions, prior=(1.0, 80.0)):
    return rng.betavariate(prior[0] + clicks, prior[1] + max(0, impressions - clicks))
