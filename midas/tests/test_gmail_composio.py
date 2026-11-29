import io
import json

from midas import gmail_composio


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_not_ready_without_keys(monkeypatch):
    for k in ("COMPOSIO_API_KEY", "COMPOSIO_USER_ID", "COMPOSIO_GMAIL_ACCOUNT_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
    assert not gmail_composio.ready()
    assert gmail_composio.send("a@b.com", "s", "b")[0] is False


def test_send_builds_request(monkeypatch):
    monkeypatch.setattr(gmail_composio.config, "load_secrets", lambda: {})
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
