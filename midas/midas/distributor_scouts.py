"""Distributor scouts: a team of bots, one per store/program area, that find REPUTABLE, US-BASED distributors,
wholesalers and print partners, new or long-established, and share finds with every related store.

How it works
  - Each scout owns a product area (stickers & print, kids books, sports, home, general dropship, ...), the stores
    and programs that sell it, and a set of search queries aimed at wholesale directories and distributor pages.
  - Search goes through search APIs only (Google Programmable Search / Tavily). No page scraping.
  - Every lead gets a reputation check (0-100) and must show US evidence. Counterfeit signals reject it outright.
  - A distributor found by one scout is tagged with EVERY area its text matches, so related stores see it too
    (e.g. a sports-apparel wholesaler found by the sports scout also shows up for the print/apparel stores).
  - Statuses: lead -> vetted (score >= VETTED_SCORE and US confirmed) -> approved (ONLY the owner approves).
    Nothing is ever ordered from a distributor automatically.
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


def run_team(db, search=None, max_scouts=2):
    """One daily pass: rotate through the scouts (a couple per day keeps search usage low)."""
    ensure(db)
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
