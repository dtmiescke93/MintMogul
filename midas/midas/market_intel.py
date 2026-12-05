"""Market intelligence: watches social platforms, top stores, competitors and our own sales, decides which trends are
real, and feeds the product hunter, the distributor scouts and the brain. It learns which sources actually predict sales.

Sources (official APIs / our own data only, never scraping)
  pinterest_keywords / pinterest_products   Pinterest Trends API (through the Composio connection)
  youtube                                   YouTube Data API search (validates a trend: fresh, high-view videos)
  web_trends                                the hunter's feeds (Google Trends RSS, Reddit, Hacker News, Product Hunt, Tavily)
  marketplace                               our product pipeline: real marketplace demand, stockouts, Walmart gaps
  social_seed                               TikTok / Instagram trends your own n8n workflows send in (trend_seed hook)
  competitor                                competitor snapshots (Amazon via Keepa API, Etsy via Etsy Open API; keys optional)
  own_sales                                 real revenue by niche (the ground truth everything is graded against)

The thinking, per topic (similar terms are clustered into one topic)
  consensus    how many independent sources see it, weighted by each source's learned reliability
  momentum     is it accelerating (seen more in the last 7 days than the 21 before)
  persistence  how many days it keeps showing up (separates real demand from one-day spikes)
  stage        emerging -> rising -> peak/evergreen -> declining, or "fad" (single-source spike)
  saturation   how crowded it already is (our pipeline + seller counts)
  fit          can we make or source it (a distributor scout covers it, or a digital/POD avenue fits; trademarks = 0)
  opportunity  combined 0-1 score; fads, declining topics and anything failing the guardrails score 0

The analyst agent (LLM) turns the best opportunities into product concepts plus "counter products" (complements,
bundles, accessories and differentiated takes on what competitors sell). Every concept goes through the guardrails.
Thirty days after we launch something from a topic, real revenue grades the sources that called it.
"""
import json
import math
import re
import time
import urllib.parse
import urllib.request

from . import config

SOURCES = ("pinterest_keywords", "pinterest_products", "youtube", "web_trends", "marketplace", "social_seed",
           "competitor", "own_sales", "calendar", "customer_voice",
           # best-seller feeds (bestsellers.py): the platforms' own selling data
           "bestsellers:walmart_customer_favorites", "bestsellers:google_shopping_best_sellers",
           "bestsellers:bestbuy_trending", "bestsellers:amazon_bestsellers", "bestsellers:etsy_popular",
           "bestsellers:aliexpress_hot", "bestsellers:ebay_product_research", "bestsellers:tiktok_top_products",
           "bestsellers:tiktok_shop_opportunities", "bestsellers:amazon_movers_shakers", "bestsellers:amazon_kdp_books",
           "bestsellers:etsy_bestseller_badges", "bestsellers:facebook_marketplace", "bestsellers:pod_marketplaces",
           "bestsellers:digital_marketplaces")
BASE_RELIABILITY = {"customer_voice": 1.5, "calendar": 1.1, "own_sales": 2.0, "marketplace": 1.4, "competitor": 1.2, "pinterest_products": 1.2,
                    "pinterest_keywords": 1.0, "social_seed": 1.0, "youtube": 0.8, "web_trends": 0.6,
                    # real sold data counts most; ad-frequency and favorites are softer; AliExpress is a weak signal
                    "bestsellers:ebay_product_research": 1.8, "bestsellers:walmart_customer_favorites": 1.7,
                    "bestsellers:google_shopping_best_sellers": 1.7, "bestsellers:amazon_bestsellers": 1.7,
                    "bestsellers:tiktok_shop_opportunities": 1.5, "bestsellers:amazon_movers_shakers": 1.5,
                    "bestsellers:amazon_kdp_books": 1.5, "bestsellers:bestbuy_trending": 1.3,
                    "bestsellers:etsy_bestseller_badges": 1.4, "bestsellers:etsy_popular": 1.1,
                    "bestsellers:tiktok_top_products": 1.2, "bestsellers:pod_marketplaces": 1.2,
                    "bestsellers:digital_marketplaces": 1.2, "bestsellers:facebook_marketplace": 1.0,
                    "bestsellers:aliexpress_hot": 0.6}
_STOP = {"the", "and", "for", "with", "a", "an", "of", "to", "in", "on", "best", "new", "ideas", "idea", "how", "diy",
         "2025", "2026", "2027", "top", "cute", "easy"}
DAY = 86400


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS intel_obs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, day TEXT, topic TEXT,
            term TEXT, source TEXT, value REAL)""")
    db.x("CREATE INDEX IF NOT EXISTS intel_obs_topic ON intel_obs(topic, day)")
    db.x("""CREATE TABLE IF NOT EXISTS intel_topics (topic TEXT PRIMARY KEY, label TEXT, first_seen REAL, last_seen REAL,
            sources TEXT DEFAULT '[]', consensus REAL DEFAULT 0, momentum REAL DEFAULT 0, persistence REAL DEFAULT 0,
            saturation REAL DEFAULT 0, fit REAL DEFAULT 0, stage TEXT DEFAULT 'new', opportunity REAL DEFAULT 0,
            brief TEXT DEFAULT '', launched REAL DEFAULT 0, graded INTEGER DEFAULT 0)""")
    db.x("""CREATE TABLE IF NOT EXISTS competitors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, channel TEXT,
            ref TEXT, notes TEXT DEFAULT '', created REAL, UNIQUE(channel, ref))""")
    db.x("""CREATE TABLE IF NOT EXISTS competitor_snaps (id INTEGER PRIMARY KEY AUTOINCREMENT, competitor_id INTEGER,
            ts REAL, price REAL, rank REAL, reviews REAL, items REAL, titles TEXT DEFAULT '[]')""")


# ------------------------------------------------------------------------------------------------ terms
def _tokens(t):
    out = []
    for w in re.findall(r"[a-z0-9]+", (t or "").lower()):
        if w in _STOP or len(w) < 3:
            continue
        out.append(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def topic_key(term):
    toks = sorted(set(_tokens(term)))
    return " ".join(toks[:5])


def _same_topic(a, b):
    ta, tb = set(a.split()), set(b.split())
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.6


def _cluster(db, key):
    """Map a new term onto an existing topic when they're near-duplicates ('dino coloring book' ~ 'dinosaur coloring')."""
    if db.one("SELECT topic FROM intel_topics WHERE topic=?", (key,)):
        return key
    for r in db.q("SELECT topic FROM intel_topics ORDER BY last_seen DESC LIMIT 3000"):
        if _same_topic(key, r["topic"]):
            return r["topic"]
    return key


def record(db, term, source, value=1.0, ts=None):
    ensure(db)
    key = topic_key(term)
    if not key:
        return None
    ts = ts or time.time()
    topic = _cluster(db, key)
    db.x("INSERT INTO intel_obs(ts,day,topic,term,source,value) VALUES(?,?,?,?,?,?)",
         (ts, time.strftime("%Y-%m-%d", time.gmtime(ts)), topic, str(term)[:160], source, float(value)))
    row = db.one("SELECT * FROM intel_topics WHERE topic=?", (topic,))
    if row:
        srcs = sorted(set(json.loads(row["sources"] or "[]")) | {source})
        db.x("UPDATE intel_topics SET last_seen=MAX(last_seen,?),sources=? WHERE topic=?", (ts, json.dumps(srcs), topic))
    else:
        db.x("INSERT INTO intel_topics(topic,label,first_seen,last_seen,sources) VALUES(?,?,?,?,?)",
             (topic, str(term)[:120], ts, ts, json.dumps([source])))
    return topic


# ---------------------------------------------------------------------------------------------- sources
def _walk(obj, keys):
    """Yield dicts anywhere inside a JSON response that carry one of `keys` (API shapes vary)."""
    if isinstance(obj, dict):
        if any(k in obj for k in keys):
            yield obj
        for v in obj.values():
            yield from _walk(v, keys)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, keys)


def _num(d, *keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, (int, float)):
            return float(v)
    return None


def collect_pinterest(db, execute=None):
    if execute is None:
        from . import gmail_composio as cx
        if not config.secret("COMPOSIO_CONNECT_KEY"):
            return 0
        execute = cx.execute
    n = 0
    for ttype in ("growing", "seasonal"):
        ok, data = execute("PINTEREST_GET_KEYWORD_TRENDS", {"region": "US", "trend_type": ttype, "limit": 50})
        if not ok:
            continue
        for d in _walk(data, ("keyword",)):
            g = _num(d, "pct_growth_wow", "pct_growth_mom", "pct_growth_yoy") or 50.0
            record(db, d["keyword"], "pinterest_keywords", max(0.1, min(3.0, 1 + g / 100)))
            n += 1
    ok, data = execute("PINTEREST_GET_PRODUCT_TRENDS", {})
    if ok:
        for d in _walk(data, ("name", "category_name")):
            label = d.get("category_name") or d.get("name")
            if isinstance(label, str):
                g = _num(d, "pct_growth_wow", "pct_growth_mom", "growth") or 50.0
                record(db, label, "pinterest_products", max(0.1, min(3.0, 1 + g / 100)))
                n += 1
    return n


def collect_youtube(db, topics, execute=None):
    """Validate candidate topics: how many fresh (7-day) videos are getting made about it."""
    if execute is None:
        from . import gmail_composio as cx
        if not config.secret("COMPOSIO_CONNECT_KEY"):
            return 0
        execute = cx.execute
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7 * DAY))
    n = 0
    for t in topics[:5]:
        ok, data = execute("YOUTUBE_SEARCH_YOU_TUBE", {"q": t, "type": "video", "order": "viewCount", "maxResults": 25,
                                                       "publishedAfter": after, "regionCode": "US"})
        if ok:
            items = list(_walk(data, ("videoId",)))
            if items:
                record(db, t, "youtube", min(3.0, len(items) / 8))
                n += 1
    return n


def collect_web(db, gather=None):
    try:
        if gather is None:
            from .scanner import gather_signals as gather
        sigs = gather() or []
    except Exception:
        sigs = []
    for s in sigs:
        record(db, s.get("term", ""), "web_trends", 0.5 + float(s.get("strength") or 0))
    return len(sigs)


def collect_internal(db):
    n = 0
    try:
        for r in db.q("""SELECT title,sold_30d,stockout_days,seller_count FROM retail_candidates
                         WHERE status NOT IN ('rejected','closed') AND updated>? LIMIT 500""", (time.time() - 14 * DAY,)):
            v = 1 + min(2.0, (r["sold_30d"] or 0) / 50) + (0.5 if (r["stockout_days"] or 0) >= 7 else 0)
            record(db, r["title"], "marketplace", v)
            n += 1
    except Exception:
        pass
    for s in (db.get_setting("trend_seeds") or [])[-20:]:
        if isinstance(s, dict) and s.get("name") and s.get("source") != "market_intel":
            record(db, s["name"], "social_seed", 1.0)
            n += 1
    try:
        for r in db.q("""SELECT p.name,p.niche,SUM(l.amount) rev FROM ledger l JOIN products p ON p.id=l.product_id
                         WHERE l.kind='revenue' AND l.simulated=0 AND l.ts>? GROUP BY p.id""", (time.time() - 7 * DAY,)):
            record(db, r["niche"] or r["name"], "own_sales", 1 + min(4.0, float(r["rev"] or 0) / 25))
            n += 1
    except Exception:
        pass
    return n


# ---------------------------------------------------------------------------------------- competitors
def add_competitor(db, name, channel, ref, notes=""):
    ensure(db)
    if channel not in ("amazon", "etsy"):
        raise ValueError("channel must be amazon (ASIN) or etsy (shop id)")
    db.x("INSERT OR IGNORE INTO competitors(name,channel,ref,notes,created) VALUES(?,?,?,?,?)",
         (name[:80], channel, ref.strip()[:40], notes[:300], time.time()))
    return db.one("SELECT * FROM competitors WHERE channel=? AND ref=?", (channel, ref.strip()[:40]))


def _get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "MIDAS/1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def snapshot_competitor(db, comp, fetch=None):
    """Official APIs only: Keepa (Amazon, KEEPA_KEY) and the Etsy Open API (ETSY_API_KEY). Returns the snapshot."""
    fetch = fetch or _get_json
    price = rank = reviews = items = None
    titles = []
    if comp["channel"] == "amazon":
        key = config.secret("KEEPA_KEY")
        if not key:
            return None
        data = fetch(f"https://api.keepa.com/product?key={urllib.parse.quote(key)}&domain=1&asin="
                     f"{urllib.parse.quote(comp['ref'])}&stats=30&rating=1")
        p = (data.get("products") or [{}])[0]
        cur = (p.get("stats") or {}).get("current") or []
        price = (cur[1] / 100) if len(cur) > 1 and cur[1] and cur[1] > 0 else None    # new-offer price (cents)
        rank = cur[3] if len(cur) > 3 and cur[3] and cur[3] > 0 else None              # sales rank
        reviews = cur[17] if len(cur) > 17 and cur[17] and cur[17] > 0 else None       # review count
        titles = [p.get("title", "")]
    elif comp["channel"] == "etsy":
        key = config.secret("ETSY_API_KEY")
        if not key:
            return None
        data = fetch(f"https://openapi.etsy.com/v3/application/shops/{urllib.parse.quote(comp['ref'])}/listings/active?limit=100",
                     {"x-api-key": key})
        res = data.get("results") or []
        items = float(data.get("count") or len(res))
        reviews = float(sum(r.get("num_favorers") or 0 for r in res))
        prices = [(r.get("price") or {}).get("amount", 0) / max(1, (r.get("price") or {}).get("divisor", 100)) for r in res]
        price = sum(prices) / len(prices) if prices else None
        titles = [r.get("title", "") for r in sorted(res, key=lambda r: -(r.get("num_favorers") or 0))[:10]]
    db.x("INSERT INTO competitor_snaps(competitor_id,ts,price,rank,reviews,items,titles) VALUES(?,?,?,?,?,?,?)",
         (comp["id"], time.time(), price, rank, reviews, items, json.dumps(titles)))
    return {"price": price, "rank": rank, "reviews": reviews, "items": items, "titles": titles}


def competitor_moves(db, comp):
    """Compare the newest snapshot with ~7 days ago: price cuts, rank surges, review/favourite velocity, new items."""
    snaps = db.q("SELECT * FROM competitor_snaps WHERE competitor_id=? ORDER BY ts DESC LIMIT 30", (comp["id"],))
    if len(snaps) < 2:
        return []
    new = snaps[0]
    old = next((s for s in snaps[1:] if new["ts"] - s["ts"] >= 6 * DAY), snaps[-1])
    moves = []
    if new["price"] and old["price"] and new["price"] < old["price"] * 0.9:
        moves.append(f"price cut {old['price']:.2f} -> {new['price']:.2f}")
    if new["rank"] and old["rank"] and new["rank"] < old["rank"] * 0.7:
        moves.append(f"sales rank surge {int(old['rank'])} -> {int(new['rank'])}")
    if new["reviews"] and old["reviews"] and new["reviews"] - old["reviews"] >= max(10, old["reviews"] * 0.1):
        moves.append(f"review/favourite growth +{int(new['reviews'] - old['reviews'])}")
    if new["items"] and old["items"] and new["items"] > old["items"]:
        moves.append(f"{int(new['items'] - old['items'])} new listings")
    if moves:                                        # what's moving for them becomes a signal for us
        for t in json.loads(new["titles"] or "[]")[:5]:
            record(db, t, "competitor", 1.0 + 0.5 * len(moves))
    return moves


# ---------------------------------------------------------------------------------------------- analysis
def reliability(db):
    stats = db.get_setting("intel_source_stats") or {}
    out = {}
    for s in SOURCES:
        st = stats.get(s) or {}
        hit, miss = st.get("hit", 0), st.get("miss", 0)
        out[s] = BASE_RELIABILITY.get(s, 1.0) * (2 * (1 + hit) / (2 + hit + miss))   # Beta(1,1) mean x2: 1.0 = no data
    return out


def _saturation(db, topic):
    toks = set(topic.split())
    crowd = 0
    sellers = []
    for tbl, col, extra in (("retail_candidates", "title", ",seller_count"), ("products", "name", ",0 AS seller_count"),
                            ("opportunities", "title", ",0 AS seller_count")):
        try:
            for r in db.q(f"SELECT {col} AS t{extra} FROM {tbl} ORDER BY rowid DESC LIMIT 1500"):
                if toks and len(toks & set(_tokens(r["t"]))) >= max(1, len(toks) - 1):
                    crowd += 1
                    if r["seller_count"]:
                        sellers.append(r["seller_count"])
        except Exception:
            continue
    s = min(1.0, crowd / 12)
    if sellers:
        s = max(s, min(1.0, (sum(sellers) / len(sellers)) / 40))
    return s


def _fit(topic):
    try:
        from . import guardrails
        ok, why = guardrails.check_product(topic.title(), topic, avenue="print_on_demand")
        if not ok or "brand goods:" in (why or ""):
            return 0.0
    except Exception:
        pass
    try:
        from .distributor_scouts import areas_for
        if areas_for(topic):
            return 1.0
    except Exception:
        pass
    return 0.6                                       # can still be made as print-on-demand or a digital product


def analyse(db, now=None):
    ensure(db)
    now = now or time.time()
    rel = reliability(db)
    today = int(now // DAY)
    for t in db.q("SELECT * FROM intel_topics WHERE last_seen>?", (now - 28 * DAY,)):
        obs = db.q("SELECT ts,source,value FROM intel_obs WHERE topic=? AND ts>?", (t["topic"], now - 28 * DAY))
        if not obs:
            continue
        recent = [o for o in obs if o["ts"] > now - 7 * DAY]
        prior = [o for o in obs if o["ts"] <= now - 7 * DAY]
        rsrc = {o["source"] for o in recent}
        consensus = sum(rel.get(s, 1.0) for s in rsrc)
        r_rate = sum(o["value"] for o in recent) / 7
        p_rate = sum(o["value"] for o in prior) / 21 if prior else 0
        momentum = math.tanh((r_rate - p_rate) / (p_rate + 0.25))          # -1 .. 1
        days = {int(o["ts"] // DAY) for o in obs}
        span = max(1, min(28, today - int(t["first_seen"] // DAY) + 1))
        persistence = len(days) / span
        age_days = (now - t["first_seen"]) / DAY
        if len(rsrc) <= 1 and persistence < 0.3 and age_days >= 3:
            stage = "fad"
        elif momentum < -0.3:
            stage = "declining"
        elif age_days < 7 and momentum >= 0:
            stage = "emerging"
        elif momentum > 0.3:
            stage = "rising"
        elif persistence >= 0.6:
            stage = "evergreen" if age_days >= 21 else "peak"
        else:
            stage = "watch"
        sat = _saturation(db, t["topic"])
        fit = _fit(t["topic"])
        cn = min(1.0, consensus / 4)
        opp = 0.35 * cn + 0.25 * max(0.0, momentum) + 0.15 * persistence + 0.15 * fit + 0.10 * (1 - sat)
        if stage in ("fad", "declining") or fit == 0 or len(rsrc) == 0:
            opp = 0.0
        db.x("""UPDATE intel_topics SET consensus=?,momentum=?,persistence=?,saturation=?,fit=?,stage=?,opportunity=?
                WHERE topic=?""", (round(consensus, 3), round(momentum, 3), round(persistence, 3), round(sat, 3), fit,
                                   stage, round(opp, 3), t["topic"]))
    return db.q("SELECT * FROM intel_topics WHERE opportunity>0 ORDER BY opportunity DESC LIMIT 20")


def counter_products(topic):
    """Rule-based complements and differentiated takes (the analyst agent improves on these when an LLM is up)."""
    t = topic.title()
    return [f"{t} starter kit bundle", f"{t} accessories set", f"{t} storage and organizer",
            f"{t} printable planner and checklist", f"Personalized {t} gift"]


def analyst(db, tops, ask=None):
    """Agentic analyst: turns the best opportunities into concepts + counter products, then guardrails every one."""
    from . import guardrails
    if ask is None:
        try:
            from . import llm
            ask = lambda p: llm.ask_json(p, default=None)          # noqa: E731
        except Exception:
            ask = lambda p: None                                    # noqa: E731
    briefs = []
    use_council = False
    try:
        from . import council
        use_council = ask is None and council.available()
    except Exception:
        pass
    for t in tops[:5]:
        if use_council:
            items = council.concepts(db, t)
            if items:
                brief = {"topic": t["label"], "stage": t["stage"], "opportunity": t["opportunity"],
                         "concepts": [{"title": i["title"], "avenue": i.get("avenue", ""), "why": i.get("why", "")}
                                      for i in items if i.get("kind") != "counter"][:4],
                         "counter_products": [i["title"] for i in items if i.get("kind") == "counter"][:4]
                         or counter_products(t["topic"]), "angle": "", "risks": "",
                         "council": [{"title": i["title"], "score": i["council_score"], "models": len(i["proposers"])} for i in items]}
                db.x("UPDATE intel_topics SET brief=? WHERE topic=?", (json.dumps(brief), t["topic"]))
                briefs.append(brief)
                continue
        prompt = (f'Trend topic: "{t["label"]}" (stage {t["stage"]}, momentum {t["momentum"]}, seen on {t["sources"]}, '
                  f"saturation {t['saturation']}). As a senior e-commerce product strategist, return JSON "
                  '{"concepts":[{"title":"","avenue":"","why":""}],"counter_products":[""],"angle":"","risks":""}. '
                  "Concepts must be original (no brands, characters, team names or celebrities), sellable online with "
                  "print-on-demand, digital delivery or a US distributor. counter_products = complements, bundles or a "
                  "differentiated take on what is already selling. Max 4 concepts, 4 counter products.")
        out = ask(prompt) or {}
        concepts = [c for c in (out.get("concepts") or []) if isinstance(c, dict) and c.get("title")]
        counters = [c for c in (out.get("counter_products") or []) if isinstance(c, str)] or counter_products(t["topic"])
        safe = []
        for c in concepts:
            ok, why = guardrails.check_product(c["title"], t["topic"], avenue=c.get("avenue") or "print_on_demand")
            if ok and "brand goods:" not in (why or ""):
                safe.append(c)
        counters = [c for c in counters if guardrails.check_product(c, t["topic"], avenue="print_on_demand")[0]]
        brief = {"topic": t["label"], "stage": t["stage"], "opportunity": t["opportunity"], "concepts": safe[:4],
                 "counter_products": counters[:4], "angle": str(out.get("angle") or "")[:300],
                 "risks": str(out.get("risks") or "")[:300]}
        db.x("UPDATE intel_topics SET brief=? WHERE topic=?", (json.dumps(brief), t["topic"]))
        briefs.append(brief)
    return briefs


def feed(db, tops):
    """Push winners into the rest of the system: trend seeds (product hunter + distributor scouts demand)."""
    seeds = [s for s in (db.get_setting("trend_seeds") or []) if not (isinstance(s, dict) and s.get("source") == "market_intel")]
    for t in tops[:8]:
        seeds.append({"name": t["label"], "format": t["stage"], "channel": "market_intel", "source": "market_intel"})
    db.set_setting("trend_seeds", seeds[-40:])


def signals_for_hunter(db, n=12):
    """What the product hunter adds to its live signals: real, multi-source opportunities and the analyst's concepts."""
    ensure(db)
    out = []
    for t in db.q("SELECT * FROM intel_topics WHERE opportunity>0 ORDER BY opportunity DESC LIMIT ?", (n,)):
        out.append({"term": t["label"], "strength": min(1.0, t["opportunity"] * 1.3), "source": "market_intel"})
        try:
            b = json.loads(t["brief"] or "{}")
        except ValueError:
            b = {}
        for c in (b.get("concepts") or [])[:2]:
            out.append({"term": c["title"], "strength": min(1.0, t["opportunity"]), "source": "market_intel_concept"})
        for c in (b.get("counter_products") or [])[:1]:
            out.append({"term": c, "strength": min(1.0, t["opportunity"] * 0.8), "source": "market_intel_counter"})
    return out


# ----------------------------------------------------------------------------------------------- learning
def learn(db, now=None):
    """Grade the sources: topics we launched products for, 30+ days ago, either earned real money or didn't."""
    ensure(db)
    now = now or time.time()
    stats = db.get_setting("intel_source_stats") or {}
    graded = 0
    for t in db.q("SELECT * FROM intel_topics WHERE graded=0 AND opportunity>0"):
        toks = set(t["topic"].split())
        try:
            prods = [p for p in db.q("SELECT id,name,niche,created FROM products WHERE created>?", (t["first_seen"],))
                     if toks and len(toks & set(_tokens(f"{p['name']} {p['niche'] or ''}"))) >= max(1, len(toks) - 1)]
        except Exception:
            prods = []
        if not prods:
            continue
        launched = min(p["created"] or now for p in prods)
        if not t["launched"]:
            db.x("UPDATE intel_topics SET launched=? WHERE topic=?", (launched, t["topic"]))
        if now - launched < 30 * DAY:
            continue
        ids = ",".join(str(int(p["id"])) for p in prods)
        rev = db.one(f"SELECT COALESCE(SUM(amount),0) r FROM ledger WHERE kind='revenue' AND simulated=0 AND product_id IN ({ids})")["r"]
        outcome = "hit" if rev > 0 else "miss"
        for s in json.loads(t["sources"] or "[]"):
            st = stats.setdefault(s, {"hit": 0, "miss": 0})
            st[outcome] += 1
        db.x("UPDATE intel_topics SET graded=1 WHERE topic=?", (t["topic"],))
        graded += 1
    db.set_setting("intel_source_stats", stats)
    return graded


# --------------------------------------------------------------------------------------------------- run
def run(db, execute=None, gather=None, ask=None, fetch=None):
    """Daily: collect -> competitors -> analyse -> analyst agent -> feed the system -> learn."""
    ensure(db)
    collected = {"pinterest": 0, "web": 0, "internal": 0, "youtube": 0, "competitors": {}}
    for name, fn in (("pinterest", lambda: collect_pinterest(db, execute)), ("web", lambda: collect_web(db, gather)),
                     ("internal", lambda: collect_internal(db))):
        try:
            collected[name] = fn()
        except Exception as e:  # noqa: BLE001
            collected[name] = f"error: {str(e)[:80]}"
    for comp in db.q("SELECT * FROM competitors"):
        try:
            snap = snapshot_competitor(db, comp, fetch)
            collected["competitors"][comp["name"]] = competitor_moves(db, comp) if snap else "no API key"
        except Exception as e:  # noqa: BLE001
            collected["competitors"][comp["name"]] = f"error: {str(e)[:80]}"
    try:                                              # what's selling on every platform (official APIs only)
        from . import bestsellers
        collected["bestsellers"] = bestsellers.collect(db)
        bestsellers.checklist(db)                     # weekly owner check of the platforms without an API
    except Exception as e:  # noqa: BLE001
        collected["bestsellers"] = f"error: {str(e)[:80]}"
    try:                                              # in-season themes (holidays, school, sports seasons)
        from . import launch_calendar
        collected["calendar"] = launch_calendar.feed(db)
    except Exception as e:  # noqa: BLE001
        collected["calendar"] = f"error: {str(e)[:80]}"
    try:                                              # what customers ask for and complain about
        from . import customer_voice
        collected["customer_voice"] = customer_voice.run(db, execute=execute, fetch=fetch)
    except Exception as e:  # noqa: BLE001
        collected["customer_voice"] = f"error: {str(e)[:80]}"
    tops = analyse(db)
    try:                                              # validate the leaders on YouTube (cheap, 5 searches)
        collected["youtube"] = collect_youtube(db, [t["label"] for t in tops[:5]], execute)
        if collected["youtube"]:
            tops = analyse(db)
    except Exception:
        pass
    briefs = analyst(db, tops, ask)
    feed(db, tops)
    graded = learn(db)
    return {"collected": collected, "top": [{"topic": t["label"], "stage": t["stage"], "opportunity": t["opportunity"]}
                                            for t in tops[:10]], "briefs": len(briefs), "graded": graded,
            "source_reliability": {k: round(v, 2) for k, v in reliability(db).items()}}


def brief(db, n=10):
    ensure(db)
    out = []
    for t in db.q("SELECT * FROM intel_topics WHERE opportunity>0 ORDER BY opportunity DESC LIMIT ?", (n,)):
        try:
            b = json.loads(t["brief"] or "{}")
        except ValueError:
            b = {}
        out.append({"topic": t["label"], "stage": t["stage"], "opportunity": t["opportunity"],
                    "sources": json.loads(t["sources"] or "[]"), "momentum": t["momentum"], "saturation": t["saturation"],
                    "concepts": b.get("concepts", []), "counter_products": b.get("counter_products", [])})
    return out
