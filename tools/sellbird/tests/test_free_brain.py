"""MintMogul: Sellbird thinking on free models (sellbird/free_brain.py)."""

import asyncio
import io
import urllib.error

import pytest

from sellbird import free_brain
from sellbird.free_brain import FreeRouter, FreeTransport

ALL_KEYS = ["GEMINI_API_KEY", "GOOGLE_API_KEY", "CEREBRAS_API_KEY", "GROQ_API_KEY",
            "SAMBANOVA_API_KEY", "NVIDIA_API_KEY", "MISTRAL_API_KEY", "OPENROUTER_API_KEY",
            "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "HF_TOKEN", "HUGGINGFACE_API_KEY",
            "OLLAMA_API_KEY", "OMNIROUTE_URL", "OMNIROUTE_API_KEY", "OLLAMA_URL", "OLLAMA_MODEL",
            "SELLBIRD_FREE_ORDER", "SELLBIRD_FREE_MODEL_GEMINI", "SELLBIRD_FREE_MODEL_GROQ"]


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    monkeypatch.setattr(free_brain, "_env_loaded", True)  # never read a real .env
    for k in ALL_KEYS:
        monkeypatch.delenv(k, raising=False)


def http_error(code, retry_after=None):
    headers = {"retry-after": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://example.com", code, "err", headers, io.BytesIO(b""))


class FakeHttp:
    """Answers per provider host: a string is a reply, an Exception is raised."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, url, api_key, body=None, timeout=0):
        self.calls.append((method, url, api_key, body))
        for host, answer in self.answers.items():
            if host in url:
                if isinstance(answer, Exception):
                    raise answer
                if method == "GET":
                    return answer
                finish = "stop"
                if isinstance(answer, tuple):
                    answer, finish = answer
                return {"choices": [{"message": {"content": answer}, "finish_reason": finish}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        raise urllib.error.URLError("no route")


def test_no_key_means_not_configured_and_a_clear_pause_reason():
    assert free_brain.order() == []
    reason = FreeTransport().paused_reason
    assert "GEMINI_API_KEY" in reason


def test_keyless_public_endpoints_are_never_used(monkeypatch):
    # Prospect data must only go to providers the operator holds a key for.
    for name, (url, keys, _) in free_brain.PROVIDERS.items():
        assert keys or name == "ollama", f"{name} would run without a key"
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    assert free_brain.order() == ["ollama"]


def test_the_first_provider_with_a_key_answers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    monkeypatch.setenv("GROQ_API_KEY", "q-test")
    http = FakeHttp({"googleapis": "hello", "groq": "not me"})
    text, route, usage = FreeRouter(http=http).chat("say hi")
    assert text == "hello" and route.startswith("gemini/")
    method, url, key, body = http.calls[0]
    assert key == "g-test" and url.endswith("/chat/completions")
    assert body["messages"][-1] == {"role": "user", "content": "say hi"}
    assert "tools" not in body and usage["completion_tokens"] == 5


def test_a_rate_limited_provider_rests_and_the_next_one_answers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("CEREBRAS_API_KEY", "c")
    router = FreeRouter(http=FakeHttp({"googleapis": http_error(429, "60"), "cerebras": "from cerebras"}))
    text, route, _ = router.chat("x")
    assert text == "from cerebras" and route.startswith("cerebras/")
    assert router.resting("gemini") and not router.resting("cerebras")


def test_a_rejected_key_skips_the_whole_provider(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "bad")
    monkeypatch.setenv("GROQ_API_KEY", "q")
    http = FakeHttp({"googleapis": http_error(401), "groq": "ok"})
    text, route, _ = FreeRouter(http=http).chat("x")
    assert text == "ok"
    assert sum("googleapis" in c[1] for c in http.calls) == 1  # no second Gemini model tried


def test_a_missing_model_tries_the_provider_s_next_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "q")

    class OneModelGone(FakeHttp):
        def __call__(self, method, url, api_key, body=None, timeout=0):
            if body and body["model"] == "openai/gpt-oss-120b":
                self.calls.append((method, url, api_key, body))
                raise http_error(404)
            return super().__call__(method, url, api_key, body, timeout)

    text, route, _ = FreeRouter(http=OneModelGone({"groq": "second model"})).chat("x")
    assert text == "second model" and route == "groq/llama-3.3-70b-versatile"


def test_order_and_pinned_models_come_from_env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "q")
    monkeypatch.setenv("SELLBIRD_FREE_ORDER", "groq,gemini")
    monkeypatch.setenv("SELLBIRD_FREE_MODEL_GROQ", "my-model")
    http = FakeHttp({"groq": "pinned"})
    text, route, _ = FreeRouter(http=http).chat("x")
    assert route == "groq/my-model" and http.calls[0][3]["model"] == "my-model"


def test_json_mode_asks_for_a_json_object(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    http = FakeHttp({"googleapis": '{"a": 1}'})
    FreeRouter(http=http).chat("x", json_mode=True)
    assert http.calls[0][3]["response_format"] == {"type": "json_object"}


def test_a_cut_off_answer_is_finished_by_the_same_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    replies = iter([("Hello the", "length"), (WORLD := "re, friend.", "stop")])

    def http(method, url, api_key, body=None, timeout=0):
        answer, finish = next(replies)
        return {"choices": [{"message": {"content": answer}, "finish_reason": finish}]}

    text, _, _ = FreeRouter(http=http).chat("x")
    assert text == "Hello the" + WORLD


def test_nobody_answering_returns_empty_not_raises(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert FreeRouter(http=FakeHttp({"googleapis": RuntimeError("down")})).chat("x") == ("", "", {})


def test_openrouter_uses_only_zero_priced_models(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    listing = {"data": [
        {"id": "big/model:free", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "paid/model", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
        {"id": "sneaky/model:free", "pricing": {"prompt": "0.5", "completion": "0"}},
    ]}
    router = FreeRouter(http=FakeHttp({"openrouter.ai": listing}))
    assert router.models("openrouter") == ["openrouter/free", "big/model:free"]


def test_the_transport_returns_text_and_remembers_the_route(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    t = FreeTransport(router=FreeRouter(http=FakeHttp({"googleapis": "answer"})))
    text = asyncio.run(t("prompt", agent="writer", task="email", timeout=30, expect_json=False))
    assert text == "answer" and t.last_route.startswith("gemini/") and t.paused_reason == ""


@pytest.mark.asyncio
async def test_a_free_brain_thinks_through_free_models_and_counts_the_call(monkeypatch, tmp_path):
    from sellbird.brain import Brain
    from sellbird.config import BrainConfig
    from sellbird.state import StateManager

    monkeypatch.setenv("GEMINI_API_KEY", "g")
    state = StateManager(db_path=str(tmp_path / "s.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="free"))
    brain.transport.router.http = FakeHttp({"googleapis": '{"ok": true}'})
    assert brain.provider_label == "Free models" and await brain.preflight() == ""
    assert await brain.think_json("go", agent="writer", task="t") == {"ok": True}
    assert await state.get_usage_today(provider="free") == 1
    assert await brain.is_within_budget(max_daily_calls=5, max_percent=80) is True


@pytest.mark.asyncio
async def test_a_free_brain_with_no_key_is_paused_not_broken(tmp_path):
    from sellbird.brain import Brain
    from sellbird.config import BrainConfig

    brain = Brain(None, BrainConfig(provider="free"))
    assert "GEMINI_API_KEY" in await brain.preflight()
    assert await brain.think("x") == ""


def test_free_is_the_default_provider_outside_the_test_suite(monkeypatch):
    from sellbird.config import BrainConfig

    monkeypatch.delenv("SELLBIRD_DEFAULT_PROVIDER", raising=False)
    assert BrainConfig().provider == "free"
    assert BrainConfig(provider="claude").provider == "claude"


def test_shared_skills_are_added_when_on(monkeypatch):
    import types
    from sellbird import free_brain
    mesh = types.SimpleNamespace(MARK="Expert playbook",
                                 addition=lambda prompt, job: f"Expert playbook 'cold-email' for {job}",
                                 observe=lambda *a, **k: None, LEAN={}, mode=lambda: "off")
    monkeypatch.setattr(free_brain, "_mesh", lambda: mesh)
    out = free_brain._with_skills("Write the first email to Dana.", agent="writer")
    assert out.startswith("Expert playbook 'cold-email' for cold_email") and out.endswith("Write the first email to Dana.")
    assert free_brain._with_skills(out, agent="writer") == out          # never added twice
    monkeypatch.setattr(free_brain, "_mesh", lambda: None)
    assert free_brain._with_skills("x", agent="writer") == "x"
