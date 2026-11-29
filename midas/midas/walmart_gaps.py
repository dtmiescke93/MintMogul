"""Walmart gap finder: items Walmart shoppers want that are out of stock or missing -> source them -> sell on Walmart.

Uses Walmart's own Assortment Growth program (Seller Center > Growth > Assortment Growth; API
/v3/growth/assortment/recommendations): Customer Favorites, new high-demand items and gaps in what's available.
New Customer Favorite listings can earn reduced referral fees.

For each gap:
  1. find it at a WHOLESALE distributor or dropship supplier (CJ Dropshipping API, then a web search restricted to
     wholesale / authorized distributors). Retailers (Amazon, Target, eBay, Best Buy, AliExpress, Walmart itself) are
     never a source: Walmart bans dropshipping from another retailer.
  2. landed cost vs Walmart price after the referral fee (default 15%) and shipping: keep only real margin.
  3. brand items get an "authorization / invoice needed" flag (Walmart can ask for invoices from an authorized source).
  4. queue for the owner's yes. Yes -> one Seller Center task: add the offer by matching the existing Walmart item
     (UPC/GTIN, our price), and order stock / link the supplier. Nothing is listed or bought without the yes.
Sales come back through sales_sync (Walmart orders API) and teach the feeder which gaps pay.
"""
import json
import re
import time

RETAILERS = ("amazon.", "target.com", "ebay.", "bestbuy.", "walmart.", "aliexpress.", "temu.", "costco.", "homedepot.",
             "lowes.", "kohls.", "macys.", "shein.", "wish.com", "etsy.")
WHOLESALE_HINTS = ("wholesale", "distributor", "distribution", "supply", "b2b", "faire.com", "tundra", "dollardays",
                   "kole", "bulk", "authorized")
BLOCKED = ("supplement", "vitamin", "medicine", "drug", "infant formula", "baby formula", "car seat", "crib", "firearm",
           "ammunition", "knife", "vape", "cbd", "pesticide", "battery pack")     # needs certification / restricted
REFERRAL = 0.15
MIN_MARGIN = 0.18


def _g(d, *keys, default=None):
    for k in keys:
        v = d.get(k) if isinstance(d, dict) else None
        if v not in (None, ""):
            return v
    return default


def normalize(rec):
    """One Walmart recommendation -> our gap record (field names vary by API version, read them defensively)."""
    price = _g(rec, "price", "currentPrice", "salePrice", "recommendedPrice", default=0)
    if isinstance(price, dict):
        price = _g(price, "amount", "value", default=0)
    return {"title": str(_g(rec, "title", "productName", "itemName", "name", default=""))[:160],
            "brand": str(_g(rec, "brand", "brandName", default="")),
            "gtin": str(_g(rec, "gtin", "upc", "productId", default="")),
            "category": str(_g(rec, "category", "categoryName", "productType", default="")),
            "price": float(price or 0),
            "favorite": bool(_g(rec, "isCustomerFavorite", "customerFavorite", "isInDemand", default=False)),
            "gap": str(_g(rec, "recommendationReason", "reason", "opportunityType", default="in demand"))}


def allowed(gap):
    t = (gap["title"] + " " + gap["category"]).lower()
    return gap["title"] and gap["price"] >= 12 and not any(b in t for b in BLOCKED)


def _is_retailer(url):
    return any(r in (url or "").lower() for r in RETAILERS)


def find_sources(gap, search=None, cj=None):
    """Wholesale / dropship sources for one item. Never a retailer."""
    out = []
    q = gap["title"][:80]
    if cj:
        try:
            for p in cj.search(q)[:5]:
                price = float(str(p.get("sellPrice") or "0").split("-")[0] or 0)
                if price > 0:
                    out.append({"source": "CJ Dropshipping", "url": f"cj:{p.get('pid')}", "cost": price,
                                "ship": 6.0, "kind": "dropship"})
        except Exception:
            pass
    if search is not None:
        try:
            for r in search(f"{gap['brand']} {q} wholesale distributor")[:8]:
                url = r.get("url") or r.get("link") or ""
                txt = (r.get("title", "") + " " + r.get("snippet", "") + " " + url).lower()
                if _is_retailer(url) or not any(h in txt for h in WHOLESALE_HINTS):
                    continue
                m = re.search(r"\$\s?(\d+(?:\.\d{2})?)", r.get("snippet", ""))
                out.append({"source": r.get("title", url)[:80], "url": url, "cost": float(m.group(1)) if m else None,
                            "ship": 4.0, "kind": "wholesale"})
        except Exception:
            pass
    return out


def margin(gap, src):
    if not src.get("cost"):
        return None
    net = gap["price"] * (1 - (REFERRAL if not gap["favorite"] else REFERRAL / 2)) - src["ship"]
    return round((net - src["cost"]) / gap["price"], 3)


def scan(db, wm=None, search=None, cj=None, limit=50):
    """Find gaps, source them, keep the profitable ones, queue them for the owner's yes."""
    from . import connectors
    wm = wm or connectors.get("walmart")
    if not (wm and wm.configured()):
        return {"skipped": "Walmart keys not set (WALMART_CLIENT_ID / WALMART_CLIENT_SECRET)"}
    cj = cj if cj is not None else (connectors.get("cj_dropshipping") if connectors.get("cj_dropshipping").configured() else None)
    if search is None:
        try:
            from hq import browser
            search = browser.search
        except Exception:
            search = None
    q = db.get_setting("walmart_gaps") or []
    seen = {i["gtin"] or i["title"] for i in q}
    added = 0
    for rec in wm.recommendations(limit):
        gap = normalize(rec)
        key = gap["gtin"] or gap["title"]
        if key in seen or not allowed(gap):
            continue
        seen.add(key)
        best = None
        for src in find_sources(gap, search, cj):
            m = margin(gap, src)
            if m is not None and m >= MIN_MARGIN and (best is None or m > best["margin"]):
                best = dict(src, margin=m)
        if not best:
            continue
        q.append({"id": f"wg{int(time.time())}{added}", **gap, "best_source": best, "status": "needs_yes",
                  "brand_check": bool(gap["brand"]), "ts": time.time()})
        added += 1
    db.set_setting("walmart_gaps", q[-300:])
    db.log("info", "walmart", f"gap scan: {added} new sourced Walmart gaps waiting for your yes")
    return {"added": added, "waiting": len([i for i in q if i["status"] == "needs_yes"])}


def decide(db, gap_id, approve):
    from .board import Board
    q = db.get_setting("walmart_gaps") or []
    for i in q:
        if i["id"] == gap_id and i["status"] == "needs_yes":
            i["status"] = "approved" if approve else "rejected"
            if approve:
                s = i["best_source"]
                pid = db.insert("products", name=i["title"][:120], avenue="dropshipping", niche="walmart_gap",
                                status="testing", price=i["price"], channel="awaiting-supplier",
                                data={"walmart_gap": i, "supplier": s["source"]})
                i["product_id"] = pid
                b = Board(db)
                b.add_human_task("walmart_offer", f"Walmart: add offer by match GTIN {i['gtin'] or '?'} at ${i['price']:.2f}")
                b.add_human_task("supplier_link", f"Source '{i['title'][:35]}' from {s['source'][:30]}"
                                 + (" (get brand invoice)" if i["brand_check"] else ""))
    db.set_setting("walmart_gaps", q)
    return [i for i in q if i["id"] == gap_id]
