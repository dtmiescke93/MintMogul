"""Seasonal launch planner: times products for US shopping events, working backward to build-by deadlines.

Every event has the kinds of products shoppers buy for it. Each sales channel needs a different head start:
print-on-demand ~3 weeks before (listing has to index and collect early reviews), Amazon KDP paperbacks ~6 weeks,
digital downloads ~2 weeks, a factory run ~10 weeks (production + ocean freight + receiving).

Daily, the planner:
  - records upcoming-event topics into market intelligence (source "calendar"), stronger as the build-by date nears,
    so the hunter, the council and the distributor scouts all lean into what is about to be in season;
  - lists what must be built this week, per channel, before the window closes.
"""
import datetime as dt

LEAD_DAYS = {"print_on_demand": 21, "kdp_books": 42, "digital_products": 14, "factory_run": 70, "dropshipping": 21}


def _nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return dt.date(y, month, day)


def events(year):
    """(name, date, product themes). Dates computed per year (Thanksgiving, Mother's Day, Easter... move)."""
    tg = _nth_weekday(year, 11, 3, 4)
    return [
        ("New Year resolutions", dt.date(year, 1, 1), ["planner", "fitness", "organizer", "journal", "habit tracker"]),
        ("Valentine's Day", dt.date(year, 2, 14), ["valentine", "love", "heart", "couples gift", "galentine"]),
        ("St. Patrick's Day", dt.date(year, 3, 17), ["st patrick", "shamrock", "irish", "lucky"]),
        ("Easter", _easter(year), ["easter", "easter basket", "bunny", "spring"]),
        ("Mother's Day", _nth_weekday(year, 5, 6, 2), ["mom gift", "mother's day", "personalized mom", "garden"]),
        ("Graduation season", dt.date(year, 5, 25), ["graduation", "grad gift", "class of"]),
        ("Father's Day", _nth_weekday(year, 6, 6, 3), ["dad gift", "father's day", "grill", "fishing", "golf"]),
        ("Fourth of July", dt.date(year, 7, 4), ["fourth of july", "patriotic", "usa", "summer bbq"]),
        ("Back to school", dt.date(year, 8, 10), ["back to school", "school supply", "teacher", "classroom", "lunch"]),
        ("Halloween", dt.date(year, 10, 31), ["halloween", "costume", "spooky", "pumpkin", "trick or treat"]),
        ("Thanksgiving", tg, ["thanksgiving", "fall decor", "gratitude", "autumn"]),
        ("Black Friday / Cyber Monday", tg + dt.timedelta(days=1), ["gift set", "bundle", "stocking stuffer", "deal"]),
        ("Christmas", dt.date(year, 12, 25), ["christmas", "stocking stuffer", "ornament", "gift", "advent", "holiday"]),
        ("Football season kickoff", _nth_weekday(year, 9, 3, 1), ["football", "game day", "tailgate", "fantasy football"]),
        ("Spring sports", dt.date(year, 3, 26), ["baseball", "softball", "soccer", "lacrosse"]),
        ("Hockey season", dt.date(year, 10, 7), ["hockey", "skating", "winter sports"]),
        ("Summer camp / travel", dt.date(year, 6, 15), ["camping", "travel", "road trip", "summer activity"]),
        ("Teacher Appreciation Week", _nth_weekday(year, 5, 0, 1), ["teacher gift", "teacher appreciation"]),
        ("Memorial Day", _last_weekday(year, 5, 0), ["patriotic", "summer", "outdoor"]),
    ]


def upcoming(today=None, horizon=120):
    today = today or dt.date.today()
    out = []
    for y in (today.year, today.year + 1):
        for name, date, themes in events(y):
            days = (date - today).days
            if 0 <= days <= horizon:
                out.append({"event": name, "date": date.isoformat(), "days_away": days, "themes": themes,
                            "build_by": {ch: (date - dt.timedelta(days=lead)).isoformat() for ch, lead in LEAD_DAYS.items()}})
    return sorted(out, key=lambda e: e["days_away"])


def this_week(today=None):
    """What has to be started in the next 7 days so it's live in time, per channel."""
    today = today or dt.date.today()
    todo = []
    for e in upcoming(today, 200):
        for ch, lead in LEAD_DAYS.items():
            start = dt.date.fromisoformat(e["date"]) - dt.timedelta(days=lead)
            if 0 <= (start - today).days <= 7:
                todo.append({"event": e["event"], "channel": ch, "start_by": start.isoformat(), "themes": e["themes"]})
    return todo


def feed(db, today=None):
    """Push in-season themes into market intelligence so every other system leans into them."""
    from . import market_intel
    today = today or dt.date.today()
    n = 0
    for e in upcoming(today, 90):
        # strongest when the shortest channel's build-by date is close; still a signal 3 months out
        urgency = max(0.3, min(2.0, 2.0 - (e["days_away"] - LEAD_DAYS["print_on_demand"]) / 45))
        for theme in e["themes"]:
            market_intel.record(db, theme, "calendar", urgency)
            n += 1
    return n
