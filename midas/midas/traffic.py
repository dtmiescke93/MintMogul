"""First-party traffic counts: visits to your own store pages (and where they came from) and every click from those
pages out to a store. Daily counts only: no cookies, no IP addresses, no personal data, so no consent banner is needed.

    record_view(db, path, referrer, user_agent, utm_source="")   a public page was opened
    record_out(db, token, store, user_agent)                     a Buy button was clicked (logged, then redirected)
    summary(db, days)                                            {in: [{source, visits}], out: [{store, clicks}],
                                                                  by_page: {...}, by_store_out: {...}, visits, clicks}
"""
import re
import time
from urllib.parse import urlparse

BOT = re.compile(r"bot|crawl|spider|slurp|preview|monitor|headless|curl|wget|python-|go-http|lighthouse|facebookexternalhit"
                 r"|embedly|pingdom|uptime|scan", re.I)
SOURCES = [                     # (label, host or utm pattern)
    ("Pinterest", r"pinterest\.|pin\.it"), ("Google", r"google\."), ("Bing", r"bing\.com"), ("DuckDuckGo", r"duckduckgo\."),
    ("TikTok", r"tiktok\."), ("Facebook", r"facebook\.|fb\.com|fb\.me"), ("Instagram", r"instagram\."),
    ("YouTube", r"youtube\.|youtu\.be"), ("Reddit", r"reddit\."), ("X / Twitter", r"twitter\.|x\.com|t\.co"),
    ("Amazon", r"amazon\.|amzn\."), ("Etsy", r"etsy\."), ("eBay", r"ebay\."), ("Gumroad", r"gumroad\."),
    ("Email", r"mail\.|outlook\.|brevo|sendinblue|mailchimp|beehiiv|substack"),
]
STORE_OF_HOST = [("Polar", r"polar\.sh"), ("Amazon", r"amazon\.|amzn\.to"), ("Gumroad", r"gumroad\.com"), ("Etsy", r"etsy\.com"), ("eBay", r"ebay\.com"),
                 ("Lulu", r"lulu\.com"), ("Payhip", r"payhip\.com"), ("Shopify", r"myshopify\.com"),
                 ("Teachers Pay Teachers", r"teacherspayteachers\.com"), ("Barnes & Noble", r"barnesandnoble\.com")]


def _ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS traffic_daily (day TEXT, kind TEXT, page TEXT, label TEXT, n INTEGER DEFAULT 0,
            PRIMARY KEY (day, kind, page, label))""")


def _bump(db, kind, page, label):
    _ensure(db)
    db.x("""INSERT INTO traffic_daily(day,kind,page,label,n) VALUES(?,?,?,?,1)
            ON CONFLICT(day,kind,page,label) DO UPDATE SET n=n+1""", (time.strftime("%Y-%m-%d"), kind, page[:120], label[:40]))


def is_bot(user_agent):
    return not user_agent or bool(BOT.search(user_agent))


def source_of(referrer, utm_source="", own_host=""):
    """Where a visit came from, in plain words. Visits from your own pages are 'Your site'."""
    if utm_source:
        u = utm_source.lower()
        for label, pat in SOURCES:
            if re.search(pat, u) or label.lower().startswith(u[:4]):
                return label
        return utm_source[:30].title()
    host = (urlparse(referrer or "").hostname or "").lower()
    if not host:
        return "Direct / bookmarks"
    if own_host and (host == own_host or host.endswith("." + own_host)):
        return "Your site"
    for label, pat in SOURCES:
        if re.search(pat, host):
            return label
    return host[:40]


def store_of(url):
    host = (urlparse(url or "").hostname or "").lower()
    for label, pat in STORE_OF_HOST:
        if re.search(pat, host):
            return label
    return host[:40] or "Other"


def record_view(db, path, referrer, user_agent, utm_source="", own_host=""):
    if is_bot(user_agent):
        return None
    src = source_of(referrer, utm_source, own_host)
    if src == "Your site":                        # moving between your own pages is not a new visit
        return src
    _bump(db, "view", path, src)
    return src


def record_out(db, page, store, user_agent):
    if is_bot(user_agent):
        return
    _bump(db, "out", page, store)


def summary(db, days=7):
    _ensure(db)
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (days - 1) * 86400)) if days else "0000"
    rows = db.q("SELECT day, kind, page, label, n FROM traffic_daily WHERE day>=?", (since,))
    src, out, page_views, page_out, daily = {}, {}, {}, {}, {}
    for r in rows:
        if r["kind"] == "view":
            src[r["label"]] = src.get(r["label"], 0) + r["n"]
            page_views[r["page"]] = page_views.get(r["page"], 0) + r["n"]
            daily.setdefault(r["day"], [0, 0])[0] += r["n"]
        else:
            out[r["label"]] = out.get(r["label"], 0) + r["n"]
            page_out.setdefault(r["page"], {})
            page_out[r["page"]][r["label"]] = page_out[r["page"]].get(r["label"], 0) + r["n"]
            daily.setdefault(r["day"], [0, 0])[1] += r["n"]
    return {"in": [{"source": k, "visits": v} for k, v in sorted(src.items(), key=lambda kv: -kv[1])],
            "out": [{"store": k, "clicks": v} for k, v in sorted(out.items(), key=lambda kv: -kv[1])],
            "visits": sum(src.values()), "clicks": sum(out.values()),
            "page_views": page_views, "page_out": page_out,
            "daily": [{"day": d, "visits": v[0], "clicks": v[1]} for d, v in sorted(daily.items())]}
