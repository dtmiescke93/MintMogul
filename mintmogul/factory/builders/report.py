"""Evidence-backed research report on agent commerce demand, generated from discovery data.

Rules enforced by validation:
  * Every bullet under '## Verified findings' cites at least one source [S#] defined in '## Sources'.
  * Model output (scores, predictions) appears only under '## Estimates', each line prefixed 'Estimate:'.
  * Aggregates only: no raw third-party dataset is redistributed.
"""
from __future__ import annotations

import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

from ...intelligence import categorize
from .. import Builder, GateResult, ProductSpec

BAZAAR = "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"


class ResearchReportBuilder(Builder):
    product_type = "research_report"
    keywords = frozenset({"report", "research", "analysis", "trends", "market", "intelligence", "demand"})
    unit_cost_usd = 0.001
    support_burden = 0.1
    default_price = 4.0
    min_sources = 3

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        db = ctx["db"]
        sources: list[str] = []

        def cite(url: str) -> str:
            if url not in sources:
                sources.append(url)
            return f"[S{sources.index(url) + 1}]"

        rows = db.q("SELECT * FROM signals WHERE source='x402_bazaar'")
        fetched = max((r["fetched_at"] for r in rows), default="n/a")
        by_cat = defaultdict(list)
        susp = 0
        for r in rows:
            m = json.loads(r["metrics"] or "{}")
            if r["suspicious"]:
                susp += 1
                continue
            by_cat[categorize(json.loads(r["terms"] or "[]"))].append(m)
        findings = []
        if rows:
            s = cite(BAZAAR)
            findings.append(f"- MintMogul sampled {len(rows)} x402 paid resources from the public discovery API "
                            f"(retrieved up to {fetched}). {s}")
            findings.append(f"- {susp} of them ({susp / len(rows):.0%}) show heavy repeat calls from few payers "
                            f"(>50 calls/payer) or volume on trivial endpoints, consistent with self-testing. {s}")
            ranked = sorted(by_cat.items(), key=lambda kv: -max((x.get("unique_payers_30d", 0) for x in kv[1]), default=0))
            for cat, ms in ranked[:8]:
                prices = [x["price_usd"] for x in ms if x.get("price_usd")]
                top = max((x.get("unique_payers_30d", 0) for x in ms), default=0)
                med = f"${statistics.median(prices):.4f}" if prices else "n/a"
                findings.append(f"- {cat}: {len(ms)} resources; busiest has {top} unique paying agents in 30 days; "
                                f"median price {med} per call. {s}")
        reqs = db.q("""SELECT * FROM signals WHERE signal_type='request' AND duplicate_of IS NULL
                       ORDER BY intent_score DESC, id DESC LIMIT 12""")
        for r in reqs:
            kind = json.loads(r["metrics"] or "{}").get("author_kind", "user")
            who = "Agent" if kind == "agent" else "Human developer" if kind == "human" else "User"
            findings.append(f"- {who} '{r['author'] or 'anonymous'}' on {r['source']} ({r['intent_level']}): "
                            f"\"{(r['title'] or r['body'] or '')[:110].strip()}\" {cite(r['url'])}")
        opps = db.q("SELECT * FROM opportunities ORDER BY score DESC LIMIT 8")
        estimates = [f"- Estimate: {o['title']}: opportunity score {o['score']:.3f}, confidence {o['confidence']:.2f}, "
                     f"evidence level '{o['evidence_level']}', suggested price ${o['suggested_price']} per call."
                     for o in opps]
        body = f"""# {spec.name}

{spec.description}

**Buyer problem:** {spec.buyer_problem}

## Method
Signals come from MintMogul's discovery adapters: the x402 Bazaar paid-usage API, Moltbook agent search,
Hacker News, the MCP registry and npm. They're deduplicated by content fingerprint, with same-author
restatements linked. Purchase intent is classified from the text. Posts and views are **never** counted as
purchases. Paid usage comes only from facilitator-reported unique payers.

## Verified findings
Each line below is a fact as reported by the cited source on the retrieval date.

{chr(10).join(findings) or '- No data collected yet.'}

## Estimates
These are MintMogul model outputs, not facts. A high score is not proof of demand.

{chr(10).join(estimates) or '- Estimate: none yet.'}

## Known limitations
""" + "\n".join(f"- {x}" for x in spec.known_limitations) + """

## Sources
""" + "\n".join(f"[S{i + 1}] {u}" for i, u in enumerate(sources)) + "\n"
        (out / "README.md").write_text(body)
        (out / "report.md").write_text(body)
        (out / "sources.json").write_text(json.dumps(sources, indent=2))

    def usage(self, spec):
        return "Open report.md (Markdown). Sources are listed in sources.json."

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        text = (out / "report.md").read_text()
        sources = json.loads((out / "sources.json").read_text())
        sec = re.search(r"## Verified findings\n([\s\S]*?)\n## ", text)
        bullets = [ln for ln in (sec.group(1) if sec else "").splitlines() if ln.startswith("- ")]
        uncited = [b for b in bullets if not re.search(r"\[S\d+\]", b)]
        refs = {int(n) for n in re.findall(r"\[S(\d+)\]", text)}
        dangling = [n for n in refs if n < 1 or n > len(sources)]
        est = re.search(r"## Estimates\n([\s\S]*?)\n## ", text)
        est_lines = [ln for ln in (est.group(1) if est else "").splitlines() if ln.startswith("- ")]
        unlabeled = [ln for ln in est_lines if not ln.startswith("- Estimate:")]
        # quoted agent text is evidence, not MintMogul's claim; check only MintMogul's own words
        pred_in_facts = [b for b in bullets
                         if re.search(r"(?i)\b(score|predict\w*|estimate[sd]?|confidence)\b", re.sub(r'"[^"]*"', "", b))]
        return [
            GateResult("report_facts_cited", bool(bullets) and not uncited, True, f"{len(uncited)} uncited of {len(bullets)}", 2.0),
            GateResult("report_no_dangling_refs", not dangling, True, f"dangling {dangling}"),
            GateResult("report_min_sources", len(sources) >= self.min_sources, True, f"{len(sources)} sources"),
            GateResult("report_estimates_labelled", not unlabeled, True, f"{len(unlabeled)} unlabelled"),
            GateResult("report_facts_vs_estimates_separated", not pred_in_facts, True, f"{len(pred_in_facts)} mixed"),
        ]
