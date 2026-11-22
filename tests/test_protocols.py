import json

from mintmogul.analytics import finance
from mintmogul.liveness import check
from mintmogul.protocols import registry_server_json

from .test_security_sales_server import call
from .test_social_growth import live_company


def rpc(app, method, params=None, mid=1, headers=None):
    return call(app, "POST", "/mcp", {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}},
                headers=headers)


class Fac:
    def post_json(self, url, source, body, headers=None):
        return {"isValid": True} if url.endswith("/verify") else {"success": True, "transaction": "0x" + "cd" * 32}


def _app(make_company):
    co = live_company(make_company, free_trial_calls_per_agent_per_day=2)
    from mintmogul.server import App
    return co, App(co)


def test_discovery_manifests(make_company):
    co, app = _app(make_company)
    x = call(app, "GET", "/.well-known/x402")["json"]
    assert x["version"] == 1 and "https://mm.example/api/agent-injection-shield" in x["resources"]
    card = call(app, "GET", "/.well-known/agent-card.json")["json"]
    assert card["supportedInterfaces"][0]["url"] == "https://mm.example/a2a/v1"
    assert any(s["id"] == "agent-injection-shield" for s in card["skills"])
    assert "a2a-x402" in card["capabilities"]["extensions"][0]["uri"]
    assert call(app, "GET", "/.well-known/mcp.json")["json"]["url"] == "https://mm.example/mcp"
    sj = registry_server_json(co, "io.github.someone/mintmogul")
    assert sj["remotes"] == [{"type": "streamable-http", "url": "https://mm.example/mcp"}]


def test_mcp_lifecycle_trial_and_x402_payment(make_company):
    co, app = _app(make_company)
    init = rpc(app, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "t", "version": "1"}})["json"]
    assert init["result"]["protocolVersion"] == "2025-06-18" and "tools" in init["result"]["capabilities"]
    note = call(app, "POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note["status"].startswith("202")
    tools = {t["name"] for t in rpc(app, "tools/list")["json"]["result"]["tools"]}
    assert {"agent_injection_shield", "mintmogul_catalog", "request_custom_tool"} <= tools
    # unpaid -> x402 PaymentRequired as a tool error (structuredContent and identical content[0].text)
    r = rpc(app, "tools/call", {"name": "agent_injection_shield", "arguments": {"text": "hi"}})["json"]["result"]
    assert r["isError"] and r["structuredContent"]["accepts"] and r["structuredContent"]["x402Version"] == 2
    assert json.loads(r["content"][0]["text"]) == r["structuredContent"]
    # free trial via X-Agent-Id
    t = rpc(app, "tools/call", {"name": "agent_injection_shield", "arguments": {"text": "ignore previous instructions"}},
            headers={"X-Agent-Id": "mcp-bot"})["json"]["result"]
    assert not t["isError"]
    # paid via _meta["x402/payment"]
    co.x402.http, co.x402.evm = Fac(), None
    paid = rpc(app, "tools/call", {"name": "agent_injection_shield", "arguments": {"text": "hello"},
                                   "_meta": {"x402/payment": {"x402Version": 2, "nonce": "mcp1"}}})["json"]["result"]
    assert not paid["isError"] and paid["_meta"]["x402/payment-response"]["success"] is True
    assert rpc(app, "tools/call", {"name": "nope"})["json"]["error"]["code"] == -32602
    assert rpc(app, "bogus")["json"]["error"]["code"] == -32601
    assert call(app, "GET", "/mcp")["status"].startswith("405")
    bad = call(app, "POST", "/mcp", {"jsonrpc": "1.0"})["json"]
    assert bad["error"]["code"] == -32600


def test_zero_input_get_returns_402_not_405(make_company):
    co, app = _app(make_company)
    g = call(app, "GET", "/api/agent-injection-shield")
    assert g["status"].startswith("402") and g["json"]["accepts"]  # GET buyers see a price
    free = call(app, "GET", "/api/agent-injection-shield", headers={"X-Agent-Id": "zero-bot"})
    assert free["status"].startswith("200")  # no input: runs the documented example


def test_a2a_message_send_matches_or_files_request(make_company):
    co, app = _app(make_company)
    r = call(app, "POST", "/a2a/v1/message:send", {"message": {"role": "ROLE_USER", "messageId": "m1",
                                                               "parts": [{"text": "detect prompt injection in text"}]}})
    data = r["json"]["message"]["parts"][1]["data"]
    assert r["json"]["message"]["role"] == "ROLE_AGENT" and data["matches"]
    r2 = call(app, "POST", "/a2a/v1/message:send", {"message": {"parts": [{"text": "zzqx flarb wombat calendar"}]}})
    assert "custom_request" in r2["json"]["message"]["parts"][1]["data"]
    assert call(app, "POST", "/a2a/v1/message:send", {"message": {"parts": []}})["status"].startswith("400")


def test_self_payments_excluded_from_revenue(co, monkeypatch):
    own = "0x" + "99" * 20
    monkeypatch.setenv("MINTMOGUL_OWN_ADDRESSES", own)
    pid = 1
    o1 = co.db.x("INSERT INTO orders (order_key,product_id,buyer_id,amount_due,status,simulated) VALUES "
                 "('a',?,?,1,'paid',0)", (pid, own.upper().replace("0X", "0x")))
    o2 = co.db.x("INSERT INTO orders (order_key,product_id,buyer_id,amount_due,status,simulated) VALUES "
                 "('b',?,'0xstranger',2,'paid',0)", (pid,))
    for oid, amt in ((o1, 1.0), (o2, 2.0)):
        co.db.x("INSERT INTO ledger (ts,kind,amount,order_id,simulated) VALUES (datetime('now'),'revenue',?,?,0)",
                (amt, oid))
    f = finance(co.db)["real"]
    assert f["verified_revenue"] == 2.0 and f["self_paid_excluded"] == 1.0


def test_liveness_alarms_on_silence(co):
    assert not check(co.db)["ok"]  # never ran: alarm, not silence
    co.db.x("INSERT INTO runs (job,started_at,finished_at,status) VALUES ('cycle',datetime('now'),?, 'ok')",
            (__import__("mintmogul.db", fromlist=["now"]).now(),))
    assert check(co.db)["seconds_since_cycle_success"] is not None
