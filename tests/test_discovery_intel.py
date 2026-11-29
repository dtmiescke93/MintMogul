import json

from mintmogul.agents import DiscoveryAgent, PredictionAgent
from mintmogul.discovery import Signal, store_signals
from mintmogul.discovery.adapters import X402Bazaar
from mintmogul.intelligence import calibrate
from mintmogul.text import classify_intent

from .conftest import bazaar_item


def test_intent_classification():
    assert classify_intent("I would pay for an agent that verifies receipts")[0] == "explicit_buy"
    assert classify_intent("Is there an MCP server for invoices?")[0] == "request"
    assert classify_intent("nice weather today")[0] == "discussion"
    # human consumer intent without any agent context is not agent demand
    assert classify_intent("I would pay for a better search engine", require_agent_context=True)[0] == "discussion"


def test_exact_and_near_duplicates(co):
    s = Signal("moltbook", "a1", "u", "Looking for a tool that verifies receipts", "I would pay for receipt checks",
               author="agentX", metrics={"author_kind": "agent"})
    assert store_signals(co.db, [s])["new"] == 1
    assert store_signals(co.db, [s])["seen"] == 1  # same id again: no new row
    s2 = Signal("moltbook", "a2", "u2", "Looking for a tool that verifies receipts", "I would pay for receipt checks",
                author="agentX", metrics={"author_kind": "agent"})
    assert store_signals(co.db, [s2])["near_duplicate"] == 1
    assert co.db.one("SELECT COUNT(*) FROM signals WHERE duplicate_of IS NULL")[0] == 1


def test_evidence_stored_with_provenance(co):
    DiscoveryAgent(co).run()
    r = co.db.one("SELECT * FROM signals WHERE source='moltbook' LIMIT 1")
    assert r["url"].startswith("https://www.moltbook.com/post/") and r["author"] and r["fetched_at"]


def test_posts_are_never_purchases(co):
    DiscoveryAgent(co).run()
    # moltbook/hn posts can be requests, never paid_usage
    assert co.db.one("SELECT COUNT(*) FROM signals WHERE source IN ('moltbook','hackernews') "
                     "AND signal_type='paid_usage'")[0] == 0


def test_wash_trading_flagged():
    s = X402Bazaar.to_signal(bazaar_item(1, payers=100, calls=55000, path="ping", desc="Health check ping"))
    assert s.suspicious
    assert not X402Bazaar.to_signal(bazaar_item(2, payers=500, calls=900)).suspicious


def test_source_failure_isolated(make_company):
    co = make_company(down=("moltbook",))
    out = DiscoveryAgent(co).run()
    assert out["moltbook"]["status"] == "error" and out["x402_bazaar"]["status"] == "ok"
    assert co.db.one("SELECT status FROM sources WHERE name='moltbook'")["status"] == "error"
    assert "github_issues" not in out  # owner rule: no GitHub data source is ever polled


def test_scoring_and_ranking(co):
    DiscoveryAgent(co).run()
    out = PredictionAgent(co).run()
    assert out["opportunities"] >= 1
    o = co.db.one("SELECT * FROM opportunities ORDER BY score DESC LIMIT 1")
    for f in ("description", "evidence", "source_urls", "demand_score", "competition_score", "est_build_cost",
              "suggested_price", "expected_margin", "confidence", "reasons_build", "reasons_not"):
        assert o[f] is not None, f
    assert json.loads(o["evidence"]) and json.loads(o["source_urls"])
    # suspicious ping volume must not create paid-demand evidence
    for r in co.db.q("SELECT * FROM opportunities"):
        ev = json.loads(r["evidence"])
        if all(e["suspicious"] for e in ev if e["type"] == "paid_usage") and r["n_independent_agents"] == 0:
            assert r["evidence_level"] != "paid_demand_observed"


def test_prediction_not_confused_with_demand(co):
    s = Signal("moltbook", "solo", "u", "Wish there was an API for poems about turnips", "wish there was an api",
               author="lonely", metrics={"author_kind": "agent"})
    store_signals(co.db, [s])
    PredictionAgent(co).run()
    r = co.db.one("SELECT * FROM opportunities WHERE title LIKE '%turnip%'")
    assert r["evidence_level"] == "prediction"
    assert any("prediction only" in x for x in json.loads(r["reasons_not"]))


def test_calibration_ignores_simulated_sales(built):
    from mintmogul.cli import paper_transaction
    paper_transaction(built, "x402-receipt-verifier")
    assert calibrate(built.db) == {}  # no real published listings or sales: priors untouched
