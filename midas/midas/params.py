"""Every number MIDAS runs on, in one place: what it is, its value, what it may be, and whether it agrees with the rest.

The values live in their modules (restock, stock, fulfill); this registry reads them live, lets the owner change the
editable ones (setting `params`, checked against each limit and against each other before anything is applied), and
checks the setup the numbers depend on (suppliers, store keys, email, mode). Ask MIDAS and the console read this, so
the agents, the code and the owner all see the same numbers.

apply(db) runs at every engine heartbeat: an owner change takes effect within a few minutes everywhere.
"""
import time

H, M = 3600, 60

# key: (module, attribute, unit, group, meaning, editable, low, high)
REG = {
    # ---- stock: never sell what can't ship
    "min_stock": ("restock", "MIN_STOCK", "units", "Stock", "Units a distributor must have before an item is offered anywhere (a supplier may set its own, higher)", True, 1, 500),
    "buffer": ("restock", "BUFFER", "units", "Stock", "Units always held back from the stores in case a distributor's count is a little off", True, 0, 100),
    "max_per_store": ("restock", "MAX_OFFER_QTY", "units", "Stock", "Most any one store shows for an item", True, 1, 500),
    "hot_cap": ("stock", "HOT_CAP", "units", "Stock", "Most a fast seller may show per store (2 days of its sales)", True, 1, 1000),
    "feed_refresh": ("stock", "REFRESH", "seconds", "Stock", "How often each distributor's feed is re-read", True, 5 * M, 6 * H),
    "feed_watch": ("stock", "WATCH_REFRESH", "seconds", "Stock", "How often a distributor is re-read while one of our items is sold out or low there", True, 2 * M, H),
    "feed_stale": ("stock", "FEED_STALE", "seconds", "Stock", "A feed that hasn't loaded for this long counts as 0 everywhere", True, H, 24 * H),
    "store_check": ("stock", "CHECK_EVERY", "seconds", "Stock", "How often each store's real counts are read back and corrected", True, 15 * M, 24 * H),
    "max_store_updates": ("stock", "MAX_PUSH", "per run", "Stock", "Store stock updates sent per run (lowering always first)", True, 50, 10000),
    # ---- pricing
    "undercut": ("restock", "UNDERCUT", "$", "Pricing", "Listed this much under the lowest competitor, or under the store's own price when there's none", True, 0, 50),
    "min_profit": ("restock", "MIN_PROFIT", "$", "Pricing", "Every sale keeps at least this after the store's fee, the item and shipping", True, 0.5, 500),
    "min_profit_hot": ("restock", "MIN_PROFIT_SCARCE", "$", "Pricing", "Lower minimum for high-demand items Walmart is out of", True, 0.5, 500),
    "fee_planned": ("restock", "REFERRAL", "share", "Pricing", "Store fee planned into every price (Walmart's top referral fee)", True, 0.05, 0.4),
    "max_price_step": ("restock", "MAX_STEP", "share", "Pricing", "Largest single price change", True, 0.01, 0.5),
    "min_price_move": ("restock", "MIN_PRICE_MOVE", "$", "Pricing", "Competitor moves smaller than this are ignored", True, 0, 20),
    "reprice_gap": ("restock", "REPRICE_GAP", "seconds", "Pricing", "Least time between two price changes on one listing", True, H, 7 * 86400),
    "reprice_daily_max": ("restock", "REPRICE_DAILY_MAX", "per day", "Pricing", "Price changes per day across the whole store", True, 1, 10000),
    "selling_well": ("restock", "SELLING_WELL", "sales/week", "Pricing", "Weekly sales that earn a $1 raise", True, 1, 1000),
    "max_extra_cut": ("restock", "MAX_EXTRA_CUT", "$", "Pricing", "Auto-repricing never goes more than this below the first price", True, 0, 100),
    # ---- choosing products
    "walmart_max_lag": ("restock", "WALMART_MAX_LAG", "days", "Products", "Most handling days a distributor may need for an item to go on Walmart (raise only if Walmart granted a lag-time exemption)", True, 0, 10),
    "min_reviews": ("restock", "MIN_REVIEWS", "reviews", "Products", "Reviews a Walmart page needs to count as a proven seller", True, 0, 100000),
    "min_rating": ("restock", "MIN_RATING", "stars", "Products", "Rating a Walmart page needs to count as a proven seller", True, 1, 5),
    "large_stock": ("restock", "LARGE_STOCK", "units", "Products", "Distributor units that count as plenty (allows the lower hot-item profit)", True, 10, 100000),
    "queue_max": ("restock", "QUEUE_MAX", "items", "Products", "Items tracked at once (waiting + listed)", True, 100, 100000),
    # ---- orders
    "orders_per_run": ("fulfill", "MAX_PER_RUN", "orders", "Orders", "Orders placed with distributors per 5-minute pass", True, 10, 5000),
    "cancel_window": ("fulfill", "CANCEL_WINDOW", "seconds", "Orders", "No distributor can ship and the ship-by is this close: the Walmart line is cancelled (others: you're asked)", True, 2 * H, 72 * H),
    "late_alert": ("fulfill", "LATE_ALERT", "seconds", "Orders", "Ship-by this close with no tracking: Needs you + phone alert", True, H, 48 * H),
    "tracking_lookback": ("fulfill", "TRACK_LOOKBACK_DAYS", "days", "Orders", "How far back tracking emails from distributors are searched", True, 3, 90),
    "default_ship_by": ("fulfill", "DEFAULT_SHIP_BY", "seconds", "Orders", "Ship-by assumed when a store gives none", True, 12 * H, 7 * 86400),
    "email_daily_max": ("fulfill", "EMAIL_DAILY_MAX", "emails", "Orders", "Purchase orders sent by email per day (Gmail allows 500, Workspace 2,000)", True, 10, 2000),
    "retry_after": ("fulfill", "RETRY", "seconds", "Orders", "Waits between tries when an order can't be placed", False, None, None),
    # ---- hunters: ad spy + Reddit buyers (collected through Apify, never from GitHub)
    "hunt_budget_usd": ("apify", "BUDGET_USD", "$ a month", "Hunters", "Most the ad spy and the Reddit buyer hunter spend on Apify a month ($5 is Apify's free monthly credit)", True, 0, 500),
    "ad_spy_min_score": ("ad_spy", "WIN", "score", "Hunters", "Score (0-100) an advertised product needs to count as an ad winner (long-running, many versions, rising, not crowded)", True, 30, 100),
    "reddit_min_intent": ("reddit_hunter", "BUYER", "score", "Hunters", "Buy-intent score (0-100) a Reddit post needs to count as a buyer", True, 10, 100),
}

# Fixed facts the agents need, read-only (job times in Central time).
SCHEDULE = [
    ("Orders: in, to distributor, tracking, to store", "every 5 min"),
    ("Stock: feeds, every store, refills", "every 5 min (each feed every 15, sold-out items every 5)"),
    ("Sales sync from the stores", "every 10 min"),
    ("Self-check: every selling rule, safe fixes made", "every 15 min"),
    ("Restock scan: new items + prices", "3, 9, 15, 21 h"),
    ("Restock sync: Walmart feed check, cross-list to eBay/Amazon", "every 90 min"),
    ("Research teams", "0, 6, 12, 18 h"),
    ("Web leads", "1, 7, 13, 19 h"),
    ("Market trends", "4 h"),
    ("Digital tools packaged", "5 h"),
    ("Daily commerce batch", "7 h"),
    ("Backups", "2 h nightly"),
]


def _mod(name):
    import importlib
    return importlib.import_module(f"midas.{name}")


def value(key):
    m, a = REG[key][0], REG[key][1]
    return getattr(_mod(m), a)


def _defaults():
    d = getattr(_defaults, "_d", None)
    if d is None:
        d = _defaults._d = {k: value(k) for k in REG}
    return d


def _num(v):
    f = float(v)
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError("not a number")
    return f


def relations(v):
    """Rules the numbers must keep with each other -> [problem]."""
    bad = []
    if v["buffer"] >= v["min_stock"]:
        bad.append("Held-back units must be fewer than the minimum stock, or nothing could ever be offered")
    if v["max_per_store"] > v["hot_cap"]:
        bad.append("A fast seller's limit can't be under the normal per-store limit")
    if v["min_profit_hot"] > v["min_profit"]:
        bad.append("The hot-item minimum profit can't be above the normal minimum")
    if not v["feed_watch"] <= v["feed_refresh"] < v["feed_stale"]:
        bad.append("Feed timing must be: sold-out watching <= normal re-read < counted-as-0")
    if v["late_alert"] > v["cancel_window"]:
        bad.append("The late alert must come before (closer to ship-by than) the cancel window")
    if v["fee_planned"] < 0.15:
        bad.append("Planned store fee is under Walmart/Amazon's 15%: some sales would earn less than the minimum")
    return bad


def apply(db):
    """Owner overrides -> module values (invalid or contradictory ones are ignored and reported)."""
    over = db.get_setting("params") or {}
    d = _defaults()
    v = dict(d)
    try:                                       # restock also reads the older `undercut` setting: keep them one value
        if "undercut" not in over and db.get_setting("undercut") not in (None, ""):
            v["undercut"] = float(db.get_setting("undercut"))
    except (TypeError, ValueError):
        pass
    for k, x in over.items():
        if k in REG and REG[k][5]:
            try:
                n = _num(x)
                lo, hi = REG[k][6], REG[k][7]
                if lo <= n <= hi:
                    v[k] = int(n) if isinstance(d[k], int) else n
            except (TypeError, ValueError):
                pass
    if relations(v):
        v = dict(d, **{k: x for k, x in v.items() if k not in over})   # contradictory set: keep the defaults
    for k, x in v.items():
        if REG[k][5]:
            setattr(_mod(REG[k][0]), REG[k][1], x)
    return v


def set_values(db, changes):
    """Owner (console or Ask MIDAS): {key: value} -> applied, or {"error"} saying exactly which and why."""
    over = dict(db.get_setting("params") or {})
    trial = {k: value(k) for k in REG}
    for k, x in (changes or {}).items():
        if k not in REG:
            return {"error": f"unknown setting '{k}'. Settings: {', '.join(sorted(REG))}"}
        if not REG[k][5]:
            return {"error": f"'{k}' is fixed"}
        if x in (None, "", "default"):
            over.pop(k, None)
            trial[k] = _defaults()[k]
            continue
        try:
            n = _num(x)
        except (TypeError, ValueError):
            return {"error": f"'{k}' needs a number"}
        lo, hi = REG[k][6], REG[k][7]
        if not lo <= n <= hi:
            return {"error": f"'{k}' must be between {_show(k, lo)} and {_show(k, hi)}"}
        n = int(n) if isinstance(_defaults()[k], int) else n
        over[k], trial[k] = n, n
    bad = relations(trial)
    if bad:
        return {"error": "; ".join(bad)}
    db.set_setting("params", over)
    if "undercut" in changes:
        db.set_setting("undercut", trial["undercut"])
    apply(db)
    db.log("info", "params", "owner changed: " + ", ".join(f"{k}={_show(k, value(k))}" for k in changes))
    return {"ok": True, "values": {k: value(k) for k in changes}}


def _show(k, x):
    u = REG[k][2]
    if isinstance(x, (tuple, list)):
        return ", ".join(_show(k, i) for i in x)
    if u == "seconds":
        return f"{x / 86400:g} days" if x >= 86400 and x % 86400 == 0 else f"{x / H:g} h" if x >= H else f"{x / M:g} min"
    if u == "$":
        return f"${x:,.2f}"
    if u == "share":
        return f"{x * 100:g}%"
    return f"{x:g} {u}" if isinstance(x, (int, float)) else str(x)


# ------------------------------------------------------------------ the setup the numbers depend on
def setup_checks(db):
    """Everything that would make selling, stock or orders fail -> [{level: stop|warn, area, problem, fix}]."""
    from . import config, restock
    out = []

    def add(level, area, problem, fix):
        out.append({"level": level, "area": area, "problem": problem, "fix": fix})

    sups = db.get_setting("suppliers") or []
    health = db.get_setting("_feed_health") or {}
    if not sups:
        add("stop", "Suppliers", "No distributor added, so nothing physical can be listed or shipped",
            "Distributors > Your suppliers > Add supplier, once a US distributor approves your account")
    for s in sups:
        n = s.get("name", "?")
        if s.get("paused"):
            add("warn", "Suppliers", f"{n} is paused: its items count as 0", "Resume it under Your suppliers")
            continue
        if not str(s.get("feed_url", "")).startswith("https://"):
            add("stop", "Suppliers", f"{n} has no product feed address", "Edit it: add their feed (CSV or JSON)")
        if not s.get("returns"):
            add("stop", "Suppliers", f"{n} isn't marked as taking returns; Walmart requires it, so none of its items list",
                "Edit it: tick 'Takes returns' if their agreement includes returns")
        mk = [m.lower() for m in s.get("marketplaces") or ["walmart"]]
        if "walmart" not in mk:
            add("warn", "Suppliers", f"{n} doesn't allow Walmart: its items are only offered where allowed ({', '.join(mk)})",
                "Edit it if their agreement allows more stores")
        if not (s.get("order_email") or s.get("order_url")):
            add("stop", "Suppliers", f"{n} has no order email or order API: sales can't be sent to it", "Edit it: add where orders go")
        if s.get("ship") in (None, ""):
            add("warn", "Suppliers", f"{n} has no shipping cost: $6.00 per item is assumed in every price",
                "Edit it: enter their dropship shipping per item")
        if s.get("handling_days") in (None, ""):
            add("stop", "Suppliers", f"{n} has no handling days, so none of its items list (each store's ship-by promise "
                "needs it)", "Edit it: business days from order to carrier")
        elif int(s["handling_days"]) > value("walmart_max_lag") and "walmart" in mk:
            add("warn", "Suppliers", f"{n} needs {s['handling_days']} handling days; Walmart allows {value('walmart_max_lag')} "
                "without a lag-time exemption, so its items stay off Walmart", "Ask Walmart for an exemption, or pick faster items")
        if "ebay" in mk and not (s.get("ship_from_city") and s.get("ship_from_state") and s.get("ship_from_zip")):
            add("warn", "Suppliers", f"{n} has no ships-from city/state/ZIP: eBay requires the real item location, so its "
                "items aren't put on eBay", "Edit it: their warehouse city, state and ZIP")
        ms = s.get("min_stock")
        if ms not in (None, "") and float(ms) <= value("buffer"):
            add("warn", "Suppliers", f"{n}'s minimum stock ({ms}) isn't above the held-back units ({value('buffer')})",
                "Raise its minimum stock")
        h = health.get(n) or {}
        if h.get("err") and (h.get("err_ts") or 0) > (h.get("ok_ts") or 0):
            add("stop" if time.time() - (h.get("ok_ts") or 0) > value("feed_stale") else "warn", "Suppliers",
                f"{n}'s feed isn't loading: {h['err'][:90]}", "Check the feed address and key under Your suppliers")
    if any(s.get("order_email") for s in sups):
        try:
            from . import gmail_composio
            if not gmail_composio.ready():
                add("stop", "Orders", "Orders go to a supplier by email, but your Gmail isn't connected", "Connect Gmail in Composio")
        except Exception:  # noqa: BLE001
            pass
    from . import connectors
    for name, label, keys in (("walmart", "Walmart", "WALMART_CLIENT_ID and WALMART_CLIENT_SECRET"),
                              ("ebay", "eBay", "the eBay keys (and finish the deletion-notification page)"),
                              ("amazon_sp", "Amazon", "the Amazon SP-API keys")):
        try:
            c = connectors.get(name)
            ok = bool(c and c.configured())
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            add("stop" if name == "walmart" else "warn", "Stores", f"{label} isn't connected: nothing sells or syncs there",
                f"Add {keys} as GitHub secrets")
    try:
        from . import notify
        if not notify.enabled():
            add("warn", "Alerts", "Phone alerts are off: you won't hear about late orders or broken feeds", "Add an NTFY_TOPIC GitHub secret and subscribe to that topic in the free ntfy phone app")
    except Exception:  # noqa: BLE001
        pass
    if not (config.secret("WALMART_IO_CONSUMER_ID") and config.secret("WALMART_IO_PRIVATE_KEY")):
        add("stop", "Stores", "The product picker can't read Walmart's prices, stock and reviews, so it picks nothing to list",
            "Make a free walmart.io developer account and add WALMART_IO_CONSUMER_ID and WALMART_IO_PRIVATE_KEY as GitHub secrets")
    if not config.secret("APIFY_TOKEN"):
        add("warn", "Hunters", "The ad spy and the Reddit buyer hunter are idle: no Apify account connected",
            "Make a free account at apify.com, copy the API token (Settings > Integrations) and add it as the GitHub secret APIFY_TOKEN")
    if config.get(db, "mode") != "live":
        add("warn", "Mode", "Practice mode: orders and listings are simulated", "Switch to Real when stores and a supplier are set up")
    for p in relations({k: value(k) for k in REG}):
        add("stop", "Settings", p, "Change the numbers under Settings > Rules")
    return out


def view(db):
    """Console + Ask MIDAS: every number with its meaning, plus the setup checks."""
    over = db.get_setting("params") or {}
    d = _defaults()
    groups = {}
    for k, (m, a, u, g, meaning, ed, lo, hi) in REG.items():
        x = value(k)
        groups.setdefault(g, []).append({"key": k, "value": x, "shown": _show(k, x), "unit": u, "meaning": meaning,
                                         "editable": ed, "changed": k in over, "default": _show(k, d[k]),
                                         "low": lo, "high": hi})
    from . import hub
    fees = {k: f"{p * 100:g}%" + (f" + ${f:.2f}" if f else "") for k, (p, f) in hub.FEES.items()}
    return {"groups": groups, "schedule": SCHEDULE, "fees": fees, "checks": setup_checks(db)}


def brief():
    """One compact paragraph of the live numbers for the agent's prompt."""
    v = {k: value(k) for k in REG}
    return (f"Stock: offer only with {v['min_stock']}+ distributor units (a supplier may require more), hold back "
            f"{v['buffer']}, split the rest across the stores it's on, at most {v['max_per_store']} per store "
            f"({v['hot_cap']} for fast sellers); sold-but-unplaced orders are held back; feeds read every "
            f"{_show('feed_refresh', v['feed_refresh'])} ({_show('feed_watch', v['feed_watch'])} when sold out), a feed down "
            f"{_show('feed_stale', v['feed_stale'])} counts as 0; stores read back every {_show('store_check', v['store_check'])}. "
            f"Pricing: ${v['undercut']:g} under the lowest competitor (or the store's price), keep >= ${v['min_profit']:g} profit "
            f"(${v['min_profit_hot']:g} hot items) after a {v['fee_planned'] * 100:g}% fee, item and shipping; one change per "
            f"{_show('reprice_gap', v['reprice_gap'])}, max {v['max_price_step'] * 100:g}% a step. Orders: every 5 min to the cheapest "
            f"distributor with stock that allows that store; cancel/ask {_show('cancel_window', v['cancel_window'])} before ship-by "
            f"if none can ship; alert {_show('late_alert', v['late_alert'])} before ship-by with no tracking. Names and descriptions: "
            f"Walmart's or the distributor's exact text, never written by us. Owner can change these: params tool.")
