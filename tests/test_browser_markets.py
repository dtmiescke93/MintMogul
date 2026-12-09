import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]

from hq import browser, freebrain, learn, markets, seasons, toolhunt  # noqa: E402


def test_seasons_know_the_time_of_year():
    ph = {e["event"]: e["phase"] for e in seasons.phase(dt.date(2026, 11, 28))}
    assert ph["Black Friday / Cyber Monday"] == "last call" and ph["Christmas"] == "promote"
    assert seasons.phase(dt.date(2026, 3, 1))[0]["event"] in ("St. Patrick's Day", "Easter", "Tax season")
    assert seasons._easter(2027) == dt.date(2027, 3, 28)
    assert "halloween" in seasons.themes(dt.date(2026, 8, 25))
    assert seasons.market_notes(dt.date(2027, 1, 10))["note"].startswith("Ad prices drop")


def test_markets_registry_reports_what_is_missing(monkeypatch):
    monkeypatch.setenv("GUMROAD_TOKEN", "x")
    st = {m["name"]: m for m in markets.status()}
    assert st["Gumroad"]["state"] == "live" and st["Etsy"]["state"] == "add keys"
    assert st["Payhip / Lemon Squeezy / Whop"]["state"] == "needs you"
    assert len(markets.M) >= 20 and not any("KDP" in m[0] or "Lulu" in m[0] for m in markets.M)


def test_browser_prefers_google_then_free_engines(monkeypatch, tmp_path):
    monkeypatch.setattr(freebrain, "STATE", tmp_path / "b.json")
    monkeypatch.delenv("GOOGLE_SEARCH_API_KEY", raising=False)
    monkeypatch.setattr(freebrain.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("SEARCHPOOL_DIR", str(tmp_path / "pool"))
    for k in ("TAVILY_API_KEY", "BRAVE_API_KEY", "SERPER_API_KEY", "EXA_API_KEY", "JINA_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    page = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&x=1">Example A</a>'
            '<a class="result__snippet" href="#">Snippet A</a>')
    monkeypatch.setattr(browser, "_fetch", lambda url, **k: page)
    r = browser.search("free tts")
    assert r[0]["url"] == "https://example.com/a" and r[0]["title"] == "Example A"
    monkeypatch.setenv("GOOGLE_SEARCH_API_KEY", "k")
    monkeypatch.setenv("GOOGLE_SEARCH_MONTHLY_CAP", "1")

    class R:
        def __init__(self, b): self.b = b
        def read(self): return self.b
        def __enter__(self): return self
        def __exit__(self, *a): return False

    g = {"candidates": [{"content": {"parts": [{"text": "answer"}]}, "groundingMetadata": {"groundingChunks": [
        {"web": {"uri": "https://vertexaisearch.cloud.google.com/x", "title": "google.com result"}}]}}]}
    monkeypatch.setattr(browser.urllib.request, "urlopen", lambda req, timeout=60: R(json.dumps(g).encode()))
    assert browser.search("free tts")[0]["engine"] == "google"                    # every engine asked, Google ranked first
    assert browser.search("again")[0]["url"] == "https://example.com/a"          # monthly cap reached: free engines


def test_browse_loop_answers_with_sources(monkeypatch):
    steps = iter([{"action": "search", "query": "free tts"}, {"action": "read", "url": "https://example.com/tts"}, {"action": "done"}])
    monkeypatch.setattr(freebrain, "ask_json", lambda *a, **k: next(steps))
    monkeypatch.setattr(freebrain, "ask", lambda *a, **k: "Use Piper (https://example.com/tts).")
    monkeypatch.setattr(browser, "search", lambda q, n=8: [{"title": "Piper", "url": "https://example.com/tts", "snippet": "fast TTS"}])
    monkeypatch.setattr(browser, "read", lambda url, chars=12000: "Piper is an MIT-licensed text to speech engine.")
    out = browser.browse("free text to speech", steps=4)
    assert out["sources"] == ["https://example.com/tts"] and "Piper" in out["answer"] and len(out["steps"]) == 2


def test_tool_hunter_keeps_only_permissive_active_repos(monkeypatch, tmp_path):
    monkeypatch.setattr(learn, "KB", tmp_path / "kb")
    repos = [{"repo": "a/good", "url": "https://github.com/a/good", "stars": 900, "license": "MIT", "about": "tts", "pushed": "2026-11-01", "topics": []},
             {"repo": "b/gpl", "url": "https://github.com/b/gpl", "stars": 900, "license": "GPL-3.0", "about": "x", "pushed": "2026-11-01", "topics": []},
             {"repo": "c/old", "url": "https://github.com/c/old", "stars": 900, "license": "MIT", "about": "x", "pushed": "2019-01-01", "topics": []}]
    monkeypatch.setattr(browser, "github", lambda q, n=6, min_stars=50: repos)
    monkeypatch.setattr(freebrain, "ask_json", lambda *a, **k: {"items": [{"repo": "a/good", "use": "voice for channels", "reverse": "x"}]})
    found = toolhunt.hunt({"voice": ["tts"]})
    assert [r["repo"] for r in found] == ["a/good"]
    note = (tmp_path / "kb" / "tools" / "a-good.md").read_text()
    assert "status: candidate" in note and "voice for channels" in note and (tmp_path / "kb" / "Tools.base").exists()


def test_trend_seeds_reach_the_channels(tmp_path):
    from midas.db import DB
    from midas import channels, n8n
    db = DB(tmp_path / "m.db", quiet=True)
    assert n8n.handle(db, "trend_seed", {"seeds": [{"name": "Rain Diaries", "format": "60s rain + one calm line", "hashtag": "#RainDiaries", "channel": "calm"}]})["saved"] == 1
    assert channels.topics(db)[0].startswith("Rain Diaries")
