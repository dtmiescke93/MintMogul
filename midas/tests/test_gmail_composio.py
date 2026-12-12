import io
import json

from midas import gmail_composio


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_not_ready_without_keys(monkeypatch):
    for k in ("COMPOSIO_API_KEY", "COMPOSIO_USER_ID", "COMPOSIO_GMAIL_ACCOUNT_ID", "COMPOSIO_CONNECT_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
    assert not gmail_composio.ready()
    assert gmail_composio.send("a@b.com", "s", "b")[0] is False


def test_send_builds_request(monkeypatch):
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
    monkeypatch.delenv("COMPOSIO_CONNECT_KEY", raising=False)
    monkeypatch.setenv("COMPOSIO_API_KEY", "k")
    monkeypatch.setenv("COMPOSIO_USER_ID", "u1")
    seen = {}

    def opener(req, timeout=0):
        seen["body"] = json.loads(req.data)
        seen["key"] = req.headers.get("X-api-key")
        return _Resp(json.dumps({"successful": True}).encode())

    ok, why = gmail_composio.send("buyer@x.com", "Deal", "Hi", opener=opener)
    assert ok and "Gmail" in why
    assert seen["key"] == "k"
    assert seen["body"]["user_id"] == "u1"
    assert seen["body"]["arguments"]["recipient_email"] == "buyer@x.com"


class _MResp(_Resp):
    def __init__(self, payload, sid="s1"):
        super().__init__(json.dumps(payload).encode() if payload is not None else b"")
        self.headers = {"Mcp-Session-Id": sid, "Content-Type": "application/json"}


def test_connect_key_uses_mcp(monkeypatch):
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
    monkeypatch.setenv("COMPOSIO_CONNECT_KEY", "ck_test")
    calls = []

    def opener(req, timeout=0):
        m = json.loads(req.data)
        calls.append((m.get("method"), req.headers.get("X-consumer-api-key")))
        if m.get("method") == "tools/call":
            assert m["params"]["arguments"]["tools"][0]["tool_slug"] == "GMAIL_SEND_EMAIL"
            inner = {"successful": True, "data": {"results": [{"successful": True}]}}
            return _MResp({"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": json.dumps(inner)}]}})
        if "id" not in m:
            return _MResp(None)
        return _MResp({"jsonrpc": "2.0", "id": m["id"], "result": {}})

    ok, why = gmail_composio.send("buyer@x.com", "Deal", "Hi", opener=opener)
    assert ok, why
    assert [c[0] for c in calls] == ["initialize", "notifications/initialized", "tools/call"]
    assert all(c[1] == "ck_test" for c in calls)


def test_execute_generic_tool(monkeypatch):
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
    monkeypatch.setenv("COMPOSIO_CONNECT_KEY", "ck_test")

    def opener(req, timeout=0):
        m = json.loads(req.data)
        if m.get("method") == "tools/call":
            inner = {"successful": True, "data": {"results": [{"response": {"successful": True, "data": {"items": [{"id": "123"}]}}}]}}
            return _MResp({"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": json.dumps(inner)}]}})
        if "id" not in m:
            return _MResp(None)
        return _MResp({"jsonrpc": "2.0", "id": m["id"], "result": {}})

    ok, data = gmail_composio.execute("PINTEREST_LIST_BOARDS", {"page_size": 5}, opener=opener)
    assert ok and data["items"][0]["id"] == "123"


def test_dashboard_password_alias_and_minimum_length(monkeypatch):
    from midas import server
    monkeypatch.setattr(server.config, "load_secrets", lambda: {})
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.setenv("MIDAS_DASHBOARD_PASSWORD", "short")
    assert server._dashboard_password() == ""                 # too short -> stays private, never opens weakly
    monkeypatch.setenv("MIDAS_DASHBOARD_PASSWORD", "a-long-enough-pass")
    assert server._dashboard_password() == "a-long-enough-pass"


def test_rate_table_is_pruned():
    from midas import server
    server._HITS.clear()
    for i in range(5100):
        server._HITS[f"10.0.{i}"] = [0.0]
    server._rate_ok("1.2.3.4")
    assert len(server._HITS) < 100
