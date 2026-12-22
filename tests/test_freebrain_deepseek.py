import hq.freebrain as freebrain


def test_deepseek_is_disabled_without_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("DEEPSEEK_ENABLED", raising=False)
    assert freebrain._key("deepseek") == ""
    assert "deepseek" not in freebrain.configured()


def test_deepseek_requires_key_and_opt_in(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_ENABLED", "true")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert freebrain._key("deepseek") == ""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    assert freebrain._key("deepseek") == "test-key"
    assert freebrain.DAILY["deepseek"] == 5


def test_deepseek_chat_uses_official_endpoint_and_thinking_mode(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_ENABLED", "true")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    captured = {}

    def fake_http(method, url, key, body, headers=None):
        captured.update(method=method, url=url, key=key, body=body)
        return {"choices": [{"message": {"content": "DeepSeek test"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(freebrain, "_http", fake_http)
    text, finish = freebrain._one(
        "deepseek", "deepseek-flash", [{"role": "user", "content": "test"}],
        temperature=0.2, max_tokens=100, json_mode=False,
    )
    assert text == "DeepSeek test"
    assert finish == "stop"
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["key"] == "test-key"
    assert "temperature" not in captured["body"]
    assert captured["body"]["thinking"] == {"type": "enabled"}
    assert captured["body"]["reasoning_effort"] == "high"
