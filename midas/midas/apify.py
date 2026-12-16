"""Apify: the scraping platform the ad spy and the Reddit buyer hunter collect through.

Owner (2026-12-16): scraping is allowed, just never through GitHub or any host whose rules ban it. MIDAS calls Apify's
API from the Fly server; Apify's actors do the collecting. MIDAS's own code never dodges a site's blocks.

Money: every run is priced before it starts (items x the actor's price per item) and refused if it would pass the
monthly budget (setting hunt_budget_usd, default $4.50, inside Apify's free $5 monthly credit).
"""
import json
import time
import urllib.parse
import urllib.request

BUDGET_USD = 4.50
DAY_MULT = 2                 # one day may spend at most 2 days' share (a few Run now taps can't empty the month)
API = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"


def _month():
    return time.strftime("%Y-%m")


def spent(db):
    s = db.get_setting("hunt_spend") or {}
    return float(s.get("usd", 0.0)) if s.get("month") == _month() else 0.0


def spent_today(db):
    s = db.get_setting("hunt_spend") or {}
    return float(s.get("day_usd", 0.0)) if s.get("day") == time.strftime("%Y-%m-%d") else 0.0


def _book(db, delta):
    """Add delta $ to this month's and today's spend (never below 0). Call holding db.lock."""
    day = time.strftime("%Y-%m-%d")
    db.set_setting("hunt_spend", {"month": _month(), "usd": round(max(0.0, spent(db) + delta), 6),
                                  "day": day, "day_usd": round(max(0.0, spent_today(db) + delta), 6)})


def budget(db):
    v = db.get_setting("hunt_budget_usd")
    return float(BUDGET_USD if v is None else v)


def _url(actor, max_items, cap_usd):
    """Apify enforces the cap itself too (maxTotalChargeUsd); the token travels in a header, never in the URL."""
    return API.format(actor=actor.replace("/", "~")) + "?" + urllib.parse.urlencode(
        {"maxItems": int(max_items), "maxTotalChargeUsd": f"{cap_usd:.4f}", "format": "json", "clean": "true"})


def _call(actor, inp, max_items, token, cap_usd, timeout=300):
    req = urllib.request.Request(_url(actor, max_items, cap_usd), data=json.dumps(inp).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read().decode() or "[]")
    return out if isinstance(out, list) else []


def run(db, actor, inp, max_items, price_per_item, run=None):
    """One actor run, within budget. -> (True, [items]) | (False, why). run(actor, input, max_items) for tests."""
    from . import config
    token = config.secret("APIFY_TOKEN")
    if not token:
        return False, "APIFY_TOKEN not set (free Apify account -> token -> GitHub secret APIFY_TOKEN)"
    cost = round(float(max_items) * float(price_per_item), 6)
    with db.lock:
        used, today, day_cap = spent(db), spent_today(db), budget(db) / 30 * DAY_MULT
        if used + cost > budget(db) + 1e-9:
            return False, f"monthly budget reached (${used:.2f} of ${budget(db):.2f})"
        if today + cost > day_cap + 1e-9:
            return False, f"today's budget reached (${today:.2f} of ${day_cap:.2f})"
        _book(db, cost)                                 # reserved before the call
    try:
        items = (run or (lambda a, i, n: _call(a, i, n, token, cost)))(actor, inp, max_items)
    except Exception as e:  # noqa: BLE001
        import socket
        from urllib.error import HTTPError
        timed_out = isinstance(e, (socket.timeout, TimeoutError)) or "timed out" in str(e).lower() or \
            (isinstance(e, HTTPError) and e.code in (408, 504))
        if not timed_out:                               # refused before it ran: nothing billed
            with db.lock:
                _book(db, -cost)
        return False, f"{type(e).__name__}: {str(e)[:160]}" + (" (kept as spent: Apify may still bill it)" if timed_out else "")
    items = [x for x in (items or []) if isinstance(x, dict)][:int(max_items)]
    with db.lock:                                       # bill what came back, not what was reserved
        _book(db, len(items) * float(price_per_item) - cost)
    seen = db.get_setting("apify_fields") or {}
    if items and actor not in seen:                     # first real run: remember the field names it returns
        seen[actor] = sorted(items[0].keys())[:60]
        db.set_setting("apify_fields", seen)
        db.log("info", "apify", f"{actor} returns fields: {', '.join(seen[actor])}")
    return True, items
