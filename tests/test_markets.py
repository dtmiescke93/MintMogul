import json

from mintmogul.markets import MARKETS, record_payout, run_all
from mintmogul.ventures import Ventures

from .test_security_sales_server import call
from .test_social_growth import live_company


def test_every_market_reports_and_gets_a_venture(make_company):
    co = live_company(make_company)
    out = run_all(co)
    assert {m.name for m in MARKETS} <= set(out)
    assert out["stripe"]["ready"] is False and "not implemented" in out["stripe"]["owner_todo"][0]
    assert any("RAPIDAPI_PROXY_SECRET" in t for t in out["rapidapi"]["owner_todo"])
    spaces = {v["space"] for v in Ventures(co).board()}
    assert {f"market:{m.name}" for m in MARKETS} <= spaces


def test_rapid_traffic_needs_matching_secret_and_is_counted(make_company, monkeypatch):
    co = live_company(make_company)
    from mintmogul.server import App
    app = App(co)
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", "s3cret-from-rapid")
    bad = call(app, "POST", "/api/agent-injection-shield", {"text": "hi"}, headers={"X-RapidAPI-Proxy-Secret": "nope"})
    assert bad["status"].startswith("403")
    ok = call(app, "POST", "/api/agent-injection-shield", {"text": "hi"},
              headers={"X-RapidAPI-Proxy-Secret": "s3cret-from-rapid", "X-RapidAPI-User": "dev1"})
    assert ok["status"].startswith("200") and "rapidapi" in ok["headers"]["X-MintMogul-Channel"]
    st = run_all(co)["rapidapi"]
    assert st["activity"]["calls"] == 1 and st["activity"]["unique_users"] == 1 and st["ready"]
    kit = call(app, "GET", "/listing/rapidapi")["json"]
    assert kit["openapi"].endswith("/openapi.json") and kit["plans"]
    assert all(p["suggested_pay_per_use_usd"] > 0 for p in kit["plans"])
    mcp = call(app, "GET", "/listing/smithery")["json"]
    assert mcp["url"] == "https://mm.example/mcp" and mcp["tools"]
    assert call(app, "GET", "/listing/nope")["status"].startswith("404")


def test_payout_rewards_that_market_venture_once(make_company):
    co = live_company(make_company)
    run_all(co)
    v = Ventures(co)
    v.tick()
    assert record_payout(co, "rapidapi", 12.5, "po_1")["status"] == "recorded"
    assert record_payout(co, "rapidapi", 12.5, "po_1")["status"] == "already_recorded"
    v.tick()
    desk = {b["space"]: b for b in v.board()}["market:rapidapi"]
    assert desk["revenue_usd"] == 12.5 and desk["momentum"] > 0
    st = run_all(co)["rapidapi"]
    assert st["activity"]["verified_revenue_usd"] == 12.5
    assert json.loads(json.dumps(st))
