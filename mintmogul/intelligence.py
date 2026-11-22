"""Demand intelligence: cluster signals into opportunities, score them, calibrate on outcomes.

Important distinctions kept explicit in every opportunity:
  evidence_level = 'paid_demand_observed'  - facilitator-recorded paying agents exist for this need
                 = 'evidenced'             - >= min_evidence_signals independent agents asked for it
                 = 'prediction'            - model estimate only; NOT proven demand
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from datetime import UTC, datetime

from .db import DB, dumps, now
from .text import jaccard

# Heuristic category hints. These only LABEL clusters for reporting; they never restrict what
# can be discovered (unmatched clusters get a label from their own top terms).
CATEGORY_HINTS = {
    "onchain-data": {"erc20", "wallet", "balance", "token", "transaction", "receipt", "block", "contract", "ethereum",
                     "solana", "nft", "ens", "gas", "logs", "chain"},
    "payments-infra": {"payment", "payments", "verify", "settlement", "invoice", "facilitator", "receipt", "refund"},
    "web-search-research": {"search", "web", "research", "crawl", "scrape", "news", "neural", "exa"},
    "llm-inference": {"chat", "completions", "llm", "model", "inference", "gpt", "claude"},
    "agent-security": {"injection", "security", "safe", "safety", "attack", "breach", "exploit", "sandbox", "audit"},
    "agent-reliability": {"retry", "retries", "memory", "failure", "budget", "context", "reliability", "eval"},
    "market-data": {"price", "prices", "candles", "ohlcv", "order", "book", "trades", "market", "quote", "fx"},
    "media-generation": {"image", "video", "audio", "voice", "generate", "art"},
    "data-utility": {"json", "schema", "parse", "convert", "validate", "format", "csv"},
    "weather-geo": {"weather", "forecast", "geocode", "location"},
}

RISK_TERMS = {"trading": 0.2, "advice": 0.15, "medical": 0.4, "gambling": 0.5, "personal": 0.2, "scrape": 0.2,
              "copyright": 0.3, "casino": 0.5, "kyc": 0.3, "roast": 0.05}


def categorize(term_list: list[str]) -> str:
    best, n = None, 0
    s = set(term_list)
    for cat, hints in CATEGORY_HINTS.items():
        k = len(s & hints)
        if k > n:
            best, n = cat, k
    return best or ("emerging:" + "-".join(term_list[:2]) if term_list else "uncategorized")


def cluster(rows: list[dict], threshold: float = 0.25) -> list[list[dict]]:
    clusters: list[tuple[Counter, list[dict]]] = []
    for r in rows:
        t = r["terms"][:8]
        best, bs = None, 0.0
        for i, (cent, _) in enumerate(clusters):
            sc = jaccard(t, [w for w, _ in cent.most_common(10)])
            if sc > bs:
                best, bs = i, sc
        if best is not None and bs >= threshold:
            clusters[best][0].update(t)
            clusters[best][1].append(r)
        else:
            clusters.append((Counter(t), [r]))
    return [c[1] for c in clusters]


def _fresh(ts: str) -> float:
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        days = (datetime.now(UTC) - d).days
        return math.exp(-max(days, 0) / 60)
    except (ValueError, AttributeError):
        return 0.5


def score_cluster(members: list[dict], reliab: dict, calib: dict, policy, builders, supply_index=None) -> dict:
    term_counts = Counter(w for m in members for w in m["terms"][:8])
    top = [w for w, _ in term_counts.most_common(8)]
    category = categorize(top)
    demand = [m for m in members if m["signal_type"] in ("request", "paid_usage") and not m["duplicate_of"]]
    requests = [m for m in demand if m["signal_type"] == "request"]
    paid = [m for m in demand if m["signal_type"] == "paid_usage"]
    clean_paid = [m for m in paid if not m["suspicious"]]
    supply = [m for m in members if m["signal_type"] in ("supply", "paid_usage")]
    agents = {m["author"] for m in requests if m["author"]}
    intent = max([m["intent_score"] or 0 for m in requests], default=0)
    payers = max([m["metrics"].get("unique_payers_30d", 0) for m in clean_paid], default=0)
    prices = [m["metrics"].get("price_usd") for m in paid + supply if m["metrics"].get("price_usd")]
    sellers = {m["author"] for m in supply if m["author"]}
    if supply_index:  # market-wide competition: any offering sharing >=3 of this need's core terms
        core = set(top)
        sellers |= {a for a, t in supply_index if a and len(core & t) >= 3}

    demand_score = 1 - math.exp(-(payers / 150 + 0.35 * len(agents) * max(intent, 0.3)))
    competition = 1 - math.exp(-len(sellers) / 8)
    wtp = statistics.median(prices) if prices else None

    builder = builders.best_for(top)
    btype = builder.product_type if builder else "concept"
    unit_cost = builder.unit_cost_usd if builder else 0.002
    build_cost = builder.build_cost_usd if builder else 50.0
    support = builder.support_burden if builder else 0.5
    base_price = wtp if wtp else (builder.default_price if builder else 1.0)
    price = round(max(base_price * (0.9 if competition > 0.6 else 1.0), unit_cost / max(1 - policy.commerce.get(
        "min_profit_margin", 0.5), 0.05)), 4)
    fee_rate = 0.0  # x402 facilitator settlement; marketplace fees applied per listing
    margin = (price - unit_cost - price * fee_rate) / price if price else 0
    risk = min(1.0, sum(v for k, v in RISK_TERMS.items() if k in top))
    susp_share = (len(paid) - len(clean_paid)) / len(paid) if paid else 0
    rel = statistics.mean([reliab.get(m["source"], 0.5) for m in members])
    fresh = statistics.mean([_fresh(m["created_at"] or m["fetched_at"]) for m in members])
    n_evidence = len(agents) + (1 if payers >= 10 else 0)
    confidence = round(min(0.95, rel * (0.4 + 0.6 * fresh) * (1 - math.exp(-n_evidence / 2)) * (1 - 0.6 * susp_share)), 3)
    mult = calib.get(category, 1.0)
    score = round(demand_score * max(margin, 0) * (0.3 + 0.7 * confidence) * (1 - 0.5 * competition)
                  * (1 - risk) * (1 - 0.3 * support) * mult, 4)

    if payers >= 10:
        level = "paid_demand_observed"
    elif len(agents) >= policy.commerce.get("min_evidence_signals", 2):
        level = "evidenced"
    else:
        level = "prediction"

    pro, con = [], []
    if payers:
        pro.append(f"{payers} distinct paying agents in 30d on the closest existing x402 offering")
    if agents:
        pro.append(f"{len(agents)} independent agents requested/discussed this (max intent {intent:.2f})")
    if builder:
        pro.append(f"MintMogul can build this automatically as '{btype}'")
    if margin >= policy.commerce.get("min_profit_margin", 0.5):
        pro.append(f"estimated margin {margin:.0%}")
    if competition > 0.6:
        con.append(f"crowded: {len(sellers)} existing sellers")
    if susp_share > 0.3:
        con.append(f"{susp_share:.0%} of paid-usage evidence looks like self-testing/wash activity")
    if not builder:
        con.append("no automatic builder for this product type yet (concept only)")
    if risk:
        con.append(f"legal/compliance risk terms present ({risk:.2f})")
    if level == "prediction":
        con.append("prediction only: insufficient independent evidence")
    if confidence < 0.3:
        con.append(f"low confidence {confidence}")

    evidence = sorted(demand, key=lambda m: -((m["metrics"].get("unique_payers_30d") or 0) + (m["intent_score"] or 0)))[:10]
    return {
        "cluster_key": category + ":" + "-".join(sorted(top[:3])),
        "title": f"{category}: {' / '.join(top[:4])}",
        "description": (f"Agents need {' '.join(top[:5])}. {len(requests)} request signals, "
                        f"{len(paid)} paid offerings observed, {len(supply)} competing offerings."),
        "category": category, "product_type": btype,
        "evidence": [{"source": m["source"], "url": m["url"], "title": m["title"][:140], "author": m["author"],
                      "type": m["signal_type"], "payers_30d": m["metrics"].get("unique_payers_30d"),
                      "suspicious": bool(m["suspicious"])} for m in evidence],
        "source_urls": sorted({m["url"] for m in evidence if m["url"]})[:10],
        "n_signals": len(members), "n_independent_agents": len(agents), "paid_payers_30d": payers,
        "demand_score": round(demand_score, 3), "competition_score": round(competition, 3),
        "est_build_cost": build_cost, "suggested_price": price, "expected_margin": round(margin, 3),
        "confidence": confidence, "score": score, "reasons_build": pro, "reasons_not": con,
        "evidence_level": level, "terms": [w for w, _ in term_counts.most_common(15)],
    }


def rank_opportunities(db: DB, policy, builders, min_cluster: int = 1) -> list[dict]:
    rows = []
    for r in db.q("SELECT * FROM signals WHERE duplicate_of IS NULL AND signal_type!='trend'"):
        d = dict(r)
        d["terms"] = json.loads(d["terms"] or "[]")
        d["metrics"] = json.loads(d["metrics"] or "{}")
        if d["terms"]:
            rows.append(d)
    reliab = {r["name"]: r["reliability"] for r in db.q("SELECT name, reliability FROM sources")}
    calib = {r["key"]: r["multiplier"] for r in db.q("SELECT key, multiplier FROM calibration")}
    supply_index = [(r["author"], set(r["terms"][:10])) for r in rows if r["signal_type"] in ("supply", "paid_usage")]
    out = []
    for members in cluster(rows):
        if len(members) < min_cluster:
            continue
        if not any(m["signal_type"] in ("request", "paid_usage") for m in members):
            continue  # pure supply clusters are competition data, not opportunities
        o = score_cluster(members, reliab, calib, policy, builders, supply_index)
        # noise filter: keep only clusters with real paid demand or at least one explicit request
        if o["paid_payers_30d"] < 10 and not any(m["signal_type"] == "request" for m in members):
            continue
        out.append(o)
    out.sort(key=lambda o: -o["score"])
    with db.tx():
        for o in out:
            cols = ["cluster_key", "title", "description", "category", "product_type", "evidence", "source_urls", "terms",
                    "n_signals", "n_independent_agents", "paid_payers_30d", "demand_score", "competition_score",
                    "est_build_cost", "suggested_price", "expected_margin", "confidence", "score", "reasons_build",
                    "reasons_not", "evidence_level"]
            vals = [dumps(o[c]) if isinstance(o[c], (list, dict)) else o[c] for c in cols]
            db.x(f"""INSERT INTO opportunities ({",".join(cols)}, created_at, updated_at)
                     VALUES ({",".join("?" * len(cols))}, ?, ?)
                     ON CONFLICT(cluster_key) DO UPDATE SET {",".join(f"{c}=excluded.{c}" for c in cols[1:])},
                     updated_at=excluded.updated_at""", (*vals, now(), now()))  # noqa: S608  # nosec B608 - fixed column list, bound values
        keys = [o["cluster_key"] for o in out]
        db.x(f"DELETE FROM opportunities WHERE status='new' AND cluster_key NOT IN ({','.join('?' * len(keys))})"  # noqa: S608  # nosec B608
             if keys else "DELETE FROM opportunities WHERE status='new'", keys)
    return out


def calibrate(db: DB) -> dict:
    """Compare predicted demand with realised (non-simulated) sales per category and store a
    multiplier used by future scoring. Simulated/paper orders are EXCLUDED."""
    res = {}
    for r in db.q("""SELECT o.category, AVG(o.demand_score) AS pred,
                     (SELECT COUNT(*) FROM orders ord JOIN products p ON p.id=ord.product_id
                      JOIN payments pay ON pay.order_id=ord.id AND pay.status='verified'
                      WHERE p.category=o.category AND ord.simulated=0) AS sales,
                     (SELECT COUNT(*) FROM listings l JOIN products p ON p.id=l.product_id
                      WHERE p.category=o.category AND l.status='published' AND l.marketplace!='paper') AS live
                     FROM opportunities o GROUP BY o.category"""):
        if not r["live"]:
            continue  # nothing live: no outcome data, leave prior untouched
        observed = 1 - math.exp(-r["sales"] / max(r["live"], 1))
        mult = max(0.25, min(2.0, (observed + 0.05) / ((r["pred"] or 0.05) + 0.05)))
        db.x("""INSERT INTO calibration(key,predicted,observed,samples,multiplier,updated_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET predicted=excluded.predicted, observed=excluded.observed,
                samples=excluded.samples, multiplier=excluded.multiplier, updated_at=excluded.updated_at""",
             (r["category"], r["pred"], observed, r["sales"], mult, now()))
        res[r["category"]] = mult
    return res
