"""The storefront's job loop survives a busy database instead of dying."""
import threading

from mintmogul import runtime


def test_loop_survives_a_failing_tick(monkeypatch):
    s = runtime.Scheduler.__new__(runtime.Scheduler)
    s.stop = threading.Event()
    n = {"i": 0}

    def run_due():
        n["i"] += 1
        if n["i"] == 1:
            raise __import__("sqlite3").OperationalError("database is locked")
        s.stop.set()
    s.run_due = run_due
    s.loop(tick_seconds=0)
    assert n["i"] == 2
