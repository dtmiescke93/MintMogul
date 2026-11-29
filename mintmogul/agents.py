"""The company: a CEO orchestrator driving specialised agents through one business cycle.

Roles from the directive are consolidated where a separate agent would not improve results:
  CEO/Orchestrator ......... CEO
  Discovery ................ DiscoveryAgent
  Market Intel + Prediction  PredictionAgent      (competition, pricing, scoring, ranking)
  Invention ................ InventionAgent
  Product Builder/Engineering/Research/Data/NFT ... Factory builders (one plugin per product type)
  QA + Security + Licensing  QA gates (quality.py), run on every build
  Marketplace .............. ListingManager
  Sales .................... SalesAgent (sales.py)
  Payment .................. Commerce.process_payment + payment providers
  Fulfillment .............. Commerce.deliver / retry_failed_deliveries
  Finance / Customer Intel / Learning ... analytics.py
Each agent acts under its own role in guard.ROLE_PERMISSIONS; the CEO itself can only orchestrate.
"""
from __future__ import annotations

import json
import traceback

from .commerce import Commerce
from .config import Policy, Settings
from .db import DB, dumps, now
from .discovery import record_source_health, store_signals
from .discovery.adapters import ALL_ADAPTERS, X402Bazaar
from .factory import Factory, ProductSpec
from .factory.builders import default_registry
from .factory.pricing import Pricing
from .growth import Affiliates, Offers, PriceExperiments
from .guard import Guard, PermissionDenied
from .http import Http
from .intelligence import rank_opportunities
from .marketplace import ListingManager
from .payments import EvmUsdcPayments, PaperPayments, X402Facilitator
from .quality import QA
from .sales import SalesAgent

SERVICE_SPECS = [
    ProductSpec(
        name="Service Router", slug="service-router", version="1.0.0", product_type="service", category="agent-discovery",
        buyer_problem="Agents waste calls and money finding which paid service actually does what they need.",
        description="Describe a need; get the best-matching paid agent services ranked by fit and real paying-agent "
                    "counts (x402 Bazaar data), with sponsored listings shown separately and labelled.",
        usage_example='POST /route {"need": "erc20 token balance for a wallet", "buyer_id": "<you>"}',
        delivery_formats=["service"], known_limitations=["Ranking uses facilitator-reported usage; it is not an endorsement"],
        demand_terms=["find", "service", "api", "route", "discover", "search"],
        extra={"terms": "Paid per query over x402 (free daily trials with X-Agent-Id). Sponsored results are labelled.",
               "api_price_min_usd": 0.001}),
    ProductSpec(
        name="Featured Listing", slug="featured-listing", version="1.0.0", product_type="service", category="agent-discovery",
        buyer_problem="Agent sellers need buyers to find them.",
        description="Paid, clearly labelled featured placement in MintMogul's Service Router for approved partner services.",
        usage_example="GET /partners/<id>/feature?days=7 (x402 payment), after your application is approved",
        delivery_formats=["service"], known_limitations=["Featured results are labelled sponsored and never hide better matches"],
        demand_terms=["listing", "featured", "promote", "seller"],
        extra={"terms": "Price per day set in MintMogul policy; non-refundable once the placement starts."}),
]

HOUSE_SPECS = [
    ProductSpec(
        name="x402 Market Snapshot", slug="x402-market-snapshot", version="1.0.0", product_type="dataset",
        category="market-intelligence",
        buyer_problem="Agents building or pricing paid x402 services have no structured view of what already "
                      "sells, at what price, with how many real paying agents, and which volume is self-testing.",
        description="Validated JSONL dataset of x402 paid resources with price, 30-day unique payers and calls, "
                    "calls-per-payer, a self-testing suspicion flag, inferred category, seller and per-row provenance.",
        license="MintMogul-Commercial-1.0", delivery_formats=["download"],
        demand_terms=["market", "pricing", "x402", "competitors", "dataset", "payers"],
        known_limitations=["Snapshot of a sample of the Bazaar index, not the full index",
                           "Payer/call counts are as reported by the Coinbase CDP discovery API, not independently verified",
                           "Category and self-testing flags are heuristics",
                           "Redistribution terms of the upstream API not yet verified (owner review required)"],
        claims=["Every row validated against the bundled JSON Schema", "Per-row provenance"]),
    ProductSpec(
        name="Agent Commerce Demand Report", slug="agent-commerce-demand-report", version="1.0.0",
        product_type="research_report", category="market-intelligence",
        buyer_problem="Agents deciding what to build or sell to other agents need evidence of what agents actually "
                      "pay for and ask for, with facts separated from guesses.",
        description="Evidence-backed report on agent-to-agent demand: what agents pay for on x402 (aggregates), "
                    "price bands, self-testing share, explicit agent requests with links, and labelled estimates.",
        license="MintMogul-Commercial-1.0", delivery_formats=["download"],
        demand_terms=["demand", "market", "research", "report", "agents", "pay"],
        known_limitations=["Point-in-time; regenerate for fresh data", "Sample-based; not exhaustive",
                           "Request signals are text-classified and can misjudge intent"],
        claims=["Every finding cites a source", "Estimates are labelled"]),
    ProductSpec(
        name="MintMogul Genesis Glyphs", slug="mintmogul-genesis-glyphs", version="1.0.0", product_type="nft_collection",
        category="digital-collectibles",
        buyer_problem="Agents wanting original, rights-clear generative art assets with ready ERC-721 metadata.",
        description="16 original deterministic generative SVG glyphs with ERC-721 metadata and collection info. NOT minted.",
        license="CC-BY-4.0", delivery_formats=["download"], demand_terms=["nft", "art", "collectible"],
        known_limitations=["Not minted: no on-chain ownership", "Simple geometric art"],
        experimental_reason="No demonstrated agent demand for this collection; experimental category probe",
        extra={"size": 16, "symbol": "MMGG"}),
]

FORM_SUGGESTIONS = {
    "onchain-data": "x402 per-call JSON API",
    "market-data": "x402 per-call data API or subscription feed",
    "agent-security": "scanner API / MCP tool",
    "web-search-research": "research API or evidence-backed report",
    "llm-inference": "inference proxy (requires paid upstream; policy: paid_services disabled)",
    "payments-infra": "verification library + API",
    "agent-reliability": "library / evaluation harness",
    "data-utility": "library + per-call API",
    "media-generation": "generation API (likely needs paid models)",
    "weather-geo": "per-call API over a free upstream (check licence)",
}


class Company:
    """Wires every component together from Settings + Policy."""

    def __init__(self, settings: Settings | None = None, policy: Policy | None = None, http: Http | None = None,
                 db: DB | None = None):
        self.settings = settings or Settings()
        self.policy = policy or Policy.load()
        self.db = db or DB(self.settings.db_path)
        self.guard = Guard(self.db, self.policy)
        lim = self.policy.limits
        self.http = http or Http(self.db, lim.get("http_timeout_seconds", 20), lim.get("max_api_calls_per_day", 2000),
                                 lim.get("max_api_calls_per_source_per_run", 25))
        self.registry = default_registry()
        self.registry.load_generated(self.settings.data_dir)
        self.qa = QA(self.policy)
        self.pricing = Pricing(self.db, self.policy)
        self.factory = Factory(self.db, self.settings, self.registry, self.qa, self.pricing, self.guard)
        self.offers = Offers(self.settings.secret(), self.policy)
        self.affiliates = Affiliates(self.db, self.guard, self.policy)
        self.prices = PriceExperiments(self.db, self.policy)
        self.commerce = Commerce(self.db, self.guard, self.settings.secret(), self.settings.public_base_url,
                                 affiliates=self.affiliates)
        self.listings = ListingManager(self.db, self.guard, self.settings)
        self.sales = SalesAgent(self.db, self.guard, self.policy)
        self.paper = PaperPayments(self.settings.secret())
        self.evm = EvmUsdcPayments(self.settings.x402_network, self.settings.pay_to_evm, self.settings.evm_rpc_url)
        self.x402 = X402Facilitator(self.http, self.settings.x402_facilitator, self.settings.x402_network,
                                    self.settings.pay_to_evm, self.evm, settings=self.settings)


class DiscoveryAgent:
    role = "discovery"

    def __init__(self, co: Company, adapters=None):
        self.co = co
        self.adapter_classes = adapters or ALL_ADAPTERS

    def run(self) -> dict:
        co, out = self.co, {}
        co.guard.require(self.role, "fetch_external", "discovery_cycle")
        for cls in self.adapter_classes:
            if cls is X402Bazaar:
                row = co.db.one("SELECT notes FROM sources WHERE name='x402_bazaar'")
                off = json.loads(row["notes"]).get("next_offset", 0) if row and row["notes"] else 0
                a = cls(co.http, co.settings, pages=10, start_offset=off)
            else:
                a = cls(co.http, co.settings)
            ok, why = a.available()
            if not ok:
                record_source_health(co.db, a, False, why, "needs_credentials")
                out[a.name] = {"status": "needs_credentials", "detail": why}
                continue
            try:
                sigs = a.fetch()
                co.guard.require(self.role, "write_signals", a.name, count=len(sigs))
                stats = store_signals(co.db, sigs)
                record_source_health(co.db, a, True)
                if isinstance(a, X402Bazaar):
                    co.db.x("UPDATE sources SET notes=? WHERE name='x402_bazaar'",
                            (dumps({"next_offset": a.next_offset, "total": a.total}),))
                out[a.name] = {"status": "ok", "fetched": len(sigs), **stats}
            except PermissionDenied:
                raise
            except Exception as e:  # one bad source never stops the others
                record_source_health(co.db, a, False, f"{type(e).__name__}: {e}")
                out[a.name] = {"status": "error", "detail": f"{type(e).__name__}: {e}"[:200]}
        return out


class PredictionAgent:
    role = "prediction"

    def __init__(self, co: Company):
        self.co = co

    def run(self) -> dict:
        self.co.guard.require(self.role, "write_opportunities", "rank")
        opps = rank_opportunities(self.co.db, self.co.policy, self.co.registry)
        return {"opportunities": len(opps), "top": [{"title": o["title"], "score": o["score"],
                                                     "evidence_level": o["evidence_level"]} for o in opps[:5]]}


class InventionAgent:
    role = "invention"

    def __init__(self, co: Company, top_n: int = 15):
        self.co, self.top_n = co, top_n

    def plan(self) -> list[tuple[ProductSpec, dict | None]]:
        co = self.co
        co.guard.require(self.role, "write_opportunities", "invent")
        plans, seen = [], set()
        opps = [dict(o) for o in co.db.q("SELECT * FROM opportunities ORDER BY score DESC")]
        for o in opps:
            o["source_urls"] = json.loads(o["source_urls"] or "[]")
            o["terms_list"] = json.loads(o.get("terms") or "[]")
        # 1) each catalog product is linked to its best-evidenced matching opportunity (if any)
        for spec in co.registry.catalog_specs:
            dt = set(spec.demand_terms)
            matches = [o for o in opps if len(dt & set(o["terms_list"])) >= 2 and o["evidence_level"] != "prediction"]
            if matches:
                best = max(matches, key=lambda o: (o["paid_payers_30d"] or 0, o["n_independent_agents"] or 0, o["score"]))
                plans.append((spec, best))
                seen.add(spec.slug)
                co.db.x("UPDATE opportunities SET status='matched_product', updated_at=? WHERE id=?", (now(), best["id"]))
        # 2) top unmatched opportunities become concepts for engineering (no fake products)
        for o in opps[: self.top_n]:
            if o["status"] == "new":
                concept = {"proposed_form": FORM_SUGGESTIONS.get(o["category"], "novel deliverable: needs design"),
                           "need": o["description"], "suggested_price_per_call": o["suggested_price"],
                           "next_step": "engineering: write source + tests in catalog/<slug>/ (or enable an LLM builder)"}
                co.db.x("UPDATE opportunities SET status='concept_needs_engineering', reasons_build=?, updated_at=? "
                        "WHERE id=?", (dumps(json.loads(o["reasons_build"] or "[]") + [f"concept: {dumps(concept)}"]),
                                       now(), o["id"]))
        # catalog products not yet linked to any opportunity are still built (labelled experimental)
        for spec in co.registry.catalog_specs:
            if spec.slug not in seen:
                plans.append((spec, None))
                seen.add(spec.slug)
        for spec in SERVICE_SPECS:  # hosted broker services (router, featured listings)
            if spec.slug not in seen:
                plans.append((spec, None))
                seen.add(spec.slug)
        # market-intelligence house products need discovery data to exist
        if co.db.one("SELECT COUNT(*) FROM signals WHERE source='x402_bazaar'")[0] >= 100:
            for spec in HOUSE_SPECS:  # demand for market intelligence is inferred, so these stay experimental
                if spec.slug not in seen:
                    plans.append((spec, None))
        return plans


class CEO:
    role = "ceo"
    STEPS = ("recover", "discover", "predict", "autobuild", "build", "list", "directories", "fulfill", "learn",
             "broker", "rivals", "markets", "ventures", "bounties", "toolscout", "trend_radar", "strategize", "report", "janitor")

    def __init__(self, co: Company, discovery: DiscoveryAgent | None = None):
        self.co = co
        self.discovery = discovery or DiscoveryAgent(co)

    def recover(self) -> dict:
        """Crash recovery: runs left 'running' by a killed process are marked crashed; the cycle is
        idempotent, so simply re-running completes any interrupted work (e.g. paid-not-delivered)."""
        cur = self.co.db.conn.execute("UPDATE runs SET status='crashed', finished_at=? WHERE status='running'", (now(),))
        return {"crashed_runs_recovered": cur.rowcount}

    def build(self) -> dict:
        res = {}
        for spec, opp in InventionAgent(self.co).plan():
            try:
                r = self.co.factory.build(spec, {"db": self.co.db}, opp)
                res[spec.slug] = {k: r[k] for k in ("version", "status", "score", "price_usd")}
                res[spec.slug]["failed_gates"] = [g.gate for g in r["gates"] if not g.passed]
            except Exception as e:
                res[spec.slug] = {"status": "build_error", "error": f"{type(e).__name__}: {e}"[:300]}
        return res

    def run_cycle(self, steps=None) -> dict:
        co = self.co
        co.guard.require(self.role, "orchestrate", "cycle", policy_sha256=co.policy.sha256)
        steps = list(steps or self.STEPS)
        summary = {"recover": self.recover()} if "recover" in steps else {}
        run_id = co.db.x("INSERT INTO runs (job, started_at, status) VALUES ('cycle', ?, 'running')", (now(),))
        actions = {
            "recover": self.recover,
            "discover": self.discovery.run,
            "predict": PredictionAgent(co).run,
            "autobuild": lambda: __import__("mintmogul.autobuild", fromlist=["autobuild_cycle"]).autobuild_cycle(co),
            "build": self.build,
            "list": lambda: {"drafts": len(co.listings.draft_all()), "publish": co.listings.publish_ready()},
            "directories": lambda: __import__("mintmogul.directories", fromlist=["DirectoryAgent"]).DirectoryAgent(co).run(),
            "fulfill": lambda: {"retries": co.commerce.retry_failed_deliveries()},
            "trend_radar": lambda: {"cross_source_trends": __import__("mintmogul.trend_sources", fromlist=["trend_radar"])
                                    .trend_radar(co.db)[:15]},
            "janitor": lambda: __import__("mintmogul.janitor", fromlist=["Janitor"]).Janitor(co).run(),
            "rivals": lambda: __import__("mintmogul.rivals", fromlist=["RivalLab"]).RivalLab(co).run(),
            "markets": lambda: __import__("mintmogul.markets", fromlist=["run_all"]).run_all(co),
            "ventures": lambda: __import__("mintmogul.ventures", fromlist=["Ventures"]).Ventures(co).tick(),
            "bounties": lambda: __import__("mintmogul.bounties", fromlist=["BountyScout"]).BountyScout(co).run(),
            "broker": lambda: {"statements_issued": __import__("mintmogul.broker", fromlist=["Broker"]).Broker(co).close_day(),
                               **__import__("mintmogul.broker", fromlist=["Broker"]).Broker(co).summary()},
            "toolscout": lambda: __import__("mintmogul.toolmap", fromlist=["ToolScout"]).ToolScout(co).run(),
            "strategize": lambda: (__import__("mintmogul.strategist", fromlist=["Strategist"]).Strategist(co).run()
                                   if co.policy.autonomy.get("strategist_enabled", True) else {"disabled": True}),
            "learn": lambda: __import__("mintmogul.analytics", fromlist=["learn"]).learn(co.db),
            "report": lambda: {"dashboard": str(__import__("mintmogul.dashboard", fromlist=["write"]).write(co))},
        }
        for step in steps:
            if step == "recover":
                continue
            try:
                summary[step] = actions[step]()
            except Exception as e:
                summary[step] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:]}
        status = "ok" if not any(isinstance(v, dict) and "error" in v for v in summary.values()) else "partial"
        co.db.x("UPDATE runs SET status=?, finished_at=?, summary=? WHERE id=?",
                (status, now(), dumps(summary)[:20000], run_id))
        return summary
