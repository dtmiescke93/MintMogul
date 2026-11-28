import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]

from hq import freelance  # noqa: E402


def _mm(tmp_path):
    db = tmp_path / "mintmogul.db"
    con = sqlite3.connect(db)
    con.executescript("""CREATE TABLE ledger (id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, amount REAL, order_id INTEGER,
                         product_id INTEGER, marketplace TEXT, simulated INTEGER NOT NULL, memo TEXT);
                         CREATE TABLE approvals (id INTEGER PRIMARY KEY, action TEXT, payload TEXT, requested_by TEXT,
                         status TEXT, created_at TEXT, decided_at TEXT, decided_by TEXT);""")
    con.close()
    return db


JOBS = {"freelancer.com": [{"site": "freelancer.com", "id": "fl:1", "project_id": 1, "title": "Write 10 SEO blog articles",
                             "text": "Need 10 SEO blog articles about home gardening, 800 words each, keyword research included. " * 8,
                             "budget_min": 120, "budget_max": 250, "bids": 12, "url": "https://www.freelancer.com/projects/1"},
                            {"site": "freelancer.com", "id": "fl:2", "project_id": 2, "title": "Write my college essay",
                             "text": "Academic essay for my class. " * 20, "budget_max": 50, "bids": 3, "url": "u2"},
                            {"site": "freelancer.com", "id": "fl:3", "project_id": 3, "title": "Plumber needed",
                             "text": "Fix sink", "budget_max": 80, "bids": 1, "url": "u3"}],
        "remoteok": [{"site": "remoteok", "id": "ro:9", "title": "Contract Python automation script",
                      "text": "We need a python automation script for our CSV exports and an API integration. " * 10,
                      "budget_max": 400, "url": "https://remoteok.com/remote-jobs/9", "credit": "Job via Remote OK (remoteok.com)"}]}


def test_freelance_desk_finds_bids_delivers_and_books_revenue(tmp_path, monkeypatch):
    db = _mm(tmp_path)
    for site in freelance.FINDERS:
        monkeypatch.setitem(freelance.FINDERS, site, lambda q, s=site: JOBS.get(s, []))
    monkeypatch.setattr(freelance.time, "sleep", lambda s: None)
    monkeypatch.setattr(freelance.freebrain, "ask", lambda prompt, **k: "Proposal: I will write them with AI tools and review each." if "proposal" in prompt.lower() else "DELIVERABLE TEXT")
    monkeypatch.setattr(freelance.freebrain, "ask_json", lambda *a, **k: {"pass": True})
    monkeypatch.delenv("FREELANCE_AUTOBID", raising=False)
    out = freelance.run(db)
    assert out["new"] == 2 and out["pipeline"] == {"needs_yes": 2}               # essay + plumber never taken
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    acts = con.execute("SELECT action, payload FROM approvals").fetchall()
    assert [a["action"] for a in acts] == ["freelance_bid", "freelance_bid"]
    assert "AI tools" in json.loads(acts[0]["payload"])["proposal"]
    assert "Remote OK" in con.execute("SELECT data FROM freelance_jobs WHERE id='ro:9'").fetchone()["data"]
    con.execute("UPDATE approvals SET status='approved'")                         # owner says yes
    con.commit()
    out = freelance.run(db)                                                      # no token: ready for you to paste
    assert out["pipeline"]["send_yourself"] == 2
    freelance.mark(db, "fl:1", "won")
    out = freelance.run(db)
    assert out["pipeline"]["delivery_needs_yes"] == 1
    assert con.execute("SELECT COUNT(*) FROM approvals WHERE action='freelance_delivery'").fetchone()[0] == 1
    freelance.mark(db, "fl:1", "paid", 180)
    led = con.execute("SELECT amount, marketplace, simulated FROM ledger").fetchall()
    assert [tuple(r) for r in led] == [(180.0, "freelance:freelancer.com", 0)]  # real MintMogul revenue -> treasury
    assert freelance.summary(db)["earned"] == 180


def test_autobid_only_on_freelancer_api_with_cap(tmp_path, monkeypatch):
    db = _mm(tmp_path)
    for site in freelance.FINDERS:
        monkeypatch.setitem(freelance.FINDERS, site, lambda q, s=site: JOBS.get(s, []))
    monkeypatch.setattr(freelance.time, "sleep", lambda s: None)
    monkeypatch.setattr(freelance.freebrain, "ask", lambda *a, **k: "Honest proposal.")
    monkeypatch.setenv("FREELANCE_AUTOBID", "1")
    monkeypatch.setenv("FREELANCE_MAX_BIDS_DAY", "1")
    bids = []
    monkeypatch.setattr(freelance, "bid_freelancer", lambda job, text, amount, days=3: bids.append(job["id"]))
    monkeypatch.setattr(freelance, "score", lambda j: None if "essay" in j["title"] or "Plumber" in j["title"] else .9)
    out = freelance.run(db)
    assert bids == ["fl:1"] and out["pipeline"] == {"bid": 1, "needs_yes": 1}   # Remote OK job still needs your yes
