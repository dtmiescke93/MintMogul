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
    with pytest.raises(PermissionError):
        Janitor(co)._delete("ledger", "1=1")


def test_three_janitors_scheduled_quietly_and_instant_build_cleanup(built):
    from mintmogul.runtime import Scheduler
    clock = [50_000.0]
    s = Scheduler(built, cycle_minutes=60, social_minutes=10, clock=lambda: clock[0])
    s.cycle, s.social = (lambda: {}), (lambda: {})
    s.jobs.update(cycle=(3600, s.cycle), social=(600, s.social))
    runs_before = built.db.one("SELECT COUNT(*) FROM runs")[0]
    first = s.run_due()
    assert first["janitor_quick"] == "ok" and first["janitor_rows"] == "ok" and first["janitor_deep"] == "ok"
    assert built.db.one("SELECT COUNT(*) FROM runs")[0] == runs_before + 2  # only cycle + social are logged
    clock[0] += 5 * 60 + 1
    assert set(s.run_due()) == {"janitor_quick"}  # quick janitor runs every 5 minutes
    clock[0] += 10 * 60
    assert "janitor_rows" in s.run_due()
    # instant cleanup: after a build the scratch folder is gone and the live package remains
    from pathlib import Path
    assert not any((Path(built.settings.data_dir) / "build").glob("*"))
    live = built.db.q("SELECT package_path FROM products WHERE status='validated' AND package_path IS NOT NULL")
    assert live and all(Path(r[0]).exists() for r in live)


def test_backup_stays_idle_while_primary_is_healthy_then_takes_over():
    from mintmogul.runtime import Standby
    t, up = [1000.0], [True]
    s = Standby("backup", "https://primary.example", takeover_s=600, clock=lambda: t[0], probe=lambda u: up[0])
    assert not s.should_work("cycle") and not s.should_work("social") and s.should_work("janitor_quick")
    up[0] = False
    t[0] += 61
    assert not s.should_work("cycle")  # primary just went down: wait before taking over
    t[0] += 600
    assert s.should_work("cycle") and not s.should_work("social")  # takeover, but never a second social voice
    up[0] = True
    t[0] += 61
    assert not s.should_work("cycle")  # primary back: hand over immediately
    assert Standby("", "").should_work("social")  # a primary always works
    assert Standby("backup", "http://insecure").should_work("cycle")  # misconfigured backup behaves as primary

def test_pending_review_product_files_are_not_swept(make_company):
    co = live_company(make_company)
    db = co.db
    slug = "pending-review-tool"
    package_dir = Path(co.settings.data_dir) / "products" / slug / "0.1.0"
    package_dir.mkdir(parents=True, exist_ok=True)
    package = package_dir / "draft.zip"
    package.write_bytes(b"owner-review-package")
    db.x(
        "INSERT INTO products (slug,version,name,category,status,manifest,package_path) VALUES (?,?,?,?,?,?,?)",
        (slug, "0.1.0", "Pending Review Tool", "utility", "draft", "{}", str(package)),
    )
    generated = Path(co.settings.data_dir) / "generated" / slug
    generated.mkdir(parents=True, exist_ok=True)
    source = generated / "source.py"
    source.write_text("# pending owner-review source")
    old = time.time() - 5 * 86400
    os.utime(generated, (old, old))
    os.utime(source, (old, old))

    Janitor(co).sweep_packages()

    assert package.exists()
    assert source.exists()
