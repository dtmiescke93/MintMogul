"""Offline safety and accounting tests for the opt-in Grok/X client."""
from __future__ import annotations

import json
import urllib.error

import pytest

from hq import grok_x


def _enable(monkeypatch, tmp_path):
    monkeypatch.setenv("GROK_X_ENABLED", "true")
    monkeypatch.setenv("XAI_API_KEY", "test-key-not-real")
    monkeypatch.setenv("GROK_X_MAX_REQUESTS_PER_DAY", "2")
    monkeypatch.setattr(grok_x, "STATE_PATH", tmp_path / "usage.sqlite3")


def test_disabled_by_default_and_does_not_call_network(monkeypatch, tmp_path):
    monkeypatch.delenv("GROK_X_ENABLED", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(grok_x, "STATE_PATH", tmp_path / "usage.sqlite3")

    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(grok_x.urllib.request, "urlopen", forbidden)
    with pytest.raises(grok_x.GrokXError, match="disabled"):
        grok_x.search_x("research demand")
    assert grok_x.usage_snapshot()["requests"] == 0


def test_missing_key_fails_before_network(monkeypatch, tmp_path):
    monkeypatch.setenv("GROK_X_ENABLED", "true")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.setattr(grok_x, "STATE_PATH", tmp_path / "usage.sqlite3")

    with pytest.raises(grok_x.GrokXError, match="not configured"):
        grok_x.search_x("research demand")
    assert grok_x.usage_snapshot()["requests"] == 0


def test_valid_request_records_usage_and_search_cost(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({
                "id": "resp_test",
                "output": [{"type": "message", "content": []}],
                "usage": {
                    "input_tokens": 12,
                    "server_side_tool_usage_details": {
                        "x_posts_fetched": 20,
                        "x_users_fetched": 3,
                    },
                },
                "citations": ["https://x.com/example/status/1"],
            }).encode()

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode())
        captured["authorization"] = request.get_header("Authorization")
        return Response()

    monkeypatch.setattr(grok_x.urllib.request, "urlopen", fake_urlopen)
    result = grok_x.search_x(
        "Find product demand", allowed_handles=["@seller", "seller"],
        from_date="2026-11-01", to_date="2026-11-30",
    )

    assert captured["url"] == grok_x.API_URL
    assert captured["authorization"] == "Bearer test-key-not-real"
    assert captured["body"]["tools"][0]["type"] == "x_search"
    assert captured["body"]["tools"][0]["allowed_x_handles"] == ["seller"]
    assert result["provider"] == "xai_grok_x"
    assert result["estimated_x_search_usd"] == pytest.approx(0.13)
    usage = grok_x.usage_snapshot()
    assert usage["requests"] == 1
    assert usage["posts"] == 20
    assert usage["profiles"] == 3
    assert usage["estimated_usd"] == pytest.approx(0.13)


def test_daily_request_limit_blocks_before_network(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"usage": {}}'

    def fake_urlopen(*args, **kwargs):
        calls.append(True)
        return Response()

    monkeypatch.setattr(grok_x.urllib.request, "urlopen", fake_urlopen)
    grok_x.search_x("first request")
    grok_x.search_x("second request")
    with pytest.raises(grok_x.GrokXError, match="daily"):
        grok_x.search_x("third request")
    assert len(calls) == 2
    assert grok_x.usage_snapshot()["requests"] == 2


def test_http_error_is_sanitized_and_attempt_counts_toward_limit(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)

    def fail(*args, **kwargs):
        raise urllib.error.HTTPError(
            grok_x.API_URL, 429, "rate limited", hdrs=None, fp=None
        )

    monkeypatch.setattr(grok_x.urllib.request, "urlopen", fail)
    with pytest.raises(grok_x.GrokXError, match="HTTP 429") as exc:
        grok_x.search_x("rate limited query")
    assert "test-key-not-real" not in str(exc.value)
    assert grok_x.usage_snapshot()["requests"] == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"prompt": ""},
        {"prompt": "x" * 12001},
        {"prompt": "query", "max_turns": 0},
        {"prompt": "query", "max_turns": 3},
        {"prompt": "query", "from_date": "2026-11-30", "to_date": "2026-11-01"},
        {"prompt": "query", "allowed_handles": ["user"] * 21},
    ],
)
def test_invalid_request_is_rejected_without_network(monkeypatch, tmp_path, kwargs):
    _enable(monkeypatch, tmp_path)

    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(grok_x.urllib.request, "urlopen", forbidden)
    prompt = kwargs.pop("prompt")
    with pytest.raises(ValueError):
        grok_x.search_x(prompt, **kwargs)
    assert grok_x.usage_snapshot()["requests"] == 0
