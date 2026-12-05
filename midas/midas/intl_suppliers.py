"""International supplier options: suppliers outside the US that meet the quality bar, shown to the owner.

MIDAS sources from the US only. This module never changes that on its own: it SHOWS the owner overseas suppliers
worth considering, side by side with the best US option, and a supplier is used only after the owner approves it
as international (status 'approved_international').

An overseas supplier qualifies to be shown only when it passes the same quality standard as a US one:
  * no counterfeit signs, no marketplace / bulk-site domains, no red flags other than being abroad,
  * independent corroboration from 2+ other sites (BBB-style, reviews, registries, trade directories),
  * the quality score a US supplier would need (VETTED_SCORE),
  * shipping to the US within the owner's limit (intl_max_ship_days, default 15 days),
  * and products that still clear the minimum margin once shipping and an import-duty estimate are added.
Shipping time, shipping rate, free-shipping threshold and country are read from the supplier's own site and listings.
The duty estimate (setting intl_duty_pct, default 20%) is a placeholder: US duties depend on the product and the
country and change often, so every option tells the owner to confirm the real rate with a customs broker.
"""
import json
import re
import time

from . import distributor_scouts as ds, sourcing_graph as sg

FEE = 0.15
MIN_MARGIN = 0.25
COUNTRIES = {"china": "China", "guangzhou": "China", "shenzhen": "China", "yiwu": "China", "ningbo": "China",
             "dongguan": "China", "hong kong": "Hong Kong", "taiwan": "Taiwan", "vietnam": "Vietnam",
             "india": "India", "bangladesh": "Bangladesh", "pakistan": "Pakistan", "turkey": "Turkey",
             "mexico": "Mexico", "canada": "Canada", "united kingdom": "United Kingdom", " uk ": "United Kingdom",
             "germany": "Germany", "italy": "Italy", "portugal": "Portugal", "poland": "Poland", "thailand": "Thailand",
             "indonesia": "Indonesia", "malaysia": "Malaysia", "philippines": "Philippines", "korea": "South Korea",
             "japan": "Japan"}
_DAYS = re.compile(r"(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*(?:business\s+|working\s+)?days", re.I)
_DAY1 = re.compile(r"(?:ships?|deliver(?:y|ed)?|arrives?)\D{0,20}(\d{1,2})\s*(?:business\s+|working\s+)?days", re.I)
_RATE = re.compile(r"(?:shipping|postage|freight)\D{0,15}\$\s?(\d{1,4}(?:\.\d{2})?)", re.I)
_FREE = re.compile(r"free (?:shipping|delivery) (?:on orders )?(?:over|above|from) \$\s?(\d{1,5})", re.I)


def ensure(db):
    ds.ensure(db)
    sg.ensure(db)
    have = {r["name"] for r in db.q("PRAGMA table_info(distributors)")}
    for col, typ in (("country", "TEXT DEFAULT ''"), ("ship_days_min", "INTEGER DEFAULT 0"),
                     ("ship_days_max", "INTEGER DEFAULT 0"), ("ship_rate", "REAL DEFAULT 0"),
                     ("free_ship_over", "REAL DEFAULT 0"), ("intl_status", "TEXT DEFAULT ''"),
                     ("intl_reason", "TEXT DEFAULT ''")):
        if col not in have:
            db.x(f"ALTER TABLE distributors ADD COLUMN {col} {typ}")


def country_of(text):
    low = f" {(text or '').lower()} "
    hits = {}
    for word, c in COUNTRIES.items():
        n = low.count(word)
        if n:
            hits[c] = hits.get(c, 0) + n
    return max(hits, key=hits.get) if hits else ""


def shipping_of(text):
    """(min_days, max_days, rate_usd, free_over_usd) read from shipping text; 0 where not stated."""
    t = text or ""
    lo = hi = 0
    m = _DAYS.search(t)
    if m:
        lo, hi = sorted((int(m.group(1)), int(m.group(2))))
    else:
        m = _DAY1.search(t)
        if m:
            lo = hi = int(m.group(1))
    r = _RATE.search(t)
    f = _FREE.search(t)
    return lo, hi, float(r.group(1)) if r else 0.0, float(f.group(1)) if f else 0.0


def assess(db, dist_id, text, pts, confidence, flags):
    """Called by the scouts' check when a supplier's ONLY problem is being abroad. Records country and shipping, and
    whether it meets the quality standard to be shown to the owner."""
    ensure(db)
    country = country_of(text)
    lo, hi, rate, free_over = shipping_of(text)
    max_days = int(db.get_setting("intl_max_ship_days") or 15)
    others = set(flags) - {"based overseas"}
    if others:
        status, why = "rejected", "red flags: " + ", ".join(sorted(others))
    elif pts < ds.VETTED_SCORE or confidence < 2:
        status, why = "unproven", f"quality score {pts} / corroboration {confidence} below the US bar"
    elif not hi:
        status, why = "needs_shipping_info", "no shipping time to the US found yet"
    elif hi > max_days:
        status, why = "too_slow", f"ships in up to {hi} days (limit {max_days})"
    else:
        status, why = "qualified", f"meets the quality bar; ships in {lo}-{hi} days"
    db.x("""UPDATE distributors SET country=?, ship_days_min=?, ship_days_max=?, ship_rate=?, free_ship_over=?,
            intl_status=?, intl_reason=? WHERE id=?""", (country, lo, hi, rate, free_over, status, why, dist_id))
    return status


def landed(db, unit_price, ship_rate, units=10):
    """Per-unit landed cost: price + shipping spread over a small order + estimated duty."""
    duty = float(db.get_setting("intl_duty_pct") or 0.20)
    return round(unit_price * (1 + duty) + (ship_rate or 0) / max(1, units), 2)


def _best_us(db, area, title):
    rows = db.q("""SELECT p.title, p.price, d.domain FROM distributor_products p JOIN distributors d ON d.id=p.distributor_id
                   WHERE d.us_confirmed=1 AND d.status IN ('vetted','approved') AND p.area=? AND p.price>0""", (area,))
    best = None
    for r in rows:
        if sg._overlap(title, r["title"]) >= 0.5 and (best is None or r["price"] < best["price"]):
            best = r
    return {"supplier": best["domain"], "price": best["price"]} if best else None


def options(db, limit=20):
    """Overseas suppliers that meet the quality standard, with shipping, landed prices, margins and the best US
    alternative for each product. Read-only."""
    ensure(db)
    out = []
    for d in db.q("""SELECT * FROM distributors WHERE intl_status='qualified' OR status='approved_international'
                     ORDER BY score DESC LIMIT ?""", (limit,)):
        prods = []
        for p in db.q("SELECT * FROM distributor_products WHERE distributor_id=? AND price>0 LIMIT 15", (d["id"],)):
            cost = landed(db, p["price"], d["ship_rate"])
            sell = 0.0
            try:
                best = max(db.q("SELECT title, sale_price FROM retail_candidates WHERE sale_price>0 LIMIT 2000"),
                           key=lambda c: sg._overlap(c["title"], p["title"]), default=None)
                if best and sg._overlap(best["title"], p["title"]) >= 0.6:
                    sell = best["sale_price"]
            except Exception:
                pass
            margin = round((sell * (1 - FEE) - cost) / sell, 2) if sell else None
            prods.append({"title": p["title"], "unit_price": p["price"], "landed_cost": cost, "sells_for": sell or None,
                          "margin": margin, "clears_margin": margin is not None and margin >= MIN_MARGIN,
                          "us_alternative": _best_us(db, p["area"], p["title"])})
        out.append({"id": d["id"], "name": d["name"], "domain": d["domain"], "country": d["country"] or "abroad",
                    "quality_score": d["score"], "corroboration": d["confidence"],
                    "ships_in_days": [d["ship_days_min"], d["ship_days_max"]], "shipping_rate": d["ship_rate"] or None,
                    "free_shipping_over": d["free_ship_over"] or None,
                    "approved": d["status"] == "approved_international", "why": d["intl_reason"],
                    "products": sorted(prods, key=lambda x: -(x["margin"] or -1)),
                    "check_first": ["order samples", "confirm the real US import duty with a customs broker",
                                    "confirm who pays duties (DDP vs DDU) and the real delivery time",
                                    "for branded goods, proof of authorized-dealer status"]})
    return out


def approve(db, dist_id):
    """The owner chose to use this overseas supplier. Only a qualified one can be approved."""
    ensure(db)
    d = db.one("SELECT * FROM distributors WHERE id=?", (int(dist_id),))
    if not d:
        raise ValueError("supplier not found")
    if d["intl_status"] != "qualified":
        raise ValueError(f"not qualified to be used: {d['intl_reason'] or 'not checked yet'}")
    db.x("UPDATE distributors SET status='approved_international', last_checked=? WHERE id=?", (time.time(), d["id"]))
    db.log("info", "distributors", f"owner approved international supplier {d['domain']} ({d['country']})")
    return db.one("SELECT * FROM distributors WHERE id=?", (d["id"],))


def revoke(db, dist_id):
    ensure(db)
    db.x("UPDATE distributors SET status='flagged' WHERE id=? AND status='approved_international'", (int(dist_id),))
    return db.one("SELECT * FROM distributors WHERE id=?", (int(dist_id),))


def queries_for(key):
    """Occasional finder searches for strong overseas suppliers (only when the owner turned the option on)."""
    label = ds.SCOUTS[key].get("label") or key.replace("_", " ")
    return [f"{label} manufacturer exporter to USA DDP shipping verified", f"{label} wholesale supplier ships to US 7-12 days"]
