"""Links the PRODUCT scouts and the DISTRIBUTOR scouts into one sourcing graph.

  product -> distributor   Every open product idea (retail_candidates) is matched to vetted/approved distributors in
                           the same industry; a targeted search ("<product>" site:<distributor>) confirms whether
                           that distributor actually carries it. Confirmed matches become unverified supplier leads
                           in the product pipeline (a human still confirms price, stock and authorization).
  distributor -> product   Approved distributors get their catalogs scanned for items that match current demand
                           (live niches, open product ideas, trend seeds). Finds are saved as product ideas, linked to
                           any matching open candidate.

Search APIs only, inside the shared daily search budget. Nothing is ever ordered.
"""
import json
import re
import time
from urllib.parse import urlparse

RESCAN_DAYS = 14
_STOP = {"the", "and", "for", "with", "pack", "set", "of", "a", "an", "in", "to", "new", "kids", "men", "women"}


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS sourcing_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER, distributor_id INTEGER, match TEXT,
        evidence_url TEXT, created REAL, UNIQUE(candidate_id, distributor_id))""")
    db.x("""CREATE TABLE IF NOT EXISTS distributor_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, distributor_id INTEGER, title TEXT, url TEXT, area TEXT, keyword TEXT,
        candidate_id INTEGER DEFAULT 0, status TEXT DEFAULT 'idea', created REAL, UNIQUE(distributor_id, url))""")
    have = {r["name"] for r in db.q("PRAGMA table_info(distributor_products)")}
    if "price" not in have:                                  # wholesale price seen in the listing (for the price check)
        db.x("ALTER TABLE distributor_products ADD COLUMN price REAL DEFAULT 0")


def _domain(url):
    d = urlparse(url or "").netloc.lower()
    return d[4:] if d.startswith("www.") else d


def _short(title, n=6):
    words = [w for w in re.findall(r"[A-Za-z0-9']+", title or "") if w.lower() not in _STOP]
    return " ".join(words[:n])


def _overlap(a, b):
    wa = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", a or "") if len(w) > 2 and w.lower() not in _STOP}
    wb = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", b or "") if len(w) > 2 and w.lower() not in _STOP}
    return len(wa & wb) / max(1, min(len(wa), len(wb)))


def _search(search, budget, q, n=6):
    from .distributor_scouts import _run_search
    return _run_search(search, budget, q, n)


# ------------------------------------------------------------------------------------ product -> distributor
def link_candidates(db, search, budget=None, limit=5, per_candidate=3):
    from . import distributor_scouts as ds
    ensure(db)
    try:
        cands = db.q("SELECT * FROM retail_candidates WHERE status IN ('new','needs_evidence','sourcing') "
                     "ORDER BY demand_score DESC, updated DESC LIMIT ?", (limit,))
    except Exception:
        return {"skipped": "no product pipeline yet"}
    checked = carries = 0
    for c in cands:
        areas = set(ds.areas_for(f"{c['title']} {c['category'] or ''}"))
        if not areas:
            continue
        dists = [d for d in db.q("SELECT * FROM distributors WHERE status IN ('approved','vetted') AND us_confirmed=1 "
                                 "ORDER BY status='approved' DESC, score DESC LIMIT 200")
                 if areas & set(json.loads(d.get("areas") or "[]"))][:per_candidate]
        for d in dists:
            if db.one("SELECT id FROM sourcing_links WHERE candidate_id=? AND distributor_id=?", (c["id"], d["id"])):
                continue
            res = _search(search, budget, f'"{_short(c["title"])}" site:{d["domain"]}')
            if res is None:
                return {"checked": checked, "carries": carries, "stopped": "search budget used up"}
            hit = next((r for r in res if _domain(r.get("url") or r.get("link") or "") == d["domain"]
                        and _overlap(c["title"], r.get("title", "")) >= 0.5), None)
            match = "carries" if hit else "possible"
            url = (hit.get("url") or hit.get("link")) if hit else ""
            db.x("INSERT OR IGNORE INTO sourcing_links(candidate_id,distributor_id,match,evidence_url,created) VALUES(?,?,?,?,?)",
                 (c["id"], d["id"], match, url, time.time()))
            checked += 1
            if hit:
                carries += 1
                try:
                    from . import retail_ops
                    retail_ops.add_supplier(db, {
                        "candidate_id": c["id"], "supplier_name": d["name"][:160], "supplier_url": url, "us_based": True,
                        "verified": False, "exact_match": False, "stock_qty": 0, "moq": 1,
                        "notes": f"Found by the distributor scouts (score {d['score']}, {d['status']}). Listing seen at {url}. "
                                 "Confirm price, live stock, MOQ, shipping and authorization before qualifying."})
                except Exception:
                    pass
    return {"checked": checked, "carries": carries}


# ------------------------------------------------------------------------------------ distributor -> product
def demand_keywords(db, area, n=5):
    from . import distributor_scouts as ds
    words = {}
    rows = []
    try:
        rows += [(r["niche"] or r["name"], 2) for r in db.q("SELECT name,niche FROM products WHERE status='live' LIMIT 1000")]
    except Exception:
        pass
    try:
        rows += [(r["title"], 3) for r in db.q("SELECT title FROM retail_candidates WHERE status NOT IN ('rejected','closed') LIMIT 1000")]
    except Exception:
        pass
    rows += [(s.get("name", ""), 2) for s in (db.get_setting("trend_seeds") or []) if isinstance(s, dict)]
    for text, w in rows:
        if area in ds.areas_for(text):
            k = _short(text, 4).lower()
            if k:
                words[k] = words.get(k, 0) + w
    if not words:                                       # nothing sold there yet: use the area's own keywords
        return ds.SCOUTS[area]["keywords"][:n]
    return [k for k, _ in sorted(words.items(), key=lambda x: -x[1])][:n]


_PRICE = __import__("re").compile(r"\$\s?(\d{1,4}(?:\.\d{2})?)")


def _price(text):
    """Lowest dollar amount in a listing snippet (wholesale pages often show case / unit prices)."""
    vals = [float(m) for m in _PRICE.findall(text or "") if 0 < float(m) < 5000]
    return min(vals) if vals else 0.0


def scan_distributor(db, dist, search, budget=None, per_area=3):
    ensure(db)
    if not dist:
        return {"skipped": "no distributor"}
    found = 0
    for area in json.loads(dist.get("areas") or "[]"):
        for kw in demand_keywords(db, area, per_area):
            res = _search(search, budget, f"{kw} site:{dist['domain']}")
            if res is None:
                db.set_setting(f"dist_scanned_{dist['id']}", time.time())
                return {"found": found, "stopped": "search budget used up"}
            for r in res:
                url = r.get("url") or r.get("link") or ""
                if _domain(url) != dist["domain"]:
                    continue
                title = (r.get("title") or "")[:200]
                price = _price(f"{r.get('title', '')} {r.get('snippet') or r.get('description') or ''}")
                cand = None
                try:
                    for c in db.q("SELECT id,title FROM retail_candidates WHERE status NOT IN ('rejected','closed') LIMIT 500"):
                        if _overlap(c["title"], title) >= 0.6:
                            cand = c["id"]
                            break
                except Exception:
                    pass
                db.x("""INSERT OR IGNORE INTO distributor_products(distributor_id,title,url,area,keyword,candidate_id,created,price)
                        VALUES(?,?,?,?,?,?,?,?)""", (dist["id"], title, url[:400], area, kw, cand or 0, time.time(), price))
                if cand:
                    db.x("INSERT OR IGNORE INTO sourcing_links(candidate_id,distributor_id,match,evidence_url,created) "
                         "VALUES(?,?,?,?,?)", (cand, dist["id"], "carries", url[:400], time.time()))
                found += 1
    db.set_setting(f"dist_scanned_{dist['id']}", time.time())
    return {"found": found}


def run(db, search, budget=None):
    """Daily: link open product ideas to distributors, then scan one approved distributor's catalog."""
    ensure(db)
    out = {"links": link_candidates(db, search, budget)}
    for d in db.q("SELECT * FROM distributors WHERE status='approved' AND us_confirmed=1 ORDER BY score DESC"):
        if time.time() - float(db.get_setting(f"dist_scanned_{d['id']}") or 0) > RESCAN_DAYS * 86400:
            out["scan"] = {"domain": d["domain"], **scan_distributor(db, d, search, budget)}
            break
    return out


def ideas(db, limit=30):
    ensure(db)
    return db.q("""SELECT p.id,p.title,p.url,p.area,p.keyword,p.candidate_id,d.name distributor,d.score
                   FROM distributor_products p JOIN distributors d ON d.id=p.distributor_id
                   ORDER BY p.created DESC LIMIT ?""", (limit,))
