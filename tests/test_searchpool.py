"""hq.searchpool: one shared, cached allowance across every free search key."""
import pytest

from hq import searchpool as sp


@pytest.fixture(autouse=True)
def pool(tmp_path, monkeypatch):
    monkeypatch.setenv("SEARCHPOOL_DIR", str(tmp_path))
    for k in sp.KEYS.values():
        monkeypatch.delenv(k, raising=False)
    for name in sp.CAPS:
        monkeypatch.delenv(f"SEARCH_CAP_{name.upper()}", raising=False)


def fake(name, calls):
    def fn(q, n):
        calls.append(name)
        return [{"title": f"{name} result", "url": f"https://{name}.example.com/x"}]
    return fn


def test_no_keys_no_searches():
    assert sp.configured() == [] and sp.search("x") == [] and sp.allowance_today() == 0


def test_uses_provider_with_most_room_and_caches(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    monkeypatch.setenv("BRAVE_API_KEY", "b")
    monkeypatch.setenv("SEARCH_CAP_BRAVE", "5000")
    calls = []
    fns = {"tavily": fake("tavily", calls), "brave": fake("brave", calls)}
    r = sp.search("wholesale soccer balls usa", 5, fn=fns)
    assert r[0]["engine"] == "brave" and calls == ["brave"]          # brave has the most room left
    assert sp.cached("wholesale soccer balls usa", 5)
    sp.search("wholesale soccer balls usa", 5, fn=fns)
    assert calls == ["brave"] and sp.used("brave") == 1              # second ask was free


def test_falls_through_on_failure_and_respects_caps(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    monkeypatch.setenv("SERPER_API_KEY", "s")
    monkeypatch.setenv("SEARCH_CAP_TAVILY", "1")
    calls = []

    def broken(q, n):
        calls.append("serper")
        raise RuntimeError("down")
    fns = {"tavily": fake("tavily", calls), "serper": broken}
    assert sp.search("q1", fn=fns)[0]["engine"] == "tavily"
    assert sp.search("q2", fn=fns) == []                             # tavily used up, serper broken
    assert sp.room("tavily") == 0


def test_allowance_spreads_the_free_room_over_the_month(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    monkeypatch.setenv("EXA_API_KEY", "e")
    full = sp.allowance_today(1.0)
    assert full >= 2000 // 31 and 0 < sp.allowance_today(0.5) <= full
    st = sp.status()
    assert st["tavily"]["configured"] and not st["google"]["configured"]
