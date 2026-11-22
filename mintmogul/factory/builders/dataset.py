"""Data products built automatically from MintMogul's own discovery data.

x402 market snapshot: one row per paid x402 resource with price, 30-day unique payers and calls,
a wash/self-test suspicion flag and an inferred category. Provenance on every row."""
from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path

import jsonschema

from ...intelligence import categorize
from .. import Builder, GateResult, ProductSpec

ROW_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["resource", "description", "price_usd", "network", "unique_payers_30d", "calls_30d",
                 "calls_per_payer", "suspected_self_testing", "category", "seller_address", "source_url", "fetched_at"],
    "additionalProperties": False,
    "properties": {
        "resource": {"type": "string", "pattern": "^https?://"},
        "description": {"type": "string"},
        "price_usd": {"type": "number", "minimum": 0},
        "network": {"type": ["string", "null"]},
        "method": {"type": ["string", "null"]},
        "unique_payers_30d": {"type": "integer", "minimum": 0},
        "calls_30d": {"type": "integer", "minimum": 0},
        "calls_per_payer": {"type": ["number", "null"], "minimum": 0},
        "suspected_self_testing": {"type": "boolean"},
        "category": {"type": "string"},
        "seller_address": {"type": "string"},
        "source_url": {"type": "string", "pattern": "^https://"},
        "fetched_at": {"type": "string"},
    },
}
SOURCE = "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"


def market_rows(db) -> list[dict]:
    rows = []
    for r in db.q("SELECT * FROM signals WHERE source='x402_bazaar' ORDER BY id"):
        m = json.loads(r["metrics"] or "{}")
        payers, calls = int(m.get("unique_payers_30d") or 0), int(m.get("calls_30d") or 0)
        rows.append({
            "resource": r["url"], "description": r["body"] or r["title"] or "",
            "price_usd": float(m.get("price_usd") or 0), "network": m.get("network"), "method": m.get("method"),
            "unique_payers_30d": payers, "calls_30d": calls,
            "calls_per_payer": round(calls / payers, 2) if payers else None,
            "suspected_self_testing": bool(r["suspicious"]),
            "category": categorize(json.loads(r["terms"] or "[]")), "seller_address": r["author"] or "",
            "source_url": SOURCE, "fetched_at": r["fetched_at"],
        })
    return rows


class X402MarketDatasetBuilder(Builder):
    product_type = "dataset"
    keywords = frozenset({"dataset", "data", "market", "pricing", "competitors", "x402", "intelligence"})
    unit_cost_usd = 0.002
    support_burden = 0.1
    default_price = 9.0
    min_rows = 100

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        rows = market_rows(ctx["db"])
        with open(out / "x402_market.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r, sort_keys=True) + "\n")
        (out / "schema.json").write_text(json.dumps(ROW_SCHEMA, indent=2))
        cats = Counter(r["category"] for r in rows)
        clean = [r for r in rows if not r["suspected_self_testing"] and r["unique_payers_30d"] > 0]
        by_cat = {}
        for c in cats:
            ps = [r["price_usd"] for r in clean if r["category"] == c and r["price_usd"] > 0]
            pay = [r["unique_payers_30d"] for r in clean if r["category"] == c]
            by_cat[c] = {"resources": cats[c], "median_price_usd": round(statistics.median(ps), 4) if ps else None,
                         "max_unique_payers_30d": max(pay) if pay else 0}
        stats = {"rows": len(rows), "suspected_self_testing": sum(r["suspected_self_testing"] for r in rows),
                 "with_paying_agents": sum(1 for r in rows if r["unique_payers_30d"] > 0),
                 "distinct_sellers": len({r["seller_address"] for r in rows}), "categories": by_cat,
                 "snapshot_from": min((r["fetched_at"] for r in rows), default=None),
                 "snapshot_to": max((r["fetched_at"] for r in rows), default=None)}
        (out / "stats.json").write_text(json.dumps(stats, indent=2, sort_keys=True))
        cat_lines = "\n".join(f"| {c} | {v['resources']} | {v['median_price_usd']} | {v['max_unique_payers_30d']} |"
                              for c, v in sorted(by_cat.items(), key=lambda kv: -kv[1]["resources"]))
        (out / "README.md").write_text(f"""# {spec.name}

{spec.description}

**Buyer problem:** {spec.buyer_problem}

## Contents
- `x402_market.jsonl`: {stats['rows']} rows, one per x402 paid resource, validated against `schema.json`
- `schema.json`: the JSON Schema (draft 2020-12) for each row
- `stats.json`: summary statistics

## Provenance
Every row comes from the public Coinbase CDP x402 discovery API (`{SOURCE}`) and records
`fetched_at`. The `unique_payers_30d` and `calls_30d` counts are as reported by that API, from
facilitator settlement records. MintMogul doesn't verify them independently. `category` is MintMogul's
own heuristic label. `suspected_self_testing` is MintMogul's flag for more than 50 calls per payer, or
trivial ping/time/uuid endpoints with more than 1,000 calls. It's a heuristic, not a finding of wrongdoing.

Snapshot window: {stats['snapshot_from']} to {stats['snapshot_to']}.

## Summary by category (rows with paying agents, excluding suspected self-testing)
| category | resources | median price (USD) | max unique payers (30d) |
|---|---|---|---|
{cat_lines}

## Usage
```python
import json
rows = [json.loads(l) for l in open("x402_market.jsonl")]
paid = [r for r in rows if r["unique_payers_30d"] >= 10 and not r["suspected_self_testing"]]
```

## Known limitations
""" + "\n".join(f"- {x}" for x in spec.known_limitations) + "\n")

    def usage(self, spec):
        return 'rows = [json.loads(l) for l in open("x402_market.jsonl")]'

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        res = []
        lines = (out / "x402_market.jsonl").read_text().splitlines()
        rows = [json.loads(line) for line in lines]
        v = jsonschema.Draft202012Validator(json.loads((out / "schema.json").read_text()))
        bad = [i for i, r in enumerate(rows) if list(v.iter_errors(r))]
        res.append(GateResult("dataset_schema_valid", not bad and bool(rows), True,
                              f"{len(bad)} invalid of {len(rows)}", 2.0))
        res.append(GateResult("dataset_min_rows", len(rows) >= self.min_rows, True, f"{len(rows)} rows (min {self.min_rows})"))
        dups = len(rows) - len({r["resource"] for r in rows})
        res.append(GateResult("dataset_no_duplicates", dups == 0, True, f"{dups} duplicate resources"))
        empty_desc = sum(1 for r in rows if not r["description"].strip())
        res.append(GateResult("dataset_completeness", empty_desc / max(len(rows), 1) < 0.1, False,
                              f"{empty_desc} rows with empty description"))
        prov = all(r["source_url"] and r["fetched_at"] for r in rows)
        res.append(GateResult("dataset_provenance", prov, True, "source_url+fetched_at on every row" if prov else "missing"))
        # Third-party data redistribution: terms of the upstream API have NOT been verified for resale.
        res.append(GateResult("licensing_third_party_data", False, False,
                              "rows are redistributed from Coinbase CDP's public API; resale terms not verified — "
                              "owner must review before publishing", 0.5))
        return res
