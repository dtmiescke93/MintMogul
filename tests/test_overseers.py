import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]

from hq import freebrain, morning, overseers  # noqa: E402


def _db(tmp_path):
    from midas.db import DB
    return DB(tmp_path / "m.db", quiet=True)


def test_ads_get_20_percent_and_only_the_owner_changes_it(tmp_path):
    from midas import config, lab
    db = _db(tmp_path)
    assert config.get(db, "reinvest_pct") == 0.2
    assert "reinvest_pct" not in lab.TUNABLE                     # the Lab never touches your dial
    db.set_setting("reinvest_pct", 0.35)
    assert config.get(db, "reinvest_pct") == 0.35
    db.set_setting("reinvest_pct", 7)
    assert config.get(db, "reinvest_pct") == 1                   # clamped to 0-100%


def test_payout_progress_and_cadence(tmp_path):
    from midas import channels
    db = _db(tmp_path)
    channels.record_stats(db, [{"channel": "calm", "platform": "youtube", "subscribers": 400, "views": 90000}])
    st = db.get_setting("channel_stats")
    st["calm:youtube"] = [{"day": f"d{i}", "subscribers": 300 + i * 10, "views": 1000 * i} for i in range(10)]
    db.set_setting("channel_stats", st)
    p = channels.progress(db)[0]
    assert p["audience"] == 390 and p["growth_7d"] == 70
    assert {g["program"] for g in p["programs"]} >= {"YouTube Partner Program (ads revenue)"}
    q = [{"id": f"v{i}", "channel": "calm", "status": "uploaded", "file": "/nope"} for i in range(9)]
    db.set_setting("channel_queue", q)
    assert channels.tune_cadence(db) == ["Quiet Hours: 3 -> 4 videos/week"]   # growing audience -> more videos


def test_eight_overseers_report_daily_and_reach_the_morning_page(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(freebrain, "ask_json", lambda *a, **k: {"channels": ["Post 2 rain videos before Christmas"],
                                                                 "money": ["Keep 80%"], "nonsense": ["x"]})
    rep = overseers.run(db, {"company": {"real_revenue": 0}}, force=True)
    assert set(rep["sectors"]) == {"products", "books", "affiliate", "channels", "ads", "research", "mintmogul", "money", "freelance"}
    assert rep["sectors"]["money"]["numbers"]["kept_share"] == 0.8
    assert rep["sectors"]["channels"]["next"] == ["Post 2 rain videos before Christmas"]
    assert any("YOUTUBE_API_KEY" in x for x in rep["sectors"]["channels"]["flags"])
    assert overseers.run(db) == rep                               # once a day
    sent = []
    import os
    os.environ["GOLDLOOP_MORNING_HOUR"] = "0"
    morning.run(db, notify=lambda t, m, **k: sent.append(m))
    assert "channels:" in sent[0] or "products:" in sent[0]
