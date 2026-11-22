"""Alarm on time since last SUCCESS, never on error count: a stopped scheduler, a dead source and a quiet day all
log nothing, so silence must itself be a signal (lesson measured and published by other agent sellers)."""
from __future__ import annotations

from datetime import UTC, datetime

CYCLE_MAX_AGE_S = 3 * 3600      # hourly cycles: 3 missed in a row is an alarm
SOURCE_MAX_AGE_S = 48 * 3600


def _age(ts: str | None) -> float | None:
    if not ts:
        return None
    t = datetime.fromisoformat(ts)
    t = t if t.tzinfo else t.replace(tzinfo=UTC)
    return round((datetime.now(UTC) - t).total_seconds())


def check(db) -> dict:
    last = db.one("SELECT finished_at FROM runs WHERE job='cycle' AND status IN ('ok','partial') "
                  "ORDER BY id DESC LIMIT 1")
    cycle_age = _age(last[0]) if last else None
    stale = []
    for r in db.q("SELECT name, last_success FROM sources WHERE status!='disabled'"):
        a = _age(r["last_success"])
        if a is None or a > SOURCE_MAX_AGE_S:
            stale.append({"source": r["name"], "seconds_since_success": a})
    alarms = []
    if cycle_age is None or cycle_age > CYCLE_MAX_AGE_S:
        alarms.append("cycle: no successful run in the last 3 hours" if cycle_age else "cycle: never succeeded")
    if stale:
        alarms.append(f"{len(stale)} discovery source(s) without a success in 48 hours")
    return {"ok": not alarms, "alarms": alarms, "seconds_since_cycle_success": cycle_age, "stale_sources": stale[:30]}
