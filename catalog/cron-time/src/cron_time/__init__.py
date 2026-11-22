"""Cron & Time: next run times for cron expressions in any IANA time zone (DST-correct), time-zone conversion,
and ISO 8601 durations. Scheduling agents get exact answers instead of guesses."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ALIASES = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0",
           "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *"}
NAMES = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
         "nov": 11, "dec": 12, "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
BOUNDS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def _field(spec: str, lo: int, hi: int) -> set[int]:
    out = set()
    for part in spec.lower().split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
            if step < 1:
                raise ValueError("step must be >= 1")
        if part in ("*", "?"):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(NAMES.get(x, x)) for x in part.split("-", 1))
        else:
            a = int(NAMES.get(part, part))
            b = hi if step > 1 else a
        if not (lo <= a <= hi and lo <= b <= hi and a <= b):
            raise ValueError(f"value out of range in '{spec}' ({lo}-{hi})")
        out.update(range(a, b + 1, step))
    return out


def parse(expr: str):
    expr = ALIASES.get(expr.strip().lower(), expr.strip())
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("cron needs 5 fields: minute hour day-of-month month day-of-week")
    f = [_field(p, *BOUNDS[i]) for i, p in enumerate(parts)]
    if 7 in f[4]:
        f[4] = (f[4] - {7}) | {0}
    return f, parts


def next_runs(expr: str, tz: str = "UTC", n: int = 5, after: str | None = None) -> list[str]:
    (mins, hours, dom, months, dow), raw = parse(expr)
    zone = _zone(tz)
    start = datetime.fromisoformat(after).astimezone(zone) if after else datetime.now(zone)
    t = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
    dom_any, dow_any = raw[2] in ("*", "?"), raw[4] in ("*", "?")
    out, steps = [], 0
    while len(out) < n and steps < 600_000:
        steps += 1
        if t.month not in months:
            t = (t.replace(day=1, hour=0, minute=0) + timedelta(days=32)).replace(day=1)
            continue
        day_ok = (t.day in dom) if dow_any else (t.isoweekday() % 7 in dow) if dom_any else \
            (t.day in dom or t.isoweekday() % 7 in dow)  # cron: either matches when both are restricted
        if not day_ok:
            t = (t + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if t.hour not in hours:
            t = (t + timedelta(hours=1)).replace(minute=0)
            continue
        if t.minute not in mins:
            t += timedelta(minutes=1)
            continue
        local = datetime(t.year, t.month, t.day, t.hour, t.minute, tzinfo=zone)
        if local.astimezone(UTC).astimezone(zone).hour == t.hour:  # skip non-existent DST times
            out.append(local.isoformat())
        t += timedelta(minutes=1)
    return out


def _zone(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"unknown time zone '{tz}'") from e


def convert_time(iso: str, to_tz: str, from_tz: str | None = None) -> str:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_zone(from_tz or "UTC"))
    return dt.astimezone(_zone(to_tz)).isoformat()


DUR = re.compile(r"^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


def duration_seconds(d: str) -> float:
    m = DUR.match(d.strip().upper())
    if not m or d.strip().upper() in ("P", "PT"):
        raise ValueError("ISO 8601 duration like PT1H30M or P2DT3H (years/months not supported)")
    w, dd, h, mi, s = (float(x) if x else 0 for x in m.groups())
    return w * 604800 + dd * 86400 + h * 3600 + mi * 60 + s


def handle(request: dict) -> dict:
    """{"op": "next", "cron", "tz"?, "n"?, "after"?} | {"op": "convert", "time", "to", "from"?} |
    {"op": "duration", "duration"}"""
    op = request.get("op", "next")
    try:
        if op == "next":
            n = int(request.get("n", 5))
            if not 1 <= n <= 50:
                raise ValueError("n must be 1-50")
            return {"ok": True, "runs": next_runs(str(request.get("cron", "")), str(request.get("tz", "UTC")), n,
                                                  request.get("after"))}
        if op == "convert":
            return {"ok": True, "time": convert_time(str(request.get("time", "")), str(request.get("to", "UTC")),
                                                     request.get("from"))}
        if op == "duration":
            return {"ok": True, "seconds": duration_seconds(str(request.get("duration", "")))}
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)[:200]}
    return {"ok": False, "error": "op must be next, convert or duration"}
