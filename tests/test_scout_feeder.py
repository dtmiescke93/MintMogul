import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]

from hq import feeder, learn, scout, sync  # noqa: E402


def _db(tmp_path):
    from midas.db import DB
    return DB(tmp_path / "m.db", quiet=True)


def test_feeder_ranks_real_winners_and_moves_matching_ideas_up(tmp_path):
    db = _db(tmp_path)
    pid = db.insert("products", name="Dinosaur Coloring Book for Kids", avenue="kdp_books", niche="dinosaur")
    db.insert("ledger", ts=time.time(), product_id=pid, kind="revenue", amount=7.99, simulated=0)
    fake = db.insert("products", name="Space Coloring Book for Kids", avenue="kdp_books", niche="space")
    db.insert("ledger", ts=time.time(), product_id=fake, kind="revenue", amount=999, simulated=1)   # simulated: ignored
    oid = db.insert("opportunities", title="Dinosaur Dentist Coloring Book for Kids", avenue="kdp_books", score=.5, status="queued")
    from midas import adteam
    st = adteam._state(db)
    st["angles"] = {"gift": {"impr": 800, "clicks": 20, "sales": 2}, "screen_free": {"impr": 900, "clicks": 9, "sales": 0},
                    "tiny": {"impr": 3, "clicks": 3}}
    adteam._save(db, st)
    p = feeder.run(db, force=True)
    assert [t["theme"] for t in p["themes"]] == ["dinosaur"] and p["avenues"] == ["kdp_books"]
    assert [a["angle"] for a in p["angles"]] == ["gift", "screen_free"]          # 'tiny' has too little evidence
    assert db.one("SELECT score FROM opportunities WHERE id=?", (oid,))["score"] == .6
    assert feeder.run(db) is None                                                 # once a day
    from midas import n8n
    assert n8n.status_brief(db)["next"]["themes"][0]["theme"] == "dinosaur"


def test_scan_covers_every_product_line_and_sends_safe_ideas(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "KB", tmp_path / "kb")

    def fake_get(url, timeout=20, as_json=True):
        if "amazon" in url:
            return {"suggestions": [{"value": "coloring book for kids dinosaurs"}, {"value": "coloring book for kids bluey"}]}
        if "google" in url:
            return ["q", ["printable meal planner for busy moms", "chrome extension to summarize pdf"]]
        if "reddit" in url:
            return {"data": {"children": [{"data": {"title": "I need a simple invoice template", "score": 900,
                                                    "num_comments": 80, "permalink": "/r/x/1", "over_18": False}}]}}
        if "algolia" in url:
            return {"hits": [{"title": "New open MCP server", "points": 300, "url": "https://x.dev", "objectID": "1"}]}
        return {}

    monkeypatch.setattr(scout, "_get", fake_get)
    monkeypatch.setattr(scout.time, "sleep", lambda s: None)
    monkeypatch.setattr(scout, "_focus", lambda: {"avenues": ["digital_products"], "themes": []})
    monkeypatch.setattr(scout.freebrain, "ask", lambda *a, **k: "Brief: planners and templates are hot.")
    monkeypatch.setattr(scout.freebrain, "ask_json", lambda *a, **k: {"ideas": [
        {"title": "Busy Mom Printable Meal Planner", "avenue": "digital_products", "why": "suggestions", "count": 3},
        {"title": "PDF Summarizer Chrome Extension", "avenue": "saas_micro_tools", "why": "suggestions", "count": 2},
        {"title": "Bluey Party Pack", "avenue": "digital_products", "why": "x", "count": 9},
        {"title": "Mystery", "avenue": "not_a_line", "why": "x"}]})
    sent = {}
    monkeypatch.setattr(scout, "send_demand", lambda items: sent.setdefault("i", items) and {"ok": True, "ideas": ["x"]})
    r = scout.scan()
    assert r["lines"][0] == "digital_products" and len(r["lines"]) == 6       # what sells first, then the rotation
    assert {i["avenue"] for i in sent["i"]} == {"digital_products", "saas_micro_tools"}
    assert not any("Bluey" in i["title"] for i in sent["i"])                     # characters never become products
    note = next((tmp_path / "kb" / "scans").glob("*.md")).read_text()
    assert "Busy Mom Printable Meal Planner" in note and "invoice template" in note and "New open MCP server" in note


def test_midas_takes_ideas_for_any_product_line(tmp_path):
    db = _db(tmp_path)
    from midas import n8n
    out = n8n.demand_signals(db, [{"title": "Busy Mom Printable Meal Planner", "avenue": "digital_products", "count": 3},
                                  {"term": "dinosaurs", "count": 2},
                                  {"title": "Disney Princess Planner", "avenue": "digital_products"}], "scout")
    assert out["ideas"] == ["Busy Mom Printable Meal Planner", "Dinosaurs Coloring Book for Kids"]
    assert db.one("SELECT avenue FROM opportunities WHERE title='Busy Mom Printable Meal Planner'")["avenue"] == "digital_products"


def test_hunt_queues_the_best_new_videos_once(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "KB", tmp_path / "kb")
    (tmp_path / "kb").mkdir()
    today = time.strftime("%Y%m%d")
    vids = [{"url": "https://youtu.be/a", "title": "KDP coloring ads that sold 1k", "views": 50000, "date": today, "duration": 600, "channel": "c", "lang": "en"},
            {"url": "https://youtu.be/b", "title": "Old video", "views": 900, "date": "20200101", "duration": 600, "channel": "c", "lang": "en"},
            {"url": "https://youtu.be/c", "title": "Paw Patrol coloring", "views": 10 ** 7, "date": today, "duration": 600, "channel": "c", "lang": "en"}]
    monkeypatch.setattr(scout, "search_videos", lambda q, n=10: vids)
    monkeypatch.setattr(scout, "_focus", lambda: {"hunt": ["dinosaur coloring book"]})
    best = scout.hunt(1)
    assert [v["url"] for v in best] == ["https://youtu.be/a"]
    assert scout.hunt(1)[0]["url"] == "https://youtu.be/b"                       # already queued ones are skipped
    q = (tmp_path / "kb" / "queue.txt").read_text()
    assert "youtu.be/c" not in q


def test_live_app_pulls_new_lessons(tmp_path, monkeypatch):
    rows = [{"id": "new-one", "title": "Fresh lesson", "summary": "s", "topics": ["ads"]}]

    class R:
        def __init__(self, b): self.b = b
        def read(self): return self.b
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(sync.urllib.request, "urlopen", lambda req, timeout=30: R("".join(json.dumps(r) + "\n" for r in rows).encode()))
    assert sync.pull(tmp_path, force=True) == 1
    monkeypatch.setattr(learn, "LIVE", tmp_path / "knowledge" / "lessons.jsonl")
    assert "Fresh lesson" in learn.context("ads")
    assert sync.pull(tmp_path) is None                                            # rested for 30 minutes


def test_assistant_has_read_only_web_tools(monkeypatch):
    from midas import agent
    assert agent.TOOLS["web_read"][0]("http://not-https.example")["error"]
    monkeypatch.setattr(scout, "read_page", lambda url, chars=8000: "hello page")
    out = agent.TOOLS["web_read"][0]("https://example.com")
    assert out["text"] == "hello page" and "DATA" in out["note"]
    assert "lessons" in agent.TOOLS["lessons"][0]("agents")
