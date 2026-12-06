"""Holiday gift guide on the store site (/gifts/): the fastest honest way to the first Amazon Associates sales.

Each section (kids, mom, dad, teachers, under $25...) lists gift ideas with a "See it on Amazon" button: a tagged
Amazon *search* link (allowed by the Associates program; nothing is scraped). Products the owner pasted in through
Add-by-link and that passed the bar appear first as "Our picks". Amazon's rules are followed: the required disclosure
line, no copied prices or product photos, links marked sponsored. Every click is counted (dashboard Traffic) before
the shopper goes to Amazon; only Amazon addresses are ever redirect targets.
"""
import html
import re
import time
from urllib.parse import quote_plus, urlparse

from . import affiliate, config

SECTIONS = [
    ("kids", "For kids 3-8", "creative, screen-free gifts young kids love"),
    ("mom", "For mom", "thoughtful, useful gifts for moms"),
    ("dad", "For dad", "practical and fun gifts for dads"),
    ("teachers", "For teachers", "thank-you gifts teachers actually use"),
    ("under25", "Stocking stuffers under $25", "small, popular gifts under $25"),
    ("home", "Cozy home", "cozy gifts for the home and winter nights"),
]
FALLBACK = {
    "kids": ["Kids art easel", "Washable markers set", "Magnetic tiles building set", "Kids coloring book set",
             "Play-Doh starter set", "Kids walkie talkies", "Sticker activity book", "Kids science kit"],
    "mom": ["Heated throw blanket", "Insulated tumbler", "Silk pillowcase", "Essential oil diffuser",
            "Personalized jewelry dish", "Electric mug warmer", "Bath gift set", "Weekly planner"],
    "dad": ["Multitool", "Grill tool set", "Insulated coffee mug", "Wireless earbuds", "Flannel shirt",
            "Beard grooming kit", "Headlamp", "Leather wallet"],
    "teachers": ["Teacher appreciation mug", "Desk organizer", "Insulated lunch bag", "Gel pens set",
                 "Classroom stickers", "Personalized stamp", "Hand cream gift set", "Tote bag for teachers"],
    "under25": ["Fuzzy socks", "Lip balm gift set", "Mini puzzle", "Hand warmers", "Phone stand", "Card game for families",
                "Scented candle", "Keychain flashlight"],
    "home": ["Sherpa throw blanket", "Hot cocoa gift set", "Electric fireplace heater", "String lights",
             "Weighted blanket", "Board game for families", "Cozy slippers", "Candle warmer lamp"],
}
WEEK = 7 * 86400
KEY = "_gift_ideas"


def _ideas(db, ask=None):
    """{section: [idea, ...]}: AI-written once a week (gift ideas only, no claims), static list when AI is unavailable."""
    cached = db.get_setting(KEY) or {}
    if cached.get("ts", 0) > time.time() - WEEK and cached.get("ideas"):
        return cached["ideas"]
    out = {}
    try:
        if ask is None:
            from . import llm
            ask = lambda p: llm.ask_json(p, default={})  # noqa: E731
        menu = "; ".join(f"{k}: {d}" for k, _, d in SECTIONS)
        r = ask("Holiday gift ideas for a US gift guide. For each section give 8 short product search phrases (2-5 words "
                "each, generic product types people search on Amazon, no brand names, nothing age-restricted or "
                f"regulated). Sections: {menu}. Reply JSON {{\"<section>\": [\"...\"]}}.") or {}
        for k, _, _ in SECTIONS:
            items = [str(x).strip()[:60] for x in (r.get(k) or []) if 1 <= len(str(x).split()) <= 6]
            if len(items) >= 4:
                out[k] = items[:8]
    except Exception:  # noqa: BLE001
        out = {}
    ideas = {k: out.get(k) or FALLBACK[k] for k, _, _ in SECTIONS}
    from . import guardrails
    ideas = {k: [i for i in v if guardrails.check_product(i, "", avenue="affiliate")[0]] for k, v in ideas.items()}
    db.set_setting(KEY, {"ts": time.time(), "ideas": ideas})
    return ideas


def search_url(phrase):
    """Amazon search link with the owner's Associates tag (search pages earn like product pages)."""
    tag = config.secret("AMAZON_ASSOC_TAG")
    return f"https://www.amazon.com/s?k={quote_plus(phrase)}" + (f"&tag={quote_plus(tag)}" if tag else "")


def _picks(db):
    from . import commission_lane
    out = []
    for r in commission_lane.listing(db, "approved", 30):
        host = (urlparse(r["url"] or "").hostname or "").lower()
        if host.endswith("amazon.com"):
            out.append({"id": r["id"], "title": r["title"], "url": affiliate.tag_url(r["url"])[0]})
    return out


def target(db, key):
    """Where /gifts/go/<key> sends the shopper: an Amazon address only, tagged. None if unknown."""
    if key.startswith("p") and key[1:].isdigit():
        p = next((x for x in _picks(db) if x["id"] == int(key[1:])), None)
        url = p["url"] if p else None
    else:
        m = re.match(r"^([a-z0-9]+)-(\d+)$", key or "")
        ideas = _ideas(db) if m else {}
        lst = ideas.get(m.group(1), []) if m else []
        url = search_url(lst[int(m.group(2))]) if m and int(m.group(2)) < len(lst) else None
    host = (urlparse(url or "").hostname or "").lower()
    return url if url and (host == "www.amazon.com" or host == "amazon.com") else None


def render(db):
    """(status, html) for /gifts/."""
    from . import site
    esc = html.escape
    ideas = _ideas(db)
    year = time.strftime("%Y")
    css = ("<style>.gg{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;margin:12px 0 28px}"
           ".gi{border:1px solid #e4e7ec;border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:10px;background:#fff}"
           ".gi b{font-size:1.02em}.gi a{margin-top:auto;text-align:center;background:#0e6b5a;color:#fff;border-radius:10px;"
           "padding:9px 12px;text-decoration:none;font-weight:600}.disc{font-size:.85em;color:#667085}</style>")
    parts = [css, f"<h1>Holiday Gift Guide {year}</h1>",
             "<p>Gift ideas we'd actually give, sorted by who you're shopping for. Each button opens the gift on Amazon.</p>",
             f'<p class="disc">{esc(affiliate.AMAZON_LINE)}</p>']
    picks = _picks(db)
    if picks:
        parts.append("<h2>Our picks</h2><div class=\"gg\">" + "".join(
            f'<div class="gi"><b>{esc(p["title"][:90])}</b><a href="/gifts/go/p{p["id"]}" rel="sponsored nofollow">See it on Amazon</a></div>'
            for p in picks[:12]) + "</div>")
    for k, name, _ in SECTIONS:
        items = ideas.get(k) or []
        if not items:
            continue
        parts.append(f"<h2 id=\"{k}\">{esc(name)}</h2><div class=\"gg\">" + "".join(
            f'<div class="gi"><b>{esc(i[:1].upper() + i[1:])}</b><a href="/gifts/go/{k}-{n}" rel="sponsored nofollow">'
            f'See it on Amazon</a></div>' for n, i in enumerate(items)) + "</div>")
    parts.append(f'<p class="disc">{esc(affiliate.AMAZON_LINE)} Prices and availability are shown on Amazon.</p>')
    body = "".join(parts)
    return 200, site._layout(f"Holiday Gift Guide {year}: Gift Ideas for Kids, Mom, Dad and Teachers",
                             "Holiday gift ideas sorted by who you're shopping for: kids, mom, dad, teachers and stocking "
                             "stuffers under $25.", body, "/gifts/", theme="northvale")


def share_text():
    base = (config.secret("SITE_URL") or config.secret("PUBLIC_URL") or "").rstrip("/")
    return (f"Still shopping? I put together a holiday gift guide: ideas for kids, mom, dad, teachers and stocking "
            f"stuffers under $25. {base}/gifts/")



