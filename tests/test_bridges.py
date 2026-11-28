import io
import json

from hq import bridges as b


class _Resp(io.BytesIO):
    def __init__(self, body, ct="application/json", sid=None):
        super().__init__(body.encode())
        self.headers = {"Content-Type": ct, **({"Mcp-Session-Id": sid} if sid else {})}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_mcp(calls):
    def urlopen(req, timeout=0):
        msg = json.loads(req.data)
        calls.append((msg.get("method"), req.headers.get("Authorization"), req.headers.get("Mcp-session-id")))
        if "id" not in msg:
            return _Resp("")
        if msg["method"] == "initialize":
            return _Resp(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {}}), sid="s1")
        if msg["method"] == "tools/list":
            return _Resp(f"event: message\ndata: {json.dumps({'jsonrpc': '2.0', 'id': msg['id'], 'result': {'tools': [{'name': 'gmail_find_email'}]}})}\n\n",
                         "text/event-stream")
        return _Resp(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": "done " + msg["params"]["name"]}]}}))
    return urlopen


def test_reads_run_writes_wait_for_yes(tmp_path, monkeypatch):
    monkeypatch.setenv("ZAPIER_MCP_TOKEN", "t")
    monkeypatch.setattr(b, "QUEUE", tmp_path / "q.json")
    calls = []
    monkeypatch.setattr(b.urllib.request, "urlopen", _fake_mcp(calls))
    assert b.list_tools("zapier") == [{"name": "gmail_find_email", "description": ""}]
    assert ("tools/list", "Bearer t", "s1") in calls                       # session id + token sent
    assert b.call("zapier", "gmail_find_email", {"q": "kdp"})["text"] == "done gmail_find_email"
    q = b.call("zapier", "instagram_create_post", {"caption": "hi"}, "new book")
    assert "queued" in q and not any(c[0] == "tools/call" and "instagram" in str(c) for c in calls)
    assert len(b.pending()) == 1
    r = b.decide(q["queued"], True)
    assert r["status"] == "done" and r["result"]["text"] == "done instagram_create_post" and b.pending() == []


def test_refuses_secrets_and_unknown_servers(monkeypatch):
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)
    monkeypatch.setenv("ZAPIER_MCP_TOKEN", "t")
    assert "refused" in b.call("zapier", "find_user", {"password": "x"})["error"]
    assert "not set up" in b.call("composio", "GMAIL_FETCH_EMAILS")["error"]
    assert b.is_read("GMAIL_FETCH_EMAILS") and not b.is_read("GMAIL_SEND_EMAIL") and not b.is_read("get_and_delete")
