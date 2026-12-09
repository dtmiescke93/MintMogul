import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]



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


