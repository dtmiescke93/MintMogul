"""Engine and bookkeeping problems found by the live-mode simulation (2026-12-21)."""
import threading
import time

from midas import board, config, db as dbm, doctor, engine as E, notify, sales_sync, selfheal, walmart_gaps


def mk(tmp_path):
    return dbm.DB(str(tmp_path / "a.db"), quiet=True)


def test_a_marketplace_sale_is_never_credited_to_an_unrelated_product(tmp_path):
    db = mk(tmp_path)
    a = db.insert("products", name="Exact Math", avenue="software_tools", status="testing", price=19)
    db.insert("products", name="Lens", avenue="software_tools", status="testing", price=19)
    assert sales_sync.match_product(db, "x") is None and sales_sync.match_product(db, "Camera Lens Cleaner Kit") is None
    assert sales_sync.match_product(db, "Exact Math") == a and sales_sync.match_product(db, "Exact Math, Python library") == a
    sales_sync.record_sale(db, "Exact Math Workbook", 20, 1, "walmart", sale_id="1", skus=["rs-012345678905"])
    assert db.one("SELECT product_id p FROM ledger")["p"] in (0, None)                # a distributor item, whatever its name


def test_no_listing_fee_is_booked_for_a_store_nobody_connected(tmp_path):
    db = mk(tmp_path)
    config.set(db, "mode", "live")
    db.book(0, "revenue", 5000, simulated=False)                                     # there is money to spend
    eng = E.Engine(db=db, seed=1)
    for i in range(6):
        db.insert("products", name=f"Tool {i} for testers", avenue="software_tools", status="testing", price=19, niche="testers")
    for _ in range(60):
        eng.cycle += 1
        eng.organic_cycle()
    assert not db.one("SELECT 1 FROM ledger WHERE kind='fee' AND simulated=0")


def test_program_suggestions_stay_in_the_app_and_never_drown_real_alerts(tmp_path, monkeypatch):
    db = mk(tmp_path)
    config.set(db, "mode", "live")
    pings = []
    monkeypatch.setattr(notify, "send", lambda *a, **k: pings.append(a))
    b = board.Board(db)
    b.add_human_task("program", "Amazon: join something")
    b.add_human_task("compliance", "Send the certificate")
    assert len(pings) == 1 and len(db.get_setting("_human_tasks")) == 2


def test_two_threads_adding_tasks_never_lose_one(tmp_path):
    db = mk(tmp_path)
    b = board.Board(db)
    ts = [threading.Thread(target=lambda k=k: [(b.add_human_task("program", f"b{k}-{i}"), doctor._task(db, f"d{k}-{i}", f"d{k}-{i}")) for i in range(15)]) for k in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(db.get_setting("_human_tasks")) == 120


def test_a_daily_job_that_fails_runs_again_instead_of_waiting_for_tomorrow(tmp_path, monkeypatch):
    db = mk(tmp_path)
    eng = E.Engine(db=db, seed=1)
    selfheal.STATE.clear()
    assert eng._slot("restock_scan", tuple(range(24)))
    monkeypatch.setattr(selfheal, "diagnose", lambda *a: None)
    eng._run("restock", lambda: 1 / 0)
    assert not eng._slot("restock_scan", tuple(range(24)))                             # cooling down first
    selfheal.STATE["restock"]["until"] = 0
    assert eng._slot("restock_scan", tuple(range(24)))                                 # then open again
    eng._run("restock", lambda: "ok")
    assert not eng._slot("restock_scan", tuple(range(24)))


def test_a_stuck_sales_thread_is_reported(tmp_path, monkeypatch):
    db = mk(tmp_path)
    pings = []
    monkeypatch.setattr(notify, "send", lambda *a, **k: pings.append(a))
    eng = E.Engine(db=db, seed=1)
    eng._sales_started = time.time() - 45 * 60
    eng._check_sales()
    eng._check_sales()
    assert len(pings) == 1
    eng._sales_started = None
    eng._check_sales()
    assert len(pings) == 1


def test_the_warehouse_restock_check_only_asks_when_we_use_the_warehouse(tmp_path):
    class WM:
        def configured(self): return True
        def restock(self): raise AssertionError("asked")
    assert walmart_gaps.restock_check(mk(tmp_path), wm=WM())["restock_proposals"] == 0
