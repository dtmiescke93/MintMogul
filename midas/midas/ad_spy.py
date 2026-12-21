"""Ad spy: which products competitors keep paying to advertise -> demand proof for products our distributors carry.

Works the way the paid spy tools (Minea, PiPiAds, BigSpy) rank ads, rebuilt clean-room for MIDAS:
  - an ad that has run a long time, in many versions, on more than one platform, with a shop button, is making money
    for someone (nobody pays for months to lose money);
  - many advertisers on the same product means a crowded product (score goes down);
  - fresh ads next to old ones means it's rising;
  - advertisers with 2+ winners are watched; their new ads are "launches" worth a look.
Winners matched (strictly) to a product in our catalog are saved by UPC in setting hunt_proven; the restock picker
treats that exact UPC as demand proof. Ads are evidence only: their text, images and names never go into our listings.

Collected through Apify from the Fly server (owner's rule: never through GitHub or a host that bans scraping).
Sources: Meta Ad Library (on), TikTok and Google ads (wired; on when setting ad_spy_actors names an actor for them).
"""
import hashlib
import json
import math
import threading
import re
import time
import urllib.parse

DAY = 86400
WIN = 60                     # score that makes a product an ad winner
MATCH = 0.8                  # share of a catalog product's words an ad must contain (brand/model words included)
PROVEN_DAYS, PROVEN_VERSIONS = 30, 3     # a "proven" ad: running this long, in this many versions
_RUN = threading.Lock()      # one ad-spy run at a time (engine slot vs. Run now)
QUERIES = 3                  # searches per day
KEEP_DAYS = 14               # ads seen within this many days count
SHARE = 0.55                 # share of the daily hunt budget for the ad spy (the rest: Reddit hunter)
ACTORS = {"meta": "curious_coder/facebook-ads-library-scraper", "tiktok": "", "google": ""}
PRICE = {"meta": 0.00075, "tiktok": 0.003, "google": 0.0012}     # $ per ad (Apify store prices; settings override)
SHOP = re.compile(r"shop|buy|order|get offer|add to cart|see more products", re.I)
STOP = {"and", "for", "the", "with", "set", "pack", "best", "top", "new", "home", "products", "product", "our", "you",
        "your", "now", "only", "need", "love", "this", "that", "from", "get"}


# ------------------------------------------------------------------ tables + catalog
def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS hunt_ads (id TEXT PRIMARY KEY, source TEXT, page TEXT, text TEXT, link TEXT,
            snapshot TEXT, start_ts REAL, days INTEGER, versions INTEGER, active INTEGER, platforms TEXT, shop INTEGER,
            upc TEXT, first_seen REAL, last_seen REAL)""")
    cols = {r["name"] for r in db.q("PRAGMA table_info(hunt_ads)")}
    if "grew" not in cols:
        db.x("ALTER TABLE hunt_ads ADD COLUMN grew INTEGER DEFAULT 0")


def words(t):
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", str(t or "").lower()) if w not in STOP}


def catalog(db):
    """Products a hunter can prove: distributor items turned down only for lack of demand proof (first: proof changes
    what gets listed), then what's already picked. -> [(upc, title, words)]"""
    out, seen = [], set()
    rej = [dict(r, upc=u) for u, r in (db.get_setting("restock_rejects") or {}).items() if r.get("hunt")]
    for t in rej + (db.get_setting("restock_targets") or []):
        u = str(t.get("upc") or "")
        w = words(t.get("title"))
        if u and u not in seen and len(w) >= 2:
            seen.add(u)
            out.append((u, t.get("title") or "", w))
    return out


def query_for(title, n=4):
    """Search words straight from the title (whole words, never trimmed), first n meaningful ones."""
    ws = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", str(title or "")) if w.lower() not in STOP]
    return " ".join(ws[:n]).lower()


def match(text, cat, share=MATCH, strict=True):
    """The catalog product this text is about, or None. Strict: most of the product's words AND, beyond the words
    we searched with, at least half of the rest (so a search never 'proves' itself)."""
    tw, best = words(text), None
    for u, title, w in cat:
        hits = len(w & tw)
        rest = w - words(query_for(title))
        if hits < max(2, math.ceil(len(w) * share)):
            continue
        if strict and rest and len(rest & tw) < math.ceil(len(rest) / 2):
            continue
        if best is None or hits / len(w) > best[0]:
            best = (hits / len(w), u, title)
    return (best[1], best[2]) if best else (None, None)


# ------------------------------------------------------------------ reading ads (field names vary by actor/version)
def _g(d, *keys):
    for k in keys:
        cur = d
        for part in k.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur not in (None, "", []):
            return cur
    return None


def _ts(v):
    if v in (None, ""):
        return None
    try:
        v = float(v)
        return v / 1000 if v > 1e11 else v
    except (TypeError, ValueError):
        pass
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def normalize(ad, source, now=None):
    now = now or time.time()
    snap = _g(ad, "snapshot") or {}
    body = _g(snap, "body.text", "body") if isinstance(snap, dict) else None
    card = ((_g(snap, "cards") or [{}])[0] if isinstance(snap, dict) else {}) or {}
    text = " ".join(str(x) for x in (_g(snap, "title") if isinstance(snap, dict) else "", body,
                                     _g(card, "body", "title"), _g(ad, "adText", "ad_text", "text", "description",
                                                                     "headline", "title")) if x)
    start = _ts(_g(ad, "start_date", "startDate", "startDateFormatted", "firstShown", "first_shown", "firstShownAt"))
    end = _ts(_g(ad, "end_date", "endDate", "lastShown", "last_shown"))
    active = _g(ad, "is_active", "isActive", "active")
    active = bool(True if active is None else active)
    days = int(max(0.0, ((now if active or not end else end) - start) / DAY)) if start else 0
    cta = str(_g(snap, "cta_text", "ctaText") if isinstance(snap, dict) else "") or str(_g(ad, "cta", "ctaText") or "")
    link = str(_g(snap, "link_url", "linkUrl") if isinstance(snap, dict) else "") or str(
        _g(ad, "landingPageUrl", "link", "url", "adUrl", "adTransparencyUrl") or "")
    plats = _g(ad, "publisher_platform", "publisherPlatform", "platforms") or []
    plats = [str(p).lower() for p in (plats if isinstance(plats, list) else [plats])]
    aid = _g(ad, "ad_archive_id", "adArchiveId", "adId", "ad_id", "creativeId", "id") or \
        hashlib.md5(f"{text}|{link}".encode()).hexdigest()[:16]
    return {"id": f"{source}:{aid}", "source": source, "page": str(_g(ad, "page_name", "pageName", "advertiserName",
                                                                       "advertiser", "page") or ""),
            "text": text[:600], "link": link[:400], "start": start, "days": days, "active": active,
            "versions": int(_g(ad, "collation_count", "collationCount", "variants") or 1),
            "platforms": plats, "shop_cta": bool(SHOP.search(cta) or re.search(r"shop|store|product", link, re.I)),
            "snapshot": str(_g(ad, "ad_library_url", "adLibraryUrl", "snapshotUrl", "url") or "")[:400]}


# ------------------------------------------------------------------ scoring
def proven_ad(a):
    return a["days"] >= PROVEN_DAYS and a["versions"] >= PROVEN_VERSIONS and a["active"]


def score(ads):
    """0-100 for one product's ads: long-running, many versions, rising, shop button, platforms, minus crowding.
    A winner needs at least one proven ad (30+ days, 3+ versions, still running) and either a second advertiser
    or a proven ad of 60+ days; otherwise it stays under WIN whatever else it has. One advertiser's many ads count
    once (its best ad's versions), so 30 near-copies are one signal."""
    if not ads:
        return 0
    days = max(a["days"] for a in ads)
    pages = {a["page"] for a in ads if a["page"]}
    best = {}
    for a in ads:
        best[a["page"]] = max(best.get(a["page"], 0), max(1, a["versions"]))
    versions = sum(best.values())
    s = min(days, 90) / 90 * 40 + min(versions, 10) / 10 * 25
    s += 10 if any(a["active"] for a in ads) else 0
    s += 10 if any(a["shop_cta"] for a in ads) else 0
    s += 5 if len({p for a in ads for p in a["platforms"]}) >= 2 else 0
    if any(a["days"] <= 7 for a in ads) and days >= 30:
        s += 10                                                     # fresh ads next to old ones: rising
    if any(a.get("grew") for a in ads):
        s += 5                                                      # versions added since we last looked: scaling
    if len(pages) > 8:
        s -= min(30, (len(pages) - 8) * 2)                          # crowded
    prov = [a for a in ads if proven_ad(a)]
    if not prov or not (len(pages) >= 2 or any(a["days"] >= 60 for a in prov)):
        s = min(s, WIN - 1)
    return int(max(0, min(100, round(s))))


def proven(db, upc):
    """'ad_spy' / 'reddit_buyers' when a hunter proved demand for this exact UPC (ads first), else None."""
    v = (db.get_setting("hunt_proven") or {}).get(str(upc)) or []
    v = [v] if isinstance(v, str) else v
    return next((s for s in ("ad_spy", "reddit_buyers") if s in v), None)


def _prove(db, source, upcs):
    """Replace this source's proven UPCs; the other hunter's proofs stay. Old loose word-group proofs are dropped."""
    with db.lock:
        p = {}
        for u, v in (db.get_setting("hunt_proven") or {}).items():
            keep = [x for x in ([v] if isinstance(v, str) else v) if x != source]
            if keep:
                p[u] = keep
        for u in upcs:
            p.setdefault(str(u), []).append(source)
        db.set_setting("hunt_proven", p)
        rp = db.get_setting("research_popular") or {}
        if "ad_spy" in rp or "reddit_buyers" in rp:
            db.set_setting("research_popular", {k: v for k, v in rp.items() if k not in ("ad_spy", "reddit_buyers")})


# ------------------------------------------------------------------ the daily run
def watched(db):
    return list(db.get_setting("ad_spy_watch") or [])


def _actors(db):
    a = dict(ACTORS)
    a.update({k: v for k, v in (db.get_setting("ad_spy_actors") or {}).items() if isinstance(v, str)})
    return {k: v for k, v in a.items() if v}


def _queries(db, n=QUERIES, advance=True):
    pool = [query_for(t) for _, t, _ in catalog(db)] + list(db.get_setting("research_focus") or [])
    pool = [q for q in pool if q]
    if not pool:
        return []
    i = int(db.get_setting("_ad_spy_cursor") or 0)
    if advance:
        db.set_setting("_ad_spy_cursor", i + n)
    return [pool[(i + k) % len(pool)] for k in range(min(n, len(pool)))]


def _watch_batch(db, n=3):
    w = watched(db)
    if not w:
        return []
    i = int(db.get_setting("_ad_spy_watch_cursor") or 0)
    db.set_setting("_ad_spy_watch_cursor", i + n)
    return [w[(i + k) % len(w)] for k in range(min(n, len(w)))]


def _input(source, q, n, page=False):
    if source == "meta":
        url = ("https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=US&media_type=all"
               f"&search_type={'page' if page else 'keyword_unordered'}&q={urllib.parse.quote_plus(q)}")
        return {"urls": [{"url": url}], "count": n, "scrapeAdDetails": False}
    return {"queries": [q], "keywords": [q], "country": "US", "region": "US", "maxResults": n, "limit": n}


def tick(db, run=None, now=None):
    """Search, store, score, match, feed the picker. -> {searched, ads, winners, launches} | {skipped: why}
    One run at a time: a second call while one is going -> {skipped: already running}."""
    if not _RUN.acquire(blocking=False):
        return {"skipped": "already running"}
    try:
        return _tick(db, run, now)
    finally:
        _RUN.release()


def _tick(db, run=None, now=None):
    from . import apify
    ensure(db)
    now = now or time.time()
    per_day = apify.budget(db) / 30 * SHARE
    if per_day <= 0:
        return {"skipped": "hunt budget is $0"}
    jobs = [(src, q, False) for src in _actors(db) for q in _queries(db)] + \
           [("meta", p, True) for p in _watch_batch(db)]
    if not jobs:
        return {"skipped": "no products to look for yet"}
    actors = _actors(db)
    got, searched, why = [], 0, ""
    for src, q, page in jobs:
        price = float((db.get_setting("ad_spy_prices") or {}).get(src, PRICE.get(src, 0.003)))
        n = max(5, min(50, int(per_day / max(1, len(jobs)) / price)))
        ok, res = apify.run(db, actors.get(src, ACTORS["meta"]), _input(src, q, n, page), n, price, run=run)
        if not ok:
            why = res
            if "budget" in res or "APIFY_TOKEN" in res:
                break
            continue
        searched += 1
        got += [normalize(a, src, now) for a in res]
    if not searched:
        return {"skipped": why or "nothing searched"}
    cat = catalog(db)
    new_ids = []
    for a in {a["id"]: a for a in got}.values():
        upc, _ = match(a["text"], cat)
        old = db.one("SELECT first_seen, versions FROM hunt_ads WHERE id=?", (a["id"],))
        if not old:
            new_ids.append(a["id"])
        grew = int(bool(old and a["versions"] > (old["versions"] or 0)))
        db.x("""INSERT INTO hunt_ads(id, source, page, text, link, snapshot, start_ts, days, versions, active, platforms,
                shop, upc, first_seen, last_seen, grew) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET days=excluded.days, versions=excluded.versions, active=excluded.active,
                upc=excluded.upc, last_seen=excluded.last_seen, grew=excluded.grew""",
             (a["id"], a["source"], a["page"], a["text"], a["link"], a["snapshot"], a["start"], a["days"], a["versions"],
              int(a["active"]), json.dumps(a["platforms"]), int(a["shop_cta"]), upc, now, now, grew))
    return _rescore(db, now, new_ids)


def _rows(db, now):
    out = []
    for r in db.q("SELECT * FROM hunt_ads WHERE last_seen>? AND upc IS NOT NULL", (now - KEEP_DAYS * DAY,)):
        r = dict(r)
        out.append(dict(r, active=bool(r["active"]), shop_cta=bool(r["shop"]), grew=bool(r.get("grew")),
                        platforms=json.loads(r["platforms"] or "[]")))
    return out


def _rescore(db, now, new_ids=()):
    cat = {u: (t, w) for u, t, w in catalog(db)}
    by = {}
    for a in _rows(db, now):
        by.setdefault(a["upc"], []).append(a)
    winners, page_wins = [], {}
    for upc, ads in by.items():
        if upc not in cat:
            continue
        s = score(ads)
        if s >= WIN:
            winners.append({"upc": upc, "title": cat[upc][0], "score": s, "ads": len(ads),
                            "days": max(a["days"] for a in ads), "versions": sum(a["versions"] for a in ads),
                            "advertisers": len({a["page"] for a in ads}),
                            "links": [a["snapshot"] or a["link"] for a in ads if a["snapshot"] or a["link"]][:5]})
            for a in ads:
                if proven_ad(a):
                    page_wins[a["page"]] = page_wins.get(a["page"], 0) + 1
    winners.sort(key=lambda w: -w["score"])
    old_watch = watched(db)                              # newest first; searched in rotation (_watch_batch)
    add = [p for p, n in sorted(page_wins.items(), key=lambda x: -x[1]) if p and n >= 2 and p not in old_watch]
    watch = (add + old_watch)[:30]
    db.set_setting("ad_spy_watch", watch)
    launches = list(db.get_setting("ad_spy_launches") or [])
    for i in new_ids:
        a = db.one("SELECT * FROM hunt_ads WHERE id=?", (i,))
        if a and a["page"] in watch and a["upc"] and (a["days"] or 0) <= 7 and a["upc"] in cat:
            launches.append({"page": a["page"], "upc": a["upc"], "title": cat[a["upc"]][0], "seen": now,
                             "link": a["snapshot"] or a["link"]})
    db.set_setting("ad_spy_launches", launches[-50:])
    db.set_setting("ad_spy_winners", winners[:100])
    _prove(db, "ad_spy", [w["upc"] for w in winners])    # restock demand proof, by exact UPC
    return {"searched": True, "ads": len(_rows(db, now)), "winners": len(winners), "launches": len(launches)}


def view(db):
    from . import apify, config
    return {"connected": bool(config.secret("APIFY_TOKEN")), "winners": db.get_setting("ad_spy_winners") or [], "launches": list(reversed(db.get_setting("ad_spy_launches") or [])),
            "watched": watched(db), "spent": round(apify.spent(db), 2), "budget": apify.budget(db)}
