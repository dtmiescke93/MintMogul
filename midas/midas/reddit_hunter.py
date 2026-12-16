"""Reddit buyer hunter: people asking where to buy / what to get -> demand proof, buyers to answer, pains for Replica.

Rebuilt clean-room from what Reddit lead tools do (keyword + intent scoring, subreddit tracking, reply drafts):
  - searches Reddit (past week) with buy-intent phrasings of products our distributors carry;
  - scores each post's buy intent (where to buy / looking for / recommend / budget $X / gift), minus sellers,
    giveaways, tips and memes; reads the budget;
  - a product named exactly in 3+ buyer posts from 2+ subreddits in 30 days is saved by UPC in hunt_proven
    (restock demand proof); looser asks for the product type are listed for the owner but prove nothing;
  - complaints about a product ("stopped working", "waste of money") go to setting reddit_pains for the Replica
    fix briefs;
  - each buyer gets a short, honest reply draft (answers the question, says we sell it, no link) that the owner
    can post himself. MIDAS never posts or messages on Reddit (Reddit bans promotional bots) and never keeps usernames.
Collected through Apify from the Fly server (owner's rule: never through GitHub or a host that bans scraping).
"""
import re
import threading
import time

from .ad_spy import catalog, match, query_for

DAY = 86400
BUYER = 45                    # intent score that makes a post a buyer
PROOF_POSTS, PROOF_SUBS = 3, 2  # demand proof: buyer posts in 30 days, from at least this many subreddits
_RUN = threading.Lock()       # one run at a time (engine slot vs. Run now)
MAX_AGE = 14                  # days
QUERIES = 3                   # searches per run (runs at 10:00 and 20:00 Central)
SHARE = 0.45                  # share of the daily hunt budget
ACTOR = "trudax/reddit-scraper-lite"
PRICE = 0.002                 # $ per post (estimate; setting reddit_price overrides)
TEMPLATES = ("looking for {q}", "where to buy {q}", "{q} recommendation")

POS = [(r"where (can|do|should) i (buy|get|find)", 50), (r"where to (buy|get|find)", 45), (r"\blooking for\b", 35),
       (r"recommend", 30), (r"\bsuggest", 25), (r"\bbest\b.{1,40}\bfor\b", 25), (r"should i (buy|get)", 30),
       (r"what .{1,30} should i (buy|get)", 30), (r"help me (find|choose|pick)", 25), (r"which (one|brand|model)", 20),
       (r"\bneed (a|an|new|some)\b", 20), (r"worth (it|buying)", 15), (r"(under|below|less than|max|up to)\s*\$\s?\d", 20),
       (r"budget", 20), (r"\bgift\b", 15), (r"\?", 10)]
NEG = [(r"\b(selling|for sale|wts|fs:|price drop)\b", -70), (r"\b(giveaway|win a|raffle|contest)\b", -70),
       (r"^\s*(lpt|psa|til|meme)\b", -60), (r"\b(i made|i built|diy|my build)\b", -30)]
PAIN = re.compile(r"stopped working|\bbroke (?:after|down|in)|broken|waste of money|returned it|cheaply made|"
                  r"fell apart|\bleaks\b|\bleaking\b|died after|don'?t buy|disappointed|piece of junk|garbage", re.I)


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS hunt_posts (id TEXT PRIMARY KEY, sub TEXT, title TEXT, excerpt TEXT, url TEXT,
            ts REAL, upc TEXT, score INTEGER, budget REAL, kind TEXT, status TEXT DEFAULT 'new', draft TEXT, seen REAL)""")
    if "exact" not in {r["name"] for r in db.q("PRAGMA table_info(hunt_posts)")}:
        db.x("ALTER TABLE hunt_posts ADD COLUMN exact INTEGER DEFAULT 0")   # names this exact product, not just its type


def intent(text):
    t = str(text or "").lower()
    s = sum(w for p, w in POS if re.search(p, t)) + sum(w for p, w in NEG if re.search(p, t))
    m = re.search(r"\$\s?(\d{1,3}(?:,\d{3})+|\d{2,6})(?!\d)", t)
    return {"score": int(max(0, min(100, s))), "budget": float(m.group(1).replace(",", "")) if m else None,
            "gift": "gift" in t}


def _ts(v):
    from .ad_spy import _ts as ts
    return ts(v)


def _post(p):
    """Field names vary by actor/version. Never keeps the author."""
    g = lambda *ks: next((p.get(k) for k in ks if p.get(k) not in (None, "")), None)   # noqa: E731
    sub = str(g("communityName", "parsedCommunityName", "subreddit", "subreddit_name_prefixed") or "")
    return {"id": str(g("id", "parsedId", "postId", "name") or g("url") or ""),
            "title": str(g("title") or "")[:300], "body": str(g("body", "selftext", "text") or "")[:1500],
            "url": str(g("url", "link", "permalink") or ""), "sub": sub if sub.startswith("r/") or not sub else "r/" + sub,
            "ts": _ts(g("createdAt", "created_utc", "created", "date")), "comment": g("dataType") == "comment"}


def draft(title, budget=None):
    """A short, honest reply the owner can post: helpful first, says we sell it, no link. Generic advice that fits
    any product (lots of recent reviews, easy returns, parts or warranty), never claims about other sellers."""
    from .ad_spy import STOP
    name = " ".join(w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", title)
                    if w.lower() not in STOP and not (w.isupper() and len(w) <= 4))
    name = " ".join(name.split()[:4]).lower() or "good one"
    art = "an" if name[:1] in "aeiou" else "a"
    b = f" Around ${budget:.0f} should get you a solid one." if budget else ""
    return (f"I'd look for {art} {name} with plenty of recent reviews, an easy return policy and a real warranty.{b} "
            f"Full disclosure: I sell these, so weigh my take with that in mind. Happy to answer questions either way.")


def _queries(db, n=QUERIES, advance=True):
    pool = [query_for(t) for _, t, _ in catalog(db)] + list(db.get_setting("research_focus") or [])
    pool = [q for q in pool if q]
    if not pool:
        return []
    i = int(db.get_setting("_reddit_cursor") or 0)
    if advance:
        db.set_setting("_reddit_cursor", i + n)
    return [TEMPLATES[(i + k) % len(TEMPLATES)].format(q=pool[(i + k) % len(pool)]) for k in range(min(n, len(pool)))]


def tick(db, run=None, now=None):
    """Search, score, match, store, feed the picker. -> {searched, posts, buyers, pains} | {skipped: why}"""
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
    per_run = apify.budget(db) / 30 * SHARE / 2
    if per_run <= 0:
        return {"skipped": "hunt budget is $0"}
    qs = _queries(db)
    if not qs:
        return {"skipped": "no products to look for yet"}
    price = float(db.get_setting("reddit_price") or PRICE)
    n = max(5, min(60, int(per_run / len(qs) / price)))
    got, searched, why = [], 0, ""
    for q in qs:
        ok, res = apify.run(db, db.get_setting("reddit_actor") or ACTOR,
                            {"searches": [q], "sort": "new", "time": "week", "type": "posts", "searchPosts": True,
                             "searchComments": False, "skipComments": True, "maxItems": n, "maxPostCount": n}, n, price, run=run)
        if not ok:
            why = res
            if "budget" in res or "APIFY_TOKEN" in res:
                break
            continue
        searched += 1
        got += [_post(p) for p in res if isinstance(p, dict)]
    if not searched:
        return {"skipped": why or "nothing searched"}
    cat = catalog(db)
    pains = db.get_setting("reddit_pains") or {}
    added = 0
    for p in {p["id"]: p for p in got if p["id"]}.values():
        if p["comment"] or (p["ts"] and now - p["ts"] > MAX_AGE * DAY):
            continue
        if db.one("SELECT 1 FROM hunt_posts WHERE id=?", (p["id"],)):
            continue                                    # seen before: done/skip stays done/skip
        text = f"{p['title']}\n{p['body']}"
        it = intent(text)
        upc, title = match(text, cat, share=0.5, strict=False)   # buyers name the type; proof needs 3 posts / 2 subs
        kind = "buyer" if upc and it["score"] >= BUYER else None
        if PAIN.search(text):
            pu, _ = match(text, cat, share=0.33, strict=False)
            if pu:
                kind = kind or "pain"
                lst = pains.setdefault(pu, [])
                if p["url"] not in {x["url"] for x in lst}:
                    sent = next((s for s in re.split(r"(?<=[.!?\n])\s+", text) if PAIN.search(s)), text)[:240]
                    lst.append({"text": sent.strip(), "url": p["url"], "sub": p["sub"], "ts": p["ts"] or now})
                    pains[pu] = lst[-20:]
                upc = upc or pu
        if not kind:
            continue
        exact = int(kind == "buyer" and match(text, cat)[0] == upc)          # strict match: counts toward proof
        db.x("""INSERT OR IGNORE INTO hunt_posts(id, sub, title, excerpt, url, ts, upc, score, budget, kind, draft, seen, exact)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (p["id"], p["sub"], p["title"], p["body"][:280], p["url"], p["ts"] or now, upc, it["score"], it["budget"],
              kind, draft(title or p["title"], it["budget"]) if kind == "buyer" else "", now, exact))
        added += 1
    db.set_setting("reddit_pains", pains)
    return dict(_demand(db, now), searched=searched, posts=len(got), added=added)


def _demand(db, now):
    from .ad_spy import _prove
    cat = {u for u, _, _ in catalog(db)}
    asks, subs = {}, {}
    exact = {}
    for r in db.q("SELECT upc, sub, exact FROM hunt_posts WHERE kind='buyer' AND ts>?", (now - 30 * DAY,)):
        asks[r["upc"]] = asks.get(r["upc"], 0) + 1                     # shown: every ask for the type
        if r["exact"]:                                                  # proof: only asks naming this exact product
            exact[r["upc"]] = exact.get(r["upc"], 0) + 1
            subs.setdefault(r["upc"], set()).add(r["sub"])
    hot = [u for u, n in exact.items() if u in cat and n >= PROOF_POSTS and len(subs[u]) >= PROOF_SUBS]
    _prove(db, "reddit_buyers", hot)                    # restock demand proof, by exact UPC
    db.set_setting("reddit_asks", asks)
    return {"buyers": sum(1 for _ in db.q("SELECT 1 FROM hunt_posts WHERE kind='buyer' AND status='new'")),
            "hot": len(hot)}


def proven(db, upc):
    from .ad_spy import proven as p
    return p(db, upc) == "reddit_buyers"


def mark(db, pid, status):
    ensure(db)
    if status not in ("done", "skip", "new"):
        return {"error": "status: done | skip | new"}
    db.x("UPDATE hunt_posts SET status=? WHERE id=?", (status, str(pid)))
    return {"ok": True}


def view(db):
    ensure(db)
    from . import apify
    cat = {u: t for u, t, _ in catalog(db)}
    buyers = [dict(r, product=cat.get(r["upc"], "")) for r in db.q(
        "SELECT id, sub, title, excerpt, url, ts, upc, score, budget, draft FROM hunt_posts "
        "WHERE kind='buyer' AND status='new' ORDER BY score DESC, ts DESC LIMIT 60")]
    subs = {}
    for r in db.q("SELECT sub FROM hunt_posts WHERE kind='buyer'"):
        subs[r["sub"]] = subs.get(r["sub"], 0) + 1
    asks = db.get_setting("reddit_asks") or {}
    return {"buyers": buyers,
            "demand": [{"upc": u, "title": cat.get(u, ""), "asks": n} for u, n in
                       sorted(asks.items(), key=lambda x: -x[1]) if u in cat][:20],
            "subs": [{"sub": s, "buyers": n} for s, n in sorted(subs.items(), key=lambda x: -x[1])][:10],
            "pains": {cat.get(u, u): v[-3:] for u, v in (db.get_setting("reddit_pains") or {}).items()},
            "spent": round(apify.spent(db), 2), "budget": apify.budget(db)}

