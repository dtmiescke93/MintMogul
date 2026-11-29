import os
import time
from pathlib import Path

from mintmogul.janitor import PROTECTED, Janitor

from .test_social_growth import live_company


def test_sweeps_expired_data_but_never_money_or_live_packages(make_company):
    co = live_company(make_company)
    db = co.db
    db.x("INSERT INTO signals (source,external_id,url,title,body,author,fetched_at,signal_type,terms,metrics) "
         "VALUES ('x','old1','u','t','b','a','2020-01-01T00:00:00+00:00','request','[]','{}')")
    db.x("INSERT INTO runs (job,started_at,status) VALUES ('cycle','2020-01-01T00:00:00+00:00','ok')")
    db.x("INSERT INTO ledger (ts,kind,amount,simulated,memo) VALUES ('2019-01-01','revenue',1.0,0,'old money')")
    # an old, superseded product version with a package file; and a referenced old version
    p = db.one("SELECT * FROM products WHERE status='validated' ORDER BY id LIMIT 1")
    pkgdir = Path(co.settings.data_dir) / "products" / p["slug"] / "0.0.1"
    pkgdir.mkdir(parents=True, exist_ok=True)
    old_zip, kept_zip = pkgdir / "old.zip", pkgdir / "sold.zip"
    old_zip.write_bytes(b"x" * 5000)
    kept_zip.write_bytes(b"y" * 5000)
    old_id = db.x("INSERT INTO products (slug,version,name,category,status,manifest,package_path) "
                  "VALUES (?,?,?,?,?,?,?)", (p["slug"], "0.0.1", "n", p["category"], "rejected", "{}", str(old_zip)))
    sold_id = db.x("INSERT INTO products (slug,version,name,category,status,manifest,package_path) "
                   "VALUES (?,?,?,?,?,?,?)", (p["slug"], "0.0.2", "n", p["category"], "superseded", "{}", str(kept_zip)))
    db.x("INSERT INTO orders (order_key,product_id,buyer_id,amount_due,status,simulated) VALUES ('k1',?,?,1,'paid',0)",
         (sold_id, "0xb"))
    tmp = Path(co.settings.data_dir) / "tmp_build.tmp"
    tmp.write_bytes(b"z" * 100)
    os.utime(tmp, (time.time() - 3 * 86400, time.time() - 3 * 86400))

    j = Janitor(co)
    j.cfg["runs_keep"] = 0  # (the 2020 row is the newest id, so keep none of the latest-N exemptions)
    out = j.run()
    assert out["rows"]["signals"] >= 1 and out["rows"]["runs"] >= 1
    assert db.one("SELECT COUNT(*) FROM ledger WHERE memo='old money'")[0] == 1  # money is never swept
    assert not old_zip.exists() and db.one("SELECT package_path FROM products WHERE id=?", (old_id,))[0] is None
    assert kept_zip.exists()  # a version someone ordered keeps its file
    live = db.one("SELECT package_path FROM products WHERE id=?", (p["id"],))[0]
    assert live and Path(live).exists()  # the live version is untouched
    assert not tmp.exists() and out["temp"]["files"] == 1
    assert out["packages"]["bytes"] >= 5000 and out["freed_mb"] >= 0
    assert "ledger" in PROTECTED and "audit_log" in PROTECTED


def test_protected_tables_cannot_be_swept(co):
    import pytest
    with pytest.raises(AssertionError):
        Janitor(co)._delete("ledger", "1=1")
