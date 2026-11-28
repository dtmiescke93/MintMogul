"""Portfolio budget allocator (Thompson sampling with diminishing returns).

Every cycle it re-splits the whole daily ad cap:
  1. Manual budgets you locked are honoured first.
  2. An exploration pool (explore_share of the cap) funds new product tests.
  3. The rest goes, one dollar at a time, to whichever product's *sampled*
     marginal profit-ROAS for the next dollar is highest, and only while that
     next dollar is expected to be profitable. Sampling (not averages) means
     uncertain products still get tried, while proven winners take the bulk.
Hard limits: total cap, per-product max, max share per product, and a max
change per cycle so budgets move smoothly (platform learning phases hate jumps).
"""
import random

from . import stats


def allocate(products, posts, s, cap, rng=None):
    """products: list of dicts (testing/winner/scaling). posts: id -> posterior.
    Returns id -> new daily budget."""
    rng = rng or random
    out = {}
    remaining = cap
    # 1) manual locks
    for p in products:
        if p.get("budget_mode") == "manual":
            out[p["id"]] = min(p["daily_budget"], remaining)
            remaining -= out[p["id"]]
    auto = [p for p in products if p["id"] not in out]
    max_share = s["max_product_share"] * cap
    step = s["scale_step"]

    def limits(p):
        cur = p["daily_budget"] or 0
        hi = max(cur * (1 + step), cur + s["default_test_budget"])
        lo = cur * (1 - step) if cur > 2 else 0
        pmax = p.get("max_budget")
        hi = min(hi, max_share, pmax if pmax else hi)
        return lo, hi

    # 2) exploration: tests with too little evidence get a test budget
    explore = cap * s["explore_share"]
    tests = [p for p in auto if p["status"] == "testing"]
    tests.sort(key=lambda p: -posts[p["id"]]["mean"])
    for p in tests:
        if posts[p["id"]]["p_profitable"] < 1 - s["kill_confidence"] and p["spend"] >= s["kill_after_spend"] * 0.6:
            out[p["id"]] = 0.0
            continue
        want = min(s["default_test_budget"], limits(p)[1])
        give = min(want, explore, remaining)
        out[p["id"]] = round(give, 2)
        explore -= give
        remaining -= give

    # 3) exploitation: greedy $1 increments by sampled marginal ROAS
    exploit = [p for p in auto if p["status"] in ("winner", "scaling")]
    # tests with strong posteriors may also receive exploit money
    exploit += [p for p in tests if posts[p["id"]]["p_profitable"] > 0.7 and out.get(p["id"], 0) > 0]
    draws, budget, bounds = {}, {}, {}
    for p in exploit:
        smp = posts[p["id"]]["samples"]
        draws[p["id"]] = smp[rng.randrange(len(smp))]
        lo, hi = limits(p)
        budget[p["id"]] = out.get(p["id"], 0.0)
        bounds[p["id"]] = (lo, hi)
    unit = max(0.5, cap / 200)
    while remaining >= unit and exploit:
        best, best_m = None, 1.0   # only fund dollars expected to be profitable
        for p in exploit:
            pid = p["id"]
            if budget[pid] + unit > bounds[pid][1]:
                continue
            m = stats.marginal_roas(draws[pid], max(p["daily_budget"], 1), budget[pid] + unit / 2)
            if m > best_m:
                best, best_m = pid, m
        if best is None:
            break
        budget[best] += unit
        remaining -= unit
    for p in exploit:
        pid = p["id"]
        lo = bounds[pid][0]
        # keep a winner's floor only if it is still likely profitable
        floor = lo if posts[pid]["p_profitable"] > 0.5 else 0
        need = max(0, floor - budget[pid])
        add = min(need, remaining)
        budget[pid] += add
        remaining -= add
        out[pid] = round(budget[pid], 2)
    # 4) aggression: money winners can't use profitably goes back into testing more products
    if remaining > 0.5:
        for p in tests:
            if remaining <= 0.5:
                break
            cur = out.get(p["id"], 0.0)
            if posts[p["id"]]["p_profitable"] < 1 - s["kill_confidence"] and p["spend"] >= s["kill_after_spend"] * 0.6:
                continue
            want = max(0.0, min(s["default_test_budget"], limits(p)[1]) - cur)
            give = min(want, remaining)
            out[p["id"]] = round(cur + give, 2)
            remaining -= give
    for p in auto:
        out.setdefault(p["id"], 0.0)
    return out
