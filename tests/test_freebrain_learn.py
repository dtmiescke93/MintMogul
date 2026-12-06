import json
import urllib.error

from hq import freebrain as fb, learn, morning


def _setup(monkeypatch, tmp_path, keys=("GROQ_API_KEY", "GEMINI_API_KEY")):
    monkeypatch.setattr(fb, "STATE", tmp_path / "brain.json")
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY", "FREE_LLM_API_KEY",
              "MISTRAL_API_KEY", "SAMBANOVA_API_KEY", "NVIDIA_API_KEY", "ZAI_API_KEY", "COHERE_API_KEY", "HF_TOKEN",
              "OLLAMA_API_KEY", "LONGCAT_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "OLLAMA_URL"):
        monkeypatch.delenv(k, raising=False)
    for k in keys:
        monkeypatch.setenv(k, "test-key")
    monkeypatch.setenv("BRAIN_NO_KEY_PROVIDERS", "off")
    monkeypatch.setattr(fb.Path, "home", lambda: tmp_path)


def test_failover_and_handoff_continue_a_cut_off_answer(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    calls = []

    def fake(method, url, key=None, body=None, timeout=120, headers=None):
        if method == "GET":
            raise OSError("offline")                          # model discovery offline: defaults are used
        calls.append((url, body["model"], body["messages"][-1]["content"]))
        if "generativelanguage" in url:                        # gemini: free quota used up
            raise urllib.error.HTTPError(url, 429, "quota", {"retry-after": "60"}, None)
        if sum("generativelanguage" not in c[0] for c in calls) == 1:
            return {"choices": [{"message": {"content": "Inky the octopus swims down to the"}, "finish_reason": "length"}]}
        return {"choices": [{"message": {"content": "swims down to the coral reef."}, "finish_reason": "stop"}]}

    monkeypatch.setattr(fb, "_http", fake)
    text, who = fb.chat("write a line", task="smart")
    assert text == "Inky the octopus swims down to the coral reef."
    assert who.startswith("groq/")
    other = [c for c in calls if "generativelanguage" not in c[0]]
    assert other[1][2] == fb.CONTINUE                          # the continuation carried the partial answer
    assert any(k.startswith("gemini/") for k in fb._load()["model_rest"])   # Gemini's quota is per model: that model rests
    again = []
    monkeypatch.setattr(fb, "_http", lambda *a, **k: again.append(a[1]) or
                        {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
    assert fb.chat("hi")[0] == "ok" and not any("generativelanguage" in u for u in again)


def test_private_requests_never_use_no_key_services(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, keys=())
    monkeypatch.setenv("BRAIN_NO_KEY_PROVIDERS", "on")
    seen = []
    monkeypatch.setattr(fb, "_http", lambda m, u, *a, **k: seen.append(u) or
                        {"choices": [{"message": {"content": "hey"}, "finish_reason": "stop"}]})
    assert fb.chat("customer email", private=True) == (None, None) and not seen
    assert fb.chat("public caption")[0] == "hey"


def test_join_and_session(monkeypatch, tmp_path):
    assert fb._join("The octopus swi", "ms down.") == "The octopus swims down."
    assert fb._join("Hello there friend, how are", "friend, how are you?") == "Hello there friend, how are you?"
    _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(fb, "_http", lambda m, u, k=None, body=None, **kw: {"choices": [{"message": {
        "content": f"turn {len(body['messages'])}"}, "finish_reason": "stop"}]})
    s = fb.Session("be brief", path=tmp_path / "s.json")
    assert s.say("one") == "turn 2" and s.say("two") == "turn 4"
    assert len(fb.Session(path=tmp_path / "s.json").messages) == 5   # any provider can pick up the saved history


def test_learner_saves_lessons_tools_and_skill(monkeypatch, tmp_path):
    monkeypatch.setattr(learn, "KB", tmp_path / "kb")
    lesson = {"title": "Faceless shorts", "summary": "s", "topics": ["video", "social"],
              "tool": {"name": "short-maker", "when_to_use": "w", "steps": ["a", "b"]}}
    monkeypatch.setattr(learn, "watch", lambda src, focus=None: {"report": "# watch: video report", "frames": [], "engine": "local"})
    monkeypatch.setattr(learn.freebrain, "ask_json", lambda *a, **k: lesson)
    sid, got = learn.run("https://example.com/v", None)
    kb = tmp_path / "kb"
    assert "# Faceless shorts" in (kb / "videos" / f"{sid}.md").read_text()
    assert "short-maker" in (kb / "SKILL.md").read_text() and "Faceless shorts" in (kb / "INDEX.md").read_text()
    assert "Faceless shorts" in learn.context("social") and learn.context("pricing") == ""
    assert learn.tools()[0]["name"] == "short-maker"
    monkeypatch.setattr(learn.freebrain, "ask_json", lambda *a, **k: None)          # every free brain busy
    sid2, pending = learn.run("https://example.com/w", None)
    assert pending["pending"]


def test_repo_lessons_from_the_owners_videos_are_valid():
    rows = learn.all_lessons()
    done = [r for r in rows if not r.get("pending")]           # pending = waiting for a free AI key
    assert len(done) >= 3 and all(r.get("tool", {}).get("steps") or r.get("summary_only") for r in done)
    assert sum(1 for r in done if (r.get("tool") or {}).get("steps")) >= 3


def test_morning_page_and_interrupts_once_a_day(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(learn.ROOT / "midas"))
    from midas.db import DB
    db = DB(tmp_path / "m.db", quiet=True)
    import time
    db.insert("ledger", ts=time.time(), kind="revenue", amount=7.99, simulated=0)
    db.insert("subscribers", ts=time.time(), email="a@x.com", unsubscribed=1)
    db.insert("subscribers", ts=time.time(), email="b@x.com", unsubscribed=1)
    db.log("info", "sales", "Sold 1 book")
    sent = []
    note = lambda title, msg, **k: sent.append((title, msg))    # noqa: E731
    monkeypatch.setenv("GOLDLOOP_MORNING_HOUR", "0")
    r = morning.run(db, notify=note)
    assert "page" in r["sent"] and "unsubscribe" in r["sent"]
    assert "1 real sale(s), $7.99" in sent[0][1] and "sales: Sold 1 book" in sent[0][1]
    sent.clear()
    assert morning.run(db, notify=note)["sent"] == [] and not sent


def test_knowledge_is_an_obsidian_vault():
    import yaml
    kb = learn.ROOT / "knowledge"
    for b in ("Lessons.base", "Actions.base"):
        assert yaml.safe_load((kb / b).read_text())["views"]
    canvas = json.loads((kb / "Goldloop map.canvas").read_text())
    ids = {n["id"] for n in canvas["nodes"]}
    assert all(e["fromNode"] in ids and e["toNode"] in ids for e in canvas["edges"])
    note = next(f for f in (kb / "videos").glob("the-one-person*.md") if ".report" not in f.name).read_text()
    assert note.startswith("---\ntitle:") and "[[Goldloop]]" in note and "> [!warning]" in note
    assert any("status: done" in f.read_text() for f in (kb / "actions").glob("*.md"))


def test_omniroute_gateway_is_used_only_when_running_and_openrouter_free_router_first(monkeypatch, tmp_path):
    from hq import freebrain as fb
    monkeypatch.setattr(fb, "STATE", tmp_path / "b.json")
    monkeypatch.delenv("OMNIROUTE_URL", raising=False)
    assert "omniroute" not in fb.configured()
    monkeypatch.setenv("OMNIROUTE_URL", "http://omniroute.internal:20128")
    monkeypatch.setenv("OMNIROUTE_MODEL", "free-stack")
    monkeypatch.setattr(fb, "DEFAULTS", {**fb.DEFAULTS, "omniroute": {"smart": ["free-stack"]}})
    assert "omniroute" in fb.configured() and fb._base("omniroute") == "http://omniroute.internal:20128/v1"
    assert fb.ROUTES["smart"].index("omniroute") == 1
    monkeypatch.setattr(fb, "_http", lambda *a, **k: {"data": [{"id": "some-paid-model"}]})
    assert fb.models("omniroute", refresh=True)[0] == "free-stack"                # our combo first, not a random model
    assert fb.DAILY["openrouter"] <= 50 or __import__("os").environ.get("OPENROUTER_DAILY")
