"""Organic engine: sells with $0 marketing budget.

Instead of money, the scarce resource is ACTIONS per cycle (listings, posts,
articles, videos, emails, partner invites). A Thompson-sampling planner spends
them where they are producing the most profit, learning per product and per
channel. Every action produces a real asset (a listing, a pin, a script, an
article...), stored in the content queue. Where an API is connected it is
published automatically; otherwise it is ready to post in one tap.

Channels:
  marketplace    cross-list on another marketplace with built-in buyers (Etsy, Amazon KDP, Fiverr, Redbubble...)
  free_listings  Google Shopping / Bing / Pinterest catalog free product listings
  seo            search-optimised articles and landing pages (slow to start, compounds)
  pinterest      pins (evergreen, long half-life)
  short_video    TikTok / Reels / Shorts scripts (spiky, occasionally viral)
  community      value-first posts in communities where allowed (rate-limited, never auto-posted)
  email          sends to the opted-in list it grows from visitors
  partners       commission-only affiliates/creators recruited through partner programs
"""
import math

from . import avenues, guardrails

# Calibrated to what NEW accounts realistically get (clicks per asset per day at full strength):
# a fresh Etsy/marketplace listing ~0.5, a pin ~0.1, an article on a new site ~0.5 after ~6 weeks,
# a short video ~1-2 clicks with a rare viral spike, a community post a few clicks once.
CHANNELS = {
    #               label                   peak clicks, ramp, half-life, buyer intent, max assets/product, cooldown
    "marketplace":   {"label": "Marketplace listings", "peak": 0.6, "ramp": 10, "half": 9999, "intent": 1.25, "max": None, "cool": 0},
    "free_listings": {"label": "Free shopping listings", "peak": 0.5, "ramp": 14, "half": 9999, "intent": 1.1, "max": 1, "cool": 0},
    "seo":           {"label": "SEO articles", "peak": 0.6, "ramp": 45, "half": 400, "intent": 1.0, "max": 25, "cool": 1},
    "pinterest":     {"label": "Pinterest pins", "peak": 0.12, "ramp": 3, "half": 60, "intent": 0.75, "max": 60, "cool": 0},
    "short_video":   {"label": "Short videos", "peak": 1.5, "ramp": 1, "half": 2, "intent": 0.45, "max": None, "cool": 0},
    "community":     {"label": "Community posts", "peak": 3.0, "ramp": 1, "half": 1.5, "intent": 0.7, "max": None, "cool": 6},
    "email":         {"label": "Email sends", "peak": 0.0, "ramp": 1, "half": 1.5, "intent": 1.6, "max": None, "cool": 4},
    "partners":      {"label": "Commission partners", "peak": 0.35, "ramp": 14, "half": 9999, "intent": 1.0, "max": 12, "cool": 2},
}
# New accounts are throttled (no reviews, no follower base, low domain authority). Reach grows with the
# account's track record: total sales so far unlock more distribution, like real marketplace ranking.
NEW_ACCOUNT_REACH = 0.45
PARTNER_COMMISSION = 0.30          # paid only when a partner's referral buys
MARKETPLACE_FEES = {"Etsy": 0.20}  # per listing; everything else listed here is free to list
AUTO_POST = {"pinterest", "seo", "email", "free_listings"}   # channels with connectors (when keys are set)
NEVER_AUTO = {"community"}         # always a human-posted draft: community rules differ everywhere


def state(d):
    d.setdefault("org", {})
    d.setdefault("org_stats", {})
    return d


def fit(avenue, ch):
    return avenues.AVENUES.get(avenue, {}).get("fit", {}).get(ch, 0.3)


def can_act(p, d, ch, cycle, wallet):
    if fit(p["avenue"], ch) < 0.15:
        return False
    c = CHANNELS[ch]
    assets = d["org"].get(ch, [])
    if ch == "marketplace":
        mkts = avenues.AVENUES[p["avenue"]]["marketplaces"]
        used = {a[2] for a in assets if len(a) > 2}
        nxt = [m for m in mkts if m not in used and MARKETPLACE_FEES.get(m, 0) <= wallet]
        return bool(nxt)
    if c["max"] is not None and len(assets) >= c["max"]:
        return False
    if c["cool"] and assets and cycle - assets[-1][0] < c["cool"]:
        return False
    if ch == "email" and d.get("subs", 0) < 20:
        return False
    return True


def next_marketplace(p, d, wallet):
    used = {a[2] for a in d["org"].get("marketplace", []) if len(a) > 2}
    free_first = sorted(avenues.AVENUES[p["avenue"]]["marketplaces"], key=lambda m: MARKETPLACE_FEES.get(m, 0))
    for m in free_first:
        if m not in used and MARKETPLACE_FEES.get(m, 0) <= wallet:
            return m
    return None


def plan(products, capacity, cycle, wallet, rng):
    """Spend `capacity` actions across (product, channel) pairs by sampled profit per action."""
    pairs = []
    for p in products:
        d = p["_d"]
        unit = max(0.5, p.get("_unit", 5))
        for ch in CHANNELS:
            if not can_act(p, d, ch, cycle, wallet):
                continue
            st = d["org_stats"].get(ch, {"actions": 0, "clicks": 0, "orders": 0})
            prior = CHANNELS[ch]["peak"] or 0.5
            # clicks per action ~ Gamma(prior + observed), conversion ~ Beta
            cpa = rng.gammavariate(1 + st["clicks"], 1.0 / (1 / max(0.2, prior * fit(p["avenue"], ch)) + st["actions"]))
            cvr = rng.betavariate(1 + st["orders"], 40 + max(0, st["clicks"] - st["orders"]))
            val = cpa * cvr * CHANNELS[ch]["intent"] * unit
            if p["status"] in ("winner", "scaling"):
                val *= 1.5
            pairs.append([val, p, ch, 0])
    actions = []
    while capacity > 0 and pairs:
        pairs.sort(key=lambda x: -x[0])
        best = pairs[0]
        val, p, ch, n = best
        actions.append((p, ch))
        capacity -= 1
        best[3] += 1
        best[0] *= 0.72            # diminishing returns on the same product/channel this cycle
        if ch in ("marketplace", "free_listings", "community", "email") or \
                (CHANNELS[ch]["max"] and len(p["_d"]["org"].get(ch, [])) + best[3] >= CHANNELS[ch]["max"]):
            pairs.pop(0)           # one per cycle for these
    return actions


def record_action(p, d, ch, cycle, rng, quality=None, marketplace=None):
    q = quality if quality is not None else max(0.2, min(3.0, rng.lognormvariate(-0.1, 0.5)))
    if ch == "short_video" and rng.random() < 0.02:
        q *= rng.uniform(5, 25)    # the occasional viral video
    asset = [cycle, round(q, 3)] + ([marketplace] if marketplace else [])
    d["org"].setdefault(ch, []).append(asset)
    if len(d["org"][ch]) > 80:     # keep state small: fold oldest into an evergreen baseline
        old = d["org"][ch].pop(0)
        d.setdefault("org_base", {})
        if CHANNELS[ch]["half"] > 100:
            d["org_base"][ch] = d["org_base"].get(ch, 0) + old[1]
    st = d["org_stats"].setdefault(ch, {"actions": 0, "clicks": 0, "orders": 0, "revenue": 0.0})
    st["actions"] += 1
    return asset


def traffic(product, d, cycle, rng, appeal):
    """Clicks per channel today from every asset ever created (simulation)."""
    out = {}
    a = max(0.05, appeal) ** 0.6
    for ch, assets in d.get("org", {}).items():
        c = CHANNELS[ch]
        f = fit(product["avenue"], ch)
        total = 0.0
        for asset in assets:
            age = cycle - asset[0]
            if age < 0:
                continue
            ramp = min(1.0, (age + 1) / c["ramp"])
            decay = 0.5 ** (age / c["half"])
            total += c["peak"] * asset[1] * ramp * decay
        total += c["peak"] * d.get("org_base", {}).get(ch, 0)
        if ch == "email":
            last = assets[-1][0] if assets else -99
            total = d.get("subs", 0) * 0.02 * (1 if cycle == last else 0)
        trust = min(1.0, NEW_ACCOUNT_REACH + 0.55 * min(1.0, product.get("orders", 0) / 40))
        lam = total * f * a * trust
        if lam <= 0:
            continue
        clicks = int(rng.gauss(lam, math.sqrt(lam))) if lam > 30 else _poisson(rng, lam)
        if clicks > 0:
            out[ch] = clicks
    return out


def _poisson(rng, lam):
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


# ---------------------------------------------------------------- content --
TEMPLATES = {
    "marketplace": ("{name}", "{name} - made for {niche}. Instant, practical and ready to use. Tags: {tags}"),
    "free_listings": ("{name}", "Product feed entry for {name}: title, price ${price}, category, image, link."),
    "seo": ("The complete guide to {topic} for {niche}", "Outline: 1) the problem {niche} face 2) step-by-step fix "
            "3) tools that help (featuring {name}) 4) FAQ. Target keyword: '{topic} for {niche}'."),
    "pinterest": ("{hook}", "{name}: {benefit}. Save this for later."),
    "short_video": ("{hook}", "HOOK (0-2s): {hook}\nBEAT 1: the problem {niche} know too well\nBEAT 2: show {name} solving it\n"
                    "BEAT 3: result in seconds\nCTA: link in bio"),
    "community": ("How I handle {topic} as one of the {niche}", "Sharing what worked for me: [3 practical tips]. "
                  "I also made a {name} for this - happy to share if it's allowed here. (Disclosure: I sell it.)"),
    "email": ("{hook}", "Quick one: {benefit}. {name} is here: [link]\n\n-- Unsubscribe: [unsubscribe link] | [business address]"),
    "partners": ("Earn {commission}% promoting {name}", "Hi! We run a partner program for {name}: {commission}% commission on every "
                 "sale, free access to the product, ready-made creatives. Join here: [partner link]"),
}
HOOKS = ["Stop doing {topic} the hard way", "{niche}: this saves hours every week", "The {topic} shortcut nobody shows you",
         "I wish I had this when I started", "3 seconds to fix {topic}"]


def write_content(p, ch, rng, llm_fn=None, marketplace=None):
    niche = p.get("niche") or "busy people"
    topic = p["name"].split(" for ")[0].split(" (")[0].split(" in ")[0].lower().replace(" gig", "")
    if " in " in p["name"] and niche and niche[0].isupper():     # city-based offers
        niche = f"people in {niche}"
    fmt = dict(name=p["name"], niche=niche, topic=topic, price=p.get("price", 0),
               benefit=f"the easiest way to handle {topic}", commission=int(PARTNER_COMMISSION * 100),
               tags=", ".join(w for w in p["name"].lower().split() if len(w) > 3)[:120])
    fmt["hook"] = rng.choice(HOOKS).format(**fmt)
    title, body = TEMPLATES[ch]
    title, body = title.format(**fmt), body.format(**fmt)
    if llm_fn:
        d = llm_fn(f"""Write one {CHANNELS[ch]['label']} piece{' for ' + marketplace if marketplace else ''} to sell "{p['name']}"
to {niche}. Honest, specific, platform-native. {'Value-first; disclose that you sell it.' if ch == 'community' else ''}
{'Include [unsubscribe link] and [business address].' if ch == 'email' else ''}
Return JSON {{"title":"...","body":"..."}}""")
        if isinstance(d, dict) and d.get("title") and d.get("body"):
            title, body = str(d["title"])[:150], str(d["body"])[:3000]
    ok, why, body2 = guardrails.check_ad(title, body, is_affiliate=p["avenue"] in ("affiliate", "social_commerce_affiliate"))
    if not ok:
        title, body = TEMPLATES[ch][0].format(**fmt), TEMPLATES[ch][1].format(**fmt)
        body2 = body + (" #ad" if p["avenue"] in ("affiliate", "social_commerce_affiliate") and "#ad" not in body else "")
    return title, body2
