"""Goldloop seasons & markets: knows the time of year and what sells when (US retail calendar).

Every event has a lead time: products are built during 'prepare', marketed during 'promote', pushed in 'last call'.
Used by the scout (seeds), the channels (topics), the feeder (focus) and the ad team (season angles), so Goldloop
makes Halloween printables in August, not on October 30.

    phase(today)   -> [{"event", "date", "phase", "days_left", "themes", "lines", "note"}]
    themes()       -> search/topic words for what is coming up now
    market_notes() -> how the market behaves this month (ad prices, buyer mood, platform deadlines)
"""
import datetime as dt


def _nth_weekday(y, m, wd, n):
    d = dt.date(y, m, 1)
    d += dt.timedelta(days=(wd - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(y, m, wd):
    d = dt.date(y, m + 1, 1) - dt.timedelta(days=1) if m < 12 else dt.date(y, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - wd) % 7)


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
    return dt.date(y, month, ((h + l_ - 7 * m + 114) % 31) + 1)


# moving holidays: approximate dates (they follow the Hebrew / Islamic calendars; a day or two may differ)
MOVING = {"Ramadan": {2026: (2, 18), 2027: (2, 8), 2028: (1, 28), 2029: (1, 16), 2030: (1, 6)},
          "Eid al-Fitr": {2026: (3, 20), 2027: (3, 10), 2028: (2, 27), 2029: (2, 15), 2030: (2, 5)},
          "Passover": {2026: (4, 2), 2027: (4, 22), 2028: (4, 11), 2029: (3, 31), 2030: (4, 18)},
          "Hanukkah": {2026: (12, 5), 2027: (12, 25), 2028: (12, 13), 2029: (12, 2), 2030: (12, 21)}}


def _moving(y):
    out = []
    themes = {"Ramadan": ["ramadan", "islamic stories for kids", "ramadan activity"],
              "Eid al-Fitr": ["eid gifts for kids", "eid"], "Passover": ["passover", "seder for kids", "jewish books for kids"],
              "Hanukkah": ["hanukkah", "hanukkah gifts for kids", "jewish books for kids"]}
    for name, by_year in MOVING.items():
        if y in by_year:
            m, d = by_year[y]
            out.append((name, dt.date(y, m, d), 45, themes[name], ["kdp_books", "digital_products", "print_on_demand"],
                        "Date approximate (lunar calendar). Faith storybooks and activity books."))
    return out


def events(y):
    """(name, date, lead_days, themes, product lines that fit, note)"""
    thanks = _nth_weekday(y, 11, 3, 4)
    return [
        ("New Year", dt.date(y, 1, 1), 45, ["new year resolutions", "planner", "habit tracker", "goal setting"],
         ["digital_products", "kdp_books", "online_courses", "prompts_and_ai_tools"], "Planners and self-improvement peak in late Dec-Jan."),
        ("Valentine's Day", dt.date(y, 2, 14), 40, ["valentines", "love", "gift for her", "gift for him", "classroom valentines"],
         ["print_on_demand", "digital_products", "kdp_books", "affiliate"], ""),
        ("Tax season", dt.date(y, 4, 15), 75, ["tax checklist", "budget spreadsheet", "receipt organizer"],
         ["digital_products", "saas_micro_tools", "affiliate"], ""),
        ("St. Patrick's Day", dt.date(y, 3, 17), 30, ["st patricks", "lucky", "leprechaun"], ["print_on_demand", "digital_products", "kdp_books"], ""),
        ("Easter", _easter(y), 42, ["easter", "easter basket", "spring", "bunny"], ["kdp_books", "digital_products", "print_on_demand", "affiliate"],
         "Easter basket stuffers: kids' activity books sell well."),
        ("Mother's Day", _nth_weekday(y, 5, 6, 2), 35, ["mothers day", "gift for mom", "mom"], ["print_on_demand", "digital_products", "affiliate", "kdp_books"], ""),
        ("Graduation", dt.date(y, 5, 25), 40, ["graduation", "class of", "grad gift"], ["print_on_demand", "digital_products", "affiliate"], ""),
        ("Father's Day", _nth_weekday(y, 6, 6, 3), 35, ["fathers day", "gift for dad", "dad"], ["print_on_demand", "affiliate", "digital_products"], ""),
        ("Summer break", dt.date(y, 6, 10), 40, ["summer activities", "road trip games", "summer reading", "camp"],
         ["kdp_books", "digital_products", "affiliate"], "Screen-free kids' activities and travel games peak."),
        ("4th of July", dt.date(y, 7, 4), 30, ["4th of july", "patriotic", "fireworks", "bbq"], ["print_on_demand", "digital_products"], ""),
        ("Prime Day", dt.date(y, 7, 12), 21, ["prime day deals", "best deals"], ["affiliate", "social_commerce_affiliate"],
         "Amazon's July sale (exact dates vary): affiliate content and deal roundups."),
        ("Back to school", dt.date(y, 8, 15), 50, ["back to school", "teacher", "classroom", "school supplies", "homeschool"],
         ["digital_products", "kdp_books", "affiliate", "print_on_demand", "online_courses"], "Teachers buy printables and classroom decor in July-Aug."),
        ("Halloween", dt.date(y, 10, 31), 70, ["halloween", "costume", "spooky", "pumpkin"],
         ["kdp_books", "digital_products", "print_on_demand", "affiliate", "content_monetization"], "Second biggest season; start in August."),
        ("Thanksgiving", thanks, 35, ["thanksgiving", "gratitude", "fall"], ["digital_products", "kdp_books", "print_on_demand"], ""),
        ("Black Friday / Cyber Monday", thanks + dt.timedelta(days=4), 49, ["black friday deals", "cyber monday", "gift guide"],
         ["affiliate", "social_commerce_affiliate", "digital_products", "saas_micro_tools", "online_courses"], "Biggest affiliate week of the year."),
        ("Christmas", dt.date(y, 12, 25), 90, ["christmas", "stocking stuffers", "gift for", "advent", "elf", "winter"],
         ["kdp_books", "print_on_demand", "digital_products", "affiliate", "dropshipping", "content_monetization"],
         "KDP print + shipping: list by early November; last ship dates mid-December."),
    ] + _moving(y)


def phase(today=None, horizon=120):
    today = today or dt.date.today()
    out = []
    for y in (today.year, today.year + 1):
        for name, date, lead, themes, lines, note in events(y):
            days = (date - today).days
            if days < -3 or days > max(horizon, lead):
                continue
            ph = ("prepare" if days > lead * .5 else "promote" if days > 7 else "last call" if days >= 0 else "after")
            if days > lead:
                ph = "plan"
            out.append({"event": name, "date": date.isoformat(), "phase": ph, "days_left": days, "themes": themes,
                        "lines": lines, "note": note})
    return sorted(out, key=lambda e: e["days_left"])


def themes(today=None, k=8):
    act = [e for e in phase(today) if e["phase"] in ("prepare", "promote", "last call")]
    out = []
    for e in act:
        out += e["themes"][:3]
    return list(dict.fromkeys(out))[:k]


MONTH_NOTES = {
    1: "Ad prices drop after the holidays (cheapest CPMs of the year): good month to test ads. New-year planners peak.",
    2: "Quiet month; Valentine's last call early Feb. Good time to build spring and Easter products.",
    3: "Spring and Easter build-up; tax season helpers sell.",
    4: "Easter and Mother's Day promotion; graduation prep.",
    5: "Mother's Day, graduation, summer prep.",
    6: "Father's Day, summer break; build back-to-school now.",
    7: "Prime Day for affiliates; teachers start buying printables; build Halloween.",
    8: "Back to school peak; Halloween promotion starts; build Christmas books now (KDP needs time).",
    9: "Halloween promote; holiday gift products must be listed by the end of the month.",
    10: "Halloween last call; Q4 ad prices rising; holiday listings live; affiliate gift guides go up.",
    11: "Black Friday/Cyber Monday = biggest week; ads cost most but convert best; KDP Christmas books must be live.",
    12: "Last shipping dates mid-month; digital products sell to the last day; plan January.",
}


def market_notes(today=None):
    today = today or dt.date.today()
    return {"month": today.strftime("%B"), "note": MONTH_NOTES[today.month],
            "q4": today.month >= 10, "upcoming": [f"{e['event']} ({e['phase']}, {e['days_left']}d)" for e in phase(today)[:5]]}
