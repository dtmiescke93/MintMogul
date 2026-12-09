from midas import known_distributors as kd
from midas.db import DB


def test_known_distributors_seed_once_as_leads(tmp_path):
    db = DB(str(tmp_path / "m.db"))
    n = kd.seed(db)
    assert n == len(kd.KNOWN) >= 40 and kd.seed(db) == 0
    row = db.one("SELECT * FROM distributors WHERE domain='topdawg.com'")
    assert row["status"] == "lead" and "Walmart" in row["evidence"]
    assert not any(d in {x[1] for x in kd.KNOWN} for d in ("cjdropshipping.com", "homedepot.com", "costco.com"))
