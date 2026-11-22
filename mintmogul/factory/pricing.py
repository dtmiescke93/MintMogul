"""Pricing: competitive price from observed paid offerings, bounded by cost and minimum margin.
Prices are per unit (download) in USDC; per-call API prices are derived separately."""
from __future__ import annotations

import json
import statistics


class Pricing:
    def __init__(self, db, policy):
        self.db, self.policy = db, policy

    def competitor_prices(self, terms: list[str]) -> list[float]:
        out = []
        for r in self.db.q("SELECT terms, metrics FROM signals WHERE source='x402_bazaar' AND suspicious=0"):
            t = set(json.loads(r["terms"] or "[]"))
            if len(t & set(terms)) >= 2:
                p = json.loads(r["metrics"] or "{}").get("price_usd")
                if p:
                    out.append(p)
        return out

    def price(self, spec, builder, opportunity=None) -> tuple[float, str]:
        min_margin = self.policy.commerce.get("min_profit_margin", 0.5)
        floor = builder.unit_cost_usd / max(1 - min_margin, 0.05)
        comp = self.competitor_prices(spec.demand_terms)
        # Downloads (whole library/dataset/report) are priced as a bundle of many API calls'
        # worth of value; anchor at 200x the median per-call price, clamped to a sane band.
        if comp:
            per_call = statistics.median(comp)
            price = min(max(per_call * 200, 1.0), 25.0)
            note = f"anchored on median per-call price ${per_call:.4f} across {len(comp)} comparable paid x402 offerings"
        elif opportunity and opportunity.get("suggested_price"):
            price = max(opportunity["suggested_price"] * 200, 1.0)
            note = "anchored on opportunity suggested price"
        else:
            price = builder.default_price
            note = "no comparable paid offerings found; builder default (experimental pricing)"
        price = round(max(price, floor), 2)
        return price, note + f"; floor ${floor:.4f} from unit cost and {min_margin:.0%} minimum margin"

    def api_call_price(self, spec) -> float:
        comp = self.competitor_prices(spec.demand_terms)
        p = statistics.median(comp) if comp else 0.005
        p *= float(getattr(spec, "api_price_multiplier", 1.0) or 1.0)  # e.g. composer products undercut by 20%
        floor = float(getattr(spec, "api_price_min_usd", 0) or (getattr(spec, "extra", None) or {}).get("api_price_min_usd", 0))
        return round(max(min(p, 0.05), 0.001, floor), 4)  # analysis products declare a higher floor
