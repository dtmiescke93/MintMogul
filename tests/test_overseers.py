import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]

from hq import freebrain, overseers  # noqa: E402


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


