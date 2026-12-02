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


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS distributors (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, domain TEXT UNIQUE, url TEXT, areas TEXT, score INTEGER,
        us_confirmed INTEGER, established INTEGER, evidence TEXT, status TEXT, found_by TEXT, notes TEXT,
        first_seen REAL, last_checked REAL)""")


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


# --------------------------------------------------------------------------------------------- scoring
def _domain(url):
    d = urlparse(url or "").netloc.lower()
    return d[4:] if d.startswith("www.") else d


def score(text, url):
    """(score 0-100, us_confirmed, established_year or 0, reasons[]). A fake signal or blocked site scores 0."""
    t = (text or "")
    low = t.lower()
    d = _domain(url)
    if not d or any(b in d for b in BLOCKED_DOMAINS):
        return 0, False, 0, ["marketplace / social / overseas bulk site, not a distributor"]
    hit = next((f for f in FAKE_SIGNALS if f in low), None)
    if hit:
        return 0, False, 0, [f"counterfeit signal: '{hit}'"]
    s, why = 30, []
    us = bool(_US_RE.search(t)) or d.endswith(".us")
    if us:
        s += 20
        why.append("US location shown")
    for words, pts, label in ((("authorized distributor", "authorized dealer", "authorized reseller"), 15, "authorized distributor"),
                              (("resale certificate", "reseller certificate", "tax id", "business license", "trade account"), 15,
                               "requires resale/business credentials (legit wholesale)"),
                              (("wholesale", "distributor", "b2b", "for retailers", "trade only"), 10, "wholesale/B2B"),
                              (("bbb", "a+ rating", "accredited"), 8, "BBB / accreditation mentioned"),
                              (("dropship", "blind ship", "api", "edi"), 5, "dropship / integration ready")):
        if any(w in low for w in words):
            s += pts
            why.append(label)
    year = 0
    m = re.search(r"(since|established|est\.?|founded( in)?|serving [a-z ]+ since)\s*(18|19|20)(\d\d)", low)
    if m:
        year = int(m.group(3) + m.group(4))
        age = time.gmtime().tm_year - year
        if 0 <= age:
            s += 10 if age >= 10 else 6 if age >= 3 else 0
            why.append(f"in business since {year}")
    if any(w in low for w in ("no minimum", "lowest price guaranteed", "cheapest")):
        s -= 5
        why.append("price-bait wording")
    return max(0, min(100, s)), us, year, why


def areas_for(text):
    low = (text or "").lower()
    return sorted(k for k, sc in SCOUTS.items() if any(w in low for w in sc["keywords"]))


# ------------------------------------------------------------------------------------------- searching
def _search(q, n=8):
    """Search APIs only (no HTML scraping)."""
    try:
        from hq import browser
    except Exception:
        return []
    for fn in ("google", "tavily"):
        f = getattr(browser, fn, None)
        if f:
            try:
                out = f(q, n) or []
                if out:
                    return out
            except Exception:
                continue
    return []


def run_scout(db, key, search=None, per_query=8):
    ensure(db)
    sc = SCOUTS[key]
    search = search or _search
    added = updated = rejected = 0
    now = time.time()
    for q in sc["queries"]:
        for r in (search(q, per_query) or [])[:per_query]:
            url = r.get("url") or r.get("link") or ""
            text = f"{r.get('title', '')} {r.get('snippet') or r.get('description') or ''}"
            pts, us, year, why = score(text, url)
            d = _domain(url)
            if not d:
                continue
            if pts == 0:
                rejected += 1
                continue
            areas = sorted(set(areas_for(text)) | {key})
            row = db.one("SELECT * FROM distributors WHERE domain=?", (d,))
            if row:
                old = json.loads(row.get("areas") or "[]")
                merged = sorted(set(old) | set(areas))
                best = max(int(row.get("score") or 0), pts)
                status = row["status"] if row["status"] in ("approved", "rejected") else \
                    ("vetted" if best >= VETTED_SCORE and (us or row.get("us_confirmed")) else "lead")
                db.x("UPDATE distributors SET areas=?,score=?,us_confirmed=?,established=?,status=?,last_checked=? WHERE id=?",
                     (json.dumps(merged), best, int(us or bool(row.get("us_confirmed"))), year or row.get("established") or 0,
                      status, now, row["id"]))
                updated += 1
                continue
            status = "vetted" if pts >= VETTED_SCORE and us else "lead"
            db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,established,evidence,status,found_by,
                    notes,first_seen,last_checked) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 ((r.get("title") or d)[:160], d, url[:400], json.dumps(areas), pts, int(us), year,
                  json.dumps({"query": q, "snippet": text[:500], "reasons": why}), status, key,
                  "Verify before buying: legal business name, state registration, BBB, samples, and (for brands) authorized-dealer status.",
                  now, now))
            added += 1
    return {"scout": key, "added": added, "updated": updated, "rejected": rejected}


def run_team(db, search=None, max_scouts=4):
    """One daily pass: rotate through every scout (4 a day, ~12 searches: inside free search-API limits)."""
    ensure(db)
    sync_niche_scouts(db)
    keys = list(SCOUTS)
    start = int(db.get_setting("distributor_scout_cursor") or 0) % len(keys)
    picked = [keys[(start + i) % len(keys)] for i in range(min(max_scouts, len(keys)))]
    db.set_setting("distributor_scout_cursor", (start + len(picked)) % len(keys))
    return [run_scout(db, k, search=search) for k in picked]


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


def set_status(db, distributor_id, status):
    if status not in ("approved", "rejected", "lead"):
        raise ValueError("status must be approved, rejected or lead")
    ensure(db)
    db.x("UPDATE distributors SET status=?,last_checked=? WHERE id=?", (status, time.time(), int(distributor_id)))
    return db.one("SELECT * FROM distributors WHERE id=?", (int(distributor_id),))


def summary(db):
    ensure(db)
    rows = db.q("SELECT status, COUNT(*) c FROM distributors GROUP BY status")
    return {"scouts": {k: {"label": v["label"], "stores": v["stores"], "related": related_areas(k)} for k, v in SCOUTS.items()},
            "counts": {r["status"]: r["c"] for r in rows}}
