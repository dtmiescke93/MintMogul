"""Distributor scouts: a team of bots, one per store/program area, that find REPUTABLE, US-BASED distributors,
wholesalers and print partners, new or long-established, and share finds with every related store.

How it works
  - Each scout owns a product area or industry (stickers & print, kids books, sports, home, toys, pets, beauty,
    electronics, auto, tools, ... ~34 built in, plus one per niche the business actually sells), the stores
    and programs that sell it, and a set of search queries aimed at wholesale directories and distributor pages.
  - Search goes through search APIs only (Google Programmable Search / Tavily). No page scraping.
  - Every lead gets a reputation check (0-100) and must show US evidence. Counterfeit signals reject it outright.
  - A distributor found by one scout is tagged with EVERY area its text matches, so related stores see it too
    (e.g. a sports-apparel wholesaler found by the sports scout also shows up for the print/apparel stores).
  - Statuses: lead -> vetted (score >= VETTED_SCORE and US confirmed) -> approved (ONLY the owner approves).
    Nothing is ever ordered from a distributor automatically.
  - Regulated categories (firearms, tobacco/vape, alcohol, CBD/drugs, medical devices) are never scouted.
"""
import json
import re
import time
from urllib.parse import urlparse

VETTED_SCORE = 70

SCOUTS = {
    "stickers_print": {
        "label": "Stickers, labels & print-on-demand",
        "stores": ["Printify", "Etsy", "Northvale site", "Facebook Shop"],
        "keywords": ["sticker", "label", "decal", "print on demand", "vinyl", "printing"],
        "queries": ["US sticker printing wholesale for resellers", "USA print on demand sticker fulfillment company",
                    "wholesale vinyl sticker manufacturer United States"],
    },
    "kids_books": {
        "label": "Kids books, coloring & printables",
        "stores": ["Amazon KDP", "Lulu", "Etsy", "Northvale site"],
        "keywords": ["book", "coloring", "printing", "children", "educational", "school supply"],
        "queries": ["US children's book printing wholesale", "wholesale educational products distributor USA",
                    "school supply wholesale distributor United States"],
    },
    "sports": {
        "label": "Sports & outdoor gear",
        "stores": ["Walmart", "Amazon", "Northvale site", "Facebook Shop"],
        "keywords": ["sport", "athletic", "outdoor", "fitness", "team", "hockey", "baseball", "football", "soccer"],
        "queries": ["authorized sporting goods distributor USA wholesale", "US wholesale outdoor gear distributor for retailers",
                    "team sports equipment wholesale distributor United States"],
    },
    "home_kitchen": {
        "label": "Home, kitchen & drinkware",
        "stores": ["Walmart", "Amazon", "Northvale site"],
        "keywords": ["home", "kitchen", "drinkware", "tumbler", "decor", "houseware"],
        "queries": ["US housewares wholesale distributor for online retailers", "wholesale drinkware distributor USA authorized"],
    },
    "general_dropship": {
        "label": "General merchandise & US dropship",
        "stores": ["Northvale site", "Facebook Shop", "Messenger sourcing bot"],
        "keywords": ["dropship", "wholesale", "general merchandise", "distributor", "fulfillment"],
        "queries": ["US based dropshipping supplier verified wholesale", "general merchandise wholesale distributor United States",
                    "US warehouse dropship supplier with API"],
    },
    "apparel": {
        "label": "Apparel & accessories",
        "stores": ["Printify", "Etsy", "Northvale site"],
        "keywords": ["apparel", "t-shirt", "blank", "hoodie", "hat", "accessor"],
        "queries": ["US blank apparel wholesale distributor", "authorized apparel distributor United States wholesale"],
    },
}

MARKETS = ["Amazon", "Walmart", "eBay", "Etsy", "Target Plus", "TikTok Shop", "Shopify", "Facebook Shop", "Northvale site"]
_RETAIL = ["Amazon", "Walmart", "eBay", "Target Plus", "TikTok Shop", "Northvale site", "Facebook Shop"]


def _industry(label, keywords, stores=None):
    return {"label": label, "stores": stores or _RETAIL, "keywords": keywords,
            "queries": [f"{label} wholesale distributor USA for retailers",
                        f"authorized {label} distributor United States",
                        f"US {label} manufacturer wholesale program resale certificate"]}


# Every major retail industry. Regulated categories (firearms/ammo, tobacco/vape, alcohol, CBD/drugs,
# prescription or medical devices) are deliberately left out: they need licences the business doesn't have.
INDUSTRIES = {
    "toys_games": _industry("toys and games", ["toy", "game", "puzzle", "plush", "board game"]),
    "baby": _industry("baby products", ["baby", "infant", "toddler", "nursery"]),
    "pets": _industry("pet supplies", ["pet", "dog", "cat", "aquarium", "bird"]),
    "beauty": _industry("beauty and personal care", ["beauty", "cosmetic", "skincare", "hair care", "personal care"]),
    "health_wellness": _industry("health and wellness (non-prescription)", ["wellness", "fitness accessor", "massage", "first aid"]),
    "electronics": _industry("consumer electronics accessories", ["electronic", "phone accessor", "charger", "audio", "cable"]),
    "computers_office": _industry("office supplies and computer accessories", ["office", "computer", "stationery", "desk"]),
    "auto": _industry("automotive parts and accessories", ["auto", "automotive", "car accessor", "truck"]),
    "tools_hardware": _industry("tools and hardware", ["tool", "hardware", "fastener", "power tool"]),
    "garden": _industry("lawn and garden", ["garden", "lawn", "patio", "planter", "seed"]),
    "furniture": _industry("furniture", ["furniture", "chair", "table", "shelf", "mattress"]),
    "bed_bath": _industry("bed and bath", ["bedding", "bath", "towel", "linen"]),
    "jewelry": _industry("jewelry and watches", ["jewelry", "jewellery", "watch", "necklace", "ring"],
                         ["Etsy", "Amazon", "eBay", "Northvale site", "Facebook Shop"]),
    "shoes": _industry("footwear", ["shoe", "footwear", "sneaker", "boot"]),
    "bags_luggage": _industry("bags and luggage", ["bag", "luggage", "backpack", "tote"]),
    "arts_crafts": _industry("arts and crafts supplies", ["craft", "art supply", "yarn", "paint", "sewing", "scrapbook"],
                             ["Etsy", "Amazon", "Walmart", "Northvale site", "Facebook Shop"]),
    "party_seasonal": _industry("party supplies and seasonal decor", ["party", "holiday", "seasonal", "halloween", "christmas"]),
    "grocery_snacks": _industry("packaged snacks and grocery (shelf-stable)", ["snack", "candy", "coffee", "tea", "grocery"]),
    "cleaning": _industry("cleaning and household supplies", ["cleaning", "household", "laundry", "janitorial"]),
    "camping_hunting_fishing": _industry("camping and fishing gear", ["camping", "fishing", "hiking", "tent", "outdoor gear"]),
    "cycling": _industry("bicycles and cycling accessories", ["bike", "bicycle", "cycling"]),
    "musical": _industry("musical instruments and accessories", ["music", "instrument", "guitar", "drum"]),
    "books_media": _industry("books and media", ["book", "media", "dvd", "vinyl record"], ["Amazon", "eBay", "Northvale site"]),
    "collectibles": _industry("collectibles and trading cards", ["collectible", "trading card", "figure", "memorabilia"],
                              ["eBay", "TikTok Shop", "Northvale site", "Facebook Shop"]),
    "industrial_b2b": _industry("industrial and MRO supplies", ["industrial", "mro", "safety", "ppe", "janitorial"],
                                ["Amazon", "Northvale site", "B2B brokerage"]),
    "packaging": _industry("packaging and shipping supplies", ["packaging", "mailer", "box", "shipping supply"],
                           ["Amazon", "Northvale site", "B2B brokerage"]),
    "school_education": _industry("school and education supplies", ["school", "classroom", "teacher", "education"]),
    "promo_products": _industry("promotional products", ["promotional", "custom logo", "branded merch", "swag"],
                             ["Northvale site", "B2B brokerage"]),
}

BLOCKED_DOMAINS = ("temu.", "wish.com", "dhgate.", "aliexpress.", "shein.", "alibaba.", "1688.com", "made-in-china.",
                   "facebook.com", "reddit.com", "youtube.com", "pinterest.", "instagram.com", "tiktok.com", "quora.com")
FAKE_SIGNALS = ("replica", "aaa quality", "1:1", "mirror quality", "dupe", "inspired by", "unbranded designer",
                "first copy", "super copy", "knockoff", "knock-off")
US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|"
             "Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|"
             "Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|"
             "Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|"
             "West Virginia|Wisconsin|Wyoming")
_US_RE = re.compile(r"\b(USA|U\.S\.A?\.?|United States|American[- ]owned|made in (the )?usa|"
                    + US_STATES + r")\b|\b[A-Z][a-z]+,\s?(" + "|".join(
                        ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY",
                         "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND",
                         "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"]) + r")\b")


_STATE_ABBR = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|"
               "ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
# A US business address: state + ZIP ("Chicago, IL 60607", "Texas 75001"), the strongest public sign of a US company.
US_ADDRESS_RE = re.compile(r"\b(" + _STATE_ABBR + "|" + US_STATES + r")[,.]?\s+\d{5}(?:-\d{4})?\b")
# Signs of a company based abroad (a US importer may mention these, so they only count when no US address exists).
OVERSEAS = ("china", "guangzhou", "shenzhen", "yiwu", "hong kong", "ningbo", "dongguan", "vietnam", "bangladesh",
            "pakistan", "india", "turkey", "made in prc", "factory direct from asia", "ships from overseas",
            "international shipping from", "alibaba gold supplier")
SHIPS_TO_US = re.compile(r"\b(ships?|shipping|deliver(y|s)?) (to|into) (the )?(usa|u\.s\.|us|united states)\b", re.I)


def us_evidence(text, url=""):
    """('address' | 'mention' | None, overseas: bool). 'Ships to the USA' is not evidence of a US company."""
    t = SHIPS_TO_US.sub(" ", text or "")
    low = t.lower()
    overseas = any(w in low for w in OVERSEAS)
    if US_ADDRESS_RE.search(t) or "bbb.org/us/" in (url or "").lower():
        return "address", overseas
    if _US_RE.search(t) or _domain(url).endswith(".us"):
        return "mention", overseas
    return None, overseas


SCOUTS.update(INDUSTRIES)
BUILT_IN = set(SCOUTS)


def _slug(t):
    return re.sub(r"[^a-z0-9]+", "_", (t or "").lower()).strip("_")[:40]


def sync_niche_scouts(db):
    """Every niche the business actually sells gets a scout, unless an existing scout already covers it."""
    try:
        rows = db.q("SELECT DISTINCT niche FROM products WHERE niche IS NOT NULL AND niche != '' LIMIT 500")
    except Exception:
        rows = []
    saved = db.get_setting("niche_scouts") or {}
    for r in rows:
        niche = str(r["niche"]).strip()
        low = niche.lower()
        if len(low) < 3 or any(any(w in low for w in sc["keywords"]) for sc in SCOUTS.values()):
            continue
        key = "niche_" + _slug(niche)
        if key not in saved:
            saved[key] = _industry(niche, [low], MARKETS)
    db.set_setting("niche_scouts", saved)
    for k, v in saved.items():
        SCOUTS.setdefault(k, v)
    return sorted(saved)


DIRECTORY_DOMAINS = ("faire.com", "thomasnet.com", "wholesalecentral.com", "worldwidebrands.com", "salehoo.com",
                     "bbb.org", "opencorporates.com", "dnb.com", "manta.com")
RED_FLAGS = {"scam": 30, "fraud": 30, "ripoff": 25, "rip-off": 25, "never received": 20, "counterfeit": 40,
             "lawsuit": 15, "cease and desist": 25, "bbb rating of f": 30, "not accredited": 0, "out of business": 40,
             # payment terms a real wholesaler doesn't use (seen on a supplier's own site, read with Obscura)
             "wire transfer only": 20, "western union": 25, "moneygram": 25,
             "bitcoin only": 20, "crypto only": 20, "no refunds": 10}
SIGNALS = {  # signal -> base points (learned multipliers adjust these, see _weights)
    "us": 20, "authorized": 15, "resale_cert": 15, "wholesale": 10, "bbb_accredited": 10, "bbb_good": 8,
    "age10": 10, "age3": 6, "registered": 5, "directory": 8, "dropship_api": 5, "us_address": 12}
DAILY_SEARCH_BUDGET = 30
RECHECK_DAYS = 30


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS distributors (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, domain TEXT UNIQUE, url TEXT, areas TEXT, score INTEGER,
        us_confirmed INTEGER, established INTEGER, evidence TEXT, status TEXT, found_by TEXT, notes TEXT,
        first_seen REAL, last_checked REAL)""")
    have = {r["name"] for r in db.q("PRAGMA table_info(distributors)")}
    for col, typ in (("signals", "TEXT DEFAULT '[]'"), ("red_flags", "TEXT DEFAULT '[]'"), ("confidence", "INTEGER DEFAULT 0"),
                     ("sources", "TEXT DEFAULT '[]'"), ("verified_at", "REAL DEFAULT 0"), ("next_check", "REAL DEFAULT 0")):
        if col not in have:
            db.x(f"ALTER TABLE distributors ADD COLUMN {col} {typ}")
    db.x("""CREATE TABLE IF NOT EXISTS scout_runs (scout TEXT PRIMARY KEY, last_run REAL, runs INTEGER DEFAULT 0,
            found INTEGER DEFAULT 0)""")


# --------------------------------------------------------------------------------------------- scoring
def _domain(url):
    d = urlparse(url or "").netloc.lower()
    return d[4:] if d.startswith("www.") else d


def _signals(text, url):
    """Positive signals present in a piece of evidence text."""
    low = (text or "").lower()
    d = _domain(url)
    found, year = set(), 0
    level, overseas = us_evidence(text, url)
    if level:
        found.add("us")
    if level == "address":
        found.add("us_address")
    elif overseas:
        found.add("overseas")
    if any(w in low for w in ("authorized distributor", "authorized dealer", "authorized reseller", "official distributor")):
        found.add("authorized")
    if any(w in low for w in ("resale certificate", "reseller certificate", "tax id", "business license", "trade account",
                              "wholesale application", "ein required")):
        found.add("resale_cert")
    if any(w in low for w in ("wholesale", "distributor", "b2b", "for retailers", "trade only")):
        found.add("wholesale")
    if "bbb accredited" in low or "accredited business" in low:
        found.add("bbb_accredited")
    if re.search(r"\b(a\+|a-|a) (bbb )?rating\b|bbb rating of a", low):
        found.add("bbb_good")
    if re.search(r"\b(llc|inc\.?|corporation|corp\.?|co\.)\b", low):
        found.add("registered")
    if any(x in d for x in DIRECTORY_DOMAINS) or any(x.split(".")[0] in low for x in DIRECTORY_DOMAINS[:4]):
        found.add("directory")
    if any(w in low for w in ("dropship", "blind ship", " api", "edi", "integration")):
        found.add("dropship_api")
    m = re.search(r"(since|established|est\.?|founded( in)?|serving [a-z ]+ since)\s*(18|19|20)(\d\d)", low)
    if m:
        year = int(m.group(3) + m.group(4))
        age = time.gmtime().tm_year - year
        if age >= 10:
            found.add("age10")
        elif age >= 3:
            found.add("age3")
    return found, year


def _flags(text):
    low = (text or "").lower()
    return sorted({w for w in RED_FLAGS if w in low and RED_FLAGS[w] > 0})


def _weights(db=None):
    """Signal multipliers learned from the owner's approve/reject decisions (0.5x - 1.5x)."""
    learned = (db.get_setting("scout_signal_stats") or {}) if db is not None else {}
    out = {}
    for k, base in SIGNALS.items():
        st = learned.get(k) or {}
        mult = (1 + st.get("approved", 0)) / (1 + st.get("rejected", 0))
        out[k] = base * max(0.5, min(1.5, mult))
    return out


def _points(signals, flags, sources, db=None):
    w = _weights(db)
    s = 30 + sum(w[k] for k in signals if k in w)
    s += min(9, 3 * max(0, sources - 1))                      # independent corroboration
    s -= sum(RED_FLAGS[f] for f in flags)
    return max(0, min(100, int(round(s))))


def score(text, url, db=None):
    """Quick first-look score for one search result: (score 0-100, us_confirmed, established_year, reasons[])."""
    d = _domain(url)
    if not d or any(b in d for b in BLOCKED_DOMAINS):
        return 0, False, 0, ["marketplace / social / overseas bulk site, not a distributor"]
    low = (text or "").lower()
    hit = next((f for f in FAKE_SIGNALS if f in low), None)
    if hit:
        return 0, False, 0, [f"counterfeit signal: '{hit}'"]
    sig, year = _signals(text, url)
    flags = _flags(text)
    if "counterfeit" in flags or "out of business" in flags:
        return 0, "us" in sig, year, ["red flag: " + ", ".join(flags)]
    pts = _points(sig, flags, 1, db)
    if any(w in low for w in ("no minimum", "lowest price guaranteed", "cheapest")):
        pts = max(0, pts - 5)
    return pts, "us" in sig, year, sorted(sig) + [f"flag:{f}" for f in flags]


def areas_for(text):
    low = (text or "").lower()
    return sorted(k for k, sc in SCOUTS.items() if any(w in low for w in sc["keywords"]))


# ------------------------------------------------------------------------------------------- searching
def _search(q, n=8):
    """Search APIs only (no HTML scraping): the shared pool of every free search key (hq.searchpool), cached."""
    try:
        from hq import searchpool
    except Exception:
        return []
    return searchpool.search(q, n)


def _is_cached(q, n=8):
    try:
        from hq import searchpool
        return searchpool.cached(q, n)
    except Exception:
        return False


def _pool_allowance(db):
    """The scouts' share of the free search room left this month (default 50%; setting scout_search_share)."""
    try:
        from hq import searchpool
        share = float(db.get_setting("scout_search_share") or 0.5)
        return max(DAILY_SEARCH_BUDGET, searchpool.allowance_today(share)) if searchpool.configured() else 0
    except Exception:
        return 0


class Budget:
    """Daily search allowance shared by every scout (keeps the free search-API tiers safe)."""
    def __init__(self, db, limit=None):
        self.db = db
        self.limit = int(limit or db.get_setting("scout_search_budget") or _pool_allowance(db) or DAILY_SEARCH_BUDGET)
        day = time.strftime("%Y-%m-%d")
        st = db.get_setting("scout_search_used") or {}
        self.used = st.get(day, 0) if isinstance(st, dict) else 0
        self.day = day

    def take(self):
        if self.used >= self.limit:
            return False
        self.used += 1
        self.db.set_setting("scout_search_used", {self.day: self.used})
        return True


def _run_search(search, budget, q, n=8):
    if budget is not None and not (search is _search and _is_cached(q, n)) and not budget.take():
        return None                                         # out of budget for today
    try:
        return search(q, n) or []
    except Exception:
        return []


def _status_for(row_status, pts, us, confidence, flags):
    if row_status in ("approved", "rejected", "approved_international"):
        return row_status
    if flags:
        return "flagged"
    return "vetted" if pts >= VETTED_SCORE and us and confidence >= 2 else "lead"


def _read_own_site(domain, reader=None):
    """The distributor's own home, about and contact pages, read with Obscura (hq.obscura) when it's installed.
    Returns the pages' text joined ("" when nothing could be read). Robots.txt is obeyed."""
    if reader is None:
        try:
            from hq import obscura
        except Exception:
            return ""
        if not obscura.available():
            return ""
        reader = obscura.fetch
    base = f"https://{domain}"
    text = []
    for path in ("", "/about", "/about-us", "/contact", "/contact-us"):
        try:
            page = reader(base + path, dump="text", timeout=20) or ""
        except Exception:
            page = ""
        if page:
            text.append(page[:15000])
        if sum(len(t) for t in text) > 40000:
            break
    return "\n".join(text)


def verify(db, row, search=None, budget=None, reader=None):
    """Second-stage check on one distributor: BBB, complaints/scam reports, registration, directory listings, plus
    a read of its own website (Obscura) for a US address, phone, wholesale terms and red flags.
    Corroboration only counts from domains other than the distributor's own site."""
    search = search or _search
    name = re.sub(r"\s*[|\-–—:].*$", "", row["name"] or row["domain"]).strip()[:80] or row["domain"]
    sig = set(json.loads(row.get("signals") or "[]"))
    sources = set(json.loads(row.get("sources") or "[]")) | {row["domain"]}
    flags = set()
    texts = []
    year = row.get("established") or 0
    for q in (f'"{name}" BBB', f'"{name}" reviews complaints', f'"{row["domain"]}" wholesale distributor'):
        res = _run_search(search, budget, q, 6)
        if res is None:
            break
        for r in res:
            url = r.get("url") or r.get("link") or ""
            text = f"{r.get('title', '')} {r.get('snippet') or r.get('description') or ''}"
            if name.lower()[:12] not in text.lower() and row["domain"] not in (url + text).lower():
                continue                                    # about someone else
            d = _domain(url)
            texts.append(text)
            s2, y2 = _signals(text, url)
            sig |= s2
            year = year or y2
            flags |= set(_flags(text))
            if d and d != row["domain"]:
                sources.add(d)
    own = _read_own_site(row["domain"], reader)
    if own:                                                # its own claims: signals and red flags, never corroboration
        s2, y2 = _signals(own, f"https://{row['domain']}")
        sig |= s2
        year = year or y2
        flags |= set(_flags(own))
    confidence = len(sources)
    us_strong = "us_address" in sig                      # a US business address (own site, BBB US, registries)
    if "overseas" in sig and not us_strong:
        flags.add("based overseas")
    pts = _points(sig, sorted(f for f in flags if f in RED_FLAGS), confidence, db)
    status = _status_for(row["status"], pts, us_strong, confidence, flags)
    if status == "approved_international":
        status = "approved_international" if not (flags - {"based overseas"}) else "flagged"
    if "based overseas" in flags:                         # not usable by default; may still be worth showing the owner
        try:
            from . import intl_suppliers
            intl_suppliers.assess(db, row["id"], " ".join(texts) + " " + (own or ""), pts, confidence, flags)
        except Exception:
            pass
    now = time.time()
    db.x("""UPDATE distributors SET signals=?,red_flags=?,sources=?,confidence=?,score=?,us_confirmed=?,established=?,
            status=?,verified_at=?,next_check=?,last_checked=? WHERE id=?""",
         (json.dumps(sorted(sig)), json.dumps(sorted(flags)), json.dumps(sorted(sources)), confidence, pts,
          int(us_strong), year, status, now, now + RECHECK_DAYS * 86400, now, row["id"]))
    return db.one("SELECT * FROM distributors WHERE id=?", (row["id"],))


def run_scout(db, key, search=None, per_query=8, budget=None, verify_new=True, queries=None):
    ensure(db)
    sc = SCOUTS[key]
    search = search or _search
    added = updated = rejected = 0
    now = time.time()
    new_ids = []
    for q in (queries or sc["queries"]):
        res = _run_search(search, budget, q, per_query)
        if res is None:
            break
        for r in res[:per_query]:
            url = r.get("url") or r.get("link") or ""
            text = f"{r.get('title', '')} {r.get('snippet') or r.get('description') or ''}"
            pts, us, year, why = score(text, url, db)
            d = _domain(url)
            if not d or any(x in d for x in DIRECTORY_DOMAINS):
                continue                                    # directories are evidence, not suppliers
            if pts == 0:
                rejected += 1
                continue
            sig, _ = _signals(text, url)
            areas = sorted(set(areas_for(text)) | {key})
            row = db.one("SELECT * FROM distributors WHERE domain=?", (d,))
            if row:
                merged = sorted(set(json.loads(row.get("areas") or "[]")) | set(areas))
                allsig = sorted(set(json.loads(row.get("signals") or "[]")) | sig)
                db.x("UPDATE distributors SET areas=?,signals=?,score=MAX(score,?),last_checked=? WHERE id=?",
                     (json.dumps(merged), json.dumps(allsig), pts, now, row["id"]))
                updated += 1
                continue
            db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,established,evidence,status,found_by,
                    notes,first_seen,last_checked,signals,sources,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 ((r.get("title") or d)[:160], d, url[:400], json.dumps(areas), pts, int("us_address" in sig), year,
                  json.dumps({"query": q, "snippet": text[:500], "reasons": why}), "lead", key,
                  "Before buying: confirm legal business name + state registration, order samples, and for brand-name "
                  "goods get proof of authorized-dealer status.", now, now, json.dumps(sorted(sig)), json.dumps([d]), 1))
            new_ids.append(db.one("SELECT id FROM distributors WHERE domain=?", (d,))["id"])
            added += 1
    verified = 0
    if verify_new:
        for i in new_ids:
            row = db.one("SELECT * FROM distributors WHERE id=?", (i,))
            if row and row["score"] >= 45:                  # only spend checks on promising leads
                verify(db, row, search, budget)
                verified += 1
    db.x("""INSERT INTO scout_runs(scout,last_run,runs,found) VALUES(?,?,1,?)
            ON CONFLICT(scout) DO UPDATE SET last_run=excluded.last_run,runs=runs+1,found=found+excluded.found""",
         (key, now, added))
    return {"scout": key, "added": added, "updated": updated, "rejected": rejected, "verified": verified}


def demand(db):
    """How much the business needs each area right now: live products, open product ideas and real revenue."""
    w = {k: 0.0 for k in SCOUTS}
    texts = []
    try:
        texts += [(f"{r['name']} {r['niche'] or ''}", 1.0) for r in db.q("SELECT name,niche FROM products WHERE status='live' LIMIT 2000")]
    except Exception:
        pass
    try:
        texts += [(f"{r['title']} {r['category'] or ''}", 1.5) for r in
                  db.q("SELECT title,category FROM retail_candidates WHERE status NOT IN ('rejected','closed') LIMIT 2000")]
    except Exception:
        pass
    for t, v in texts:
        for k in areas_for(t):
            w[k] += v
    try:
        for r in db.q("""SELECT p.name,p.niche,SUM(l.amount) rev FROM ledger l JOIN products p ON p.id=l.product_id
                         WHERE l.kind='revenue' AND l.simulated=0 GROUP BY p.id"""):
            for k in areas_for(f"{r['name']} {r['niche'] or ''}"):
                w[k] += min(20.0, float(r["rev"] or 0) / 10)
    except Exception:
        pass
    return w


def plan(db, n):
    """Pick today's scouts: demand-weighted, with staleness so every area still gets scouted regularly."""
    ensure(db)
    dem = demand(db)
    last = {r["scout"]: r["last_run"] or 0 for r in db.q("SELECT scout,last_run FROM scout_runs")}
    now = time.time()

    def prio(k):
        days = (now - last.get(k, 0)) / 86400 if last.get(k) else 365
        return dem.get(k, 0) * 2 + min(days, 60)
    return sorted(SCOUTS, key=lambda k: (-prio(k), k))[:n]


def recheck(db, search=None, budget=None, limit=3):
    """Re-verify vetted/approved distributors whose 30-day check is due (catches suppliers that go bad)."""
    due = db.q("SELECT * FROM distributors WHERE status IN ('vetted','approved','approved_international') "
               "AND next_check>0 AND next_check<? "
               "ORDER BY next_check LIMIT ?", (time.time(), limit))
    out = []
    for row in due:
        before = row["status"]
        after = verify(db, row, search, budget)
        if after and after["red_flags"] not in ("[]", None) and before == "approved":
            db.log("warn", "distributors", f"approved distributor {row['domain']} now has red flags: {after['red_flags']}")
        out.append({"domain": row["domain"], "status": after["status"] if after else before})
    return out


def run_team(db, search=None, max_scouts=4):
    """Daily pass: re-check due suppliers, run the highest-priority scouts, then link products <-> distributors."""
    ensure(db)
    sync_niche_scouts(db)
    budget = Budget(db)
    checks = recheck(db, search, budget)
    runs = [run_scout(db, k, search=search, budget=budget) for k in plan(db, max_scouts)]
    try:
        from . import sourcing_graph
        links = sourcing_graph.run(db, search=search or _search, budget=budget)
    except Exception as e:  # noqa: BLE001
        links = {"error": str(e)[:200]}
    return {"rechecked": checks, "scouts": runs, "links": links, "searches_used": budget.used}


def learn(db, row, decision):
    """Owner decisions teach the scouts which signals predict a good supplier."""
    stats = db.get_setting("scout_signal_stats") or {}
    for sgn in json.loads(row.get("signals") or "[]"):
        st = stats.setdefault(sgn, {"approved": 0, "rejected": 0})
        st[decision] = st.get(decision, 0) + 1
    db.set_setting("scout_signal_stats", stats)


# ----------------------------------------------------------------------------------------------- views
def for_store(db, store):
    """Distributors relevant to a store: every area whose scout serves that store."""
    ensure(db)
    want = {k for k, sc in SCOUTS.items() if store.lower() in [s.lower() for s in sc["stores"]]}
    rows = db.q("SELECT * FROM distributors WHERE status IN ('vetted','approved') ORDER BY score DESC")
    return [r for r in rows if want & set(json.loads(r.get("areas") or "[]"))]


def related_areas(key):
    """Areas that share a store with this one (bots 'connect' through shared stores)."""
    stores = set(SCOUTS[key]["stores"])
    return sorted(k for k, sc in SCOUTS.items() if k != key and stores & set(sc["stores"]))


def set_status(db, distributor_id, status, search=None):
    if status not in ("approved", "rejected", "lead"):
        raise ValueError("status must be approved, rejected or lead")
    ensure(db)
    row = db.one("SELECT * FROM distributors WHERE id=?", (int(distributor_id),))
    if not row:
        raise ValueError("distributor not found")
    if status == "approved" and not row.get("us_confirmed"):
        raise ValueError("only US-based suppliers can be approved: no US business address confirmed yet "
                         "(run its check again, or add its US address evidence)")
    if status in ("approved", "rejected"):
        learn(db, row, status)
    db.x("UPDATE distributors SET status=?,last_checked=?,next_check=? WHERE id=?",
         (status, time.time(), time.time() + RECHECK_DAYS * 86400, int(distributor_id)))
    if status == "approved":                              # product scouts immediately scan its catalog for demand
        try:
            from . import sourcing_graph
            sourcing_graph.scan_distributor(db, db.one("SELECT * FROM distributors WHERE id=?", (int(distributor_id),)),
                                            search=search or _search, budget=Budget(db))
        except Exception:
            pass
    return db.one("SELECT * FROM distributors WHERE id=?", (int(distributor_id),))


def summary(db):
    ensure(db)
    rows = db.q("SELECT status, COUNT(*) c FROM distributors GROUP BY status")
    return {"today_plan": plan(db, 4), "demand": {k: v for k, v in sorted(demand(db).items(), key=lambda x: -x[1]) if v}, "scouts": {k: {"label": v["label"], "stores": v["stores"], "related": related_areas(k)} for k, v in SCOUTS.items()},
            "counts": {r["status"]: r["c"] for r in rows}}
