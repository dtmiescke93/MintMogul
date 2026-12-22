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
REFERRAL = 0.15
MIN_MARGIN = 0.18
WFS_TEST_UNITS = 10          # first WFS order is small; restock follows Walmart's own suggested units


def wfs_fee(weight_lb=1.0, apparel=False):
    """Estimated WFS fulfillment fee per unit (Walmart's published tiers; 4-20 lb = $5.75 + $0.40/lb over 4)."""
    w = max(0.1, float(weight_lb or 1))
    if w < 1:
        f = 3.45
    elif w <= 4:
        f = 3.45 + 0.65 * (w - 1)         # estimate between the under-1-lb and 4-lb published points
    else:
        f = 5.75 + 0.40 * (w - 4)
    return round(f + (0.50 if apparel else 0), 2)


def wfs_storage(cubic_ft=0.25, months=2):
    """Storage estimate: $0.75 per cubic foot per month (peak Oct-Dec costs more; we assume 3x to stay safe)."""
    peak = time.gmtime().tm_mon >= 10
    return round(cubic_ft * (0.75 * (3 if peak else 1)) * months, 2)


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
            "weight_lb": float(_g(rec, "weight", "shippingWeight", "unitWeight", default=1.0) or 1.0),
            "cubic_ft": float(_g(rec, "cubicFeet", "unitCubicFeet", default=0.25) or 0.25),
            "gap": str(_g(rec, "recommendationReason", "reason", "opportunityType", default="in demand"))}


def allowed(gap):
    """Any legal item, any brand (genuine resale). Illegal items are skipped; regulated ones carry their needs."""
    from . import guardrails
    ok, _ = guardrails.check_product(gap["title"], gap["category"], avenue="walmart_gap")
    gap["compliance"] = guardrails.compliance(gap["title"], gap["category"], avenue="walmart_gap")
    return bool(gap["title"]) and gap["price"] >= 12 and ok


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
                    out.append({"source": "CJ Dropshipping (US warehouse)", "url": f"cj:{p.get('pid')}", "cost": price,
                                "ship": 6.0, "kind": "dropship", "us_based": True})
        except Exception:
            pass
    if search is not None:
        try:
            for r in search(f"{gap['brand']} {q} wholesale distributor")[:8]:
                url = r.get("url") or r.get("link") or ""
                txt = (r.get("title", "") + " " + r.get("snippet", "") + " " + url).lower()
                if _is_retailer(url) or not any(h in txt for h in WHOLESALE_HINTS):
                    continue
                from .distributor_scouts import us_evidence
                level, overseas = us_evidence(r.get("title", "") + " " + r.get("snippet", ""), url)
                if not level or (overseas and level != "address"):
                    continue                                   # US suppliers only
                m = re.search(r"\$\s?(\d+(?:\.\d{2})?)", r.get("snippet", ""))
                out.append({"source": r.get("title", url)[:80], "url": url, "cost": float(m.group(1)) if m else None,
                            "ship": 6.0, "kind": "dropship" if "dropship" in txt else "wholesale",
                            "us_based": level == "address"})
        except Exception:
            pass
    return out


def margin(gap, src, mode="seller"):
    """Margin per unit. seller: supplier ships each order. wfs: bulk stock sits in Walmart's warehouse, Walmart ships
    (2-day tag, better Buy Box) for the fulfillment fee + storage; we pay inbound freight (~$0.75/unit)."""
    if not src.get("cost"):
        return None
    after_fee = gap["price"] * (1 - (REFERRAL if not gap["favorite"] else REFERRAL / 2))
    if mode == "wfs":
        cost = src["cost"] + 0.75 + wfs_fee(gap.get("weight_lb", 1)) + wfs_storage(gap.get("cubic_ft", 0.25))
    else:
        cost = src["cost"] + src["ship"]
    return round((after_fee - cost) / gap["price"], 3)


def wfs_budget(db):
    """Stock money for WFS: only the owner's capped starter money (setting wfs_max_spend, default 0) plus real profit
    in the ad/growth wallet. Never more. 0 = seller-fulfilled only."""
    from . import config
    cap = float(db.get_setting("wfs_max_spend") or 0)
    real = db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]
    spent = sum(i.get("stock_cost", 0) for i in (db.get_setting("walmart_gaps") or []) if i.get("status") == "approved")
    return max(0.0, cap + 0.2 * real - spent)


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
        budget = wfs_budget(db)
        for src in find_sources(gap, search, cj):
            # dropship suppliers ship each order; wholesale stock (by the case) goes into Walmart's warehouse
            modes = ["seller"] if src["kind"] == "dropship" else (["wfs"] if budget > 0 else [])
            for mode in modes:
                m = margin(gap, src, mode)
                if m is not None and m >= MIN_MARGIN and (best is None or m > best["margin"]):
                    best = dict(src, margin=m, mode=mode)
        if not best:
            continue
        units = 0
        if best["mode"] == "wfs":
            units = int(min(WFS_TEST_UNITS, budget // max(best["cost"] + 0.75, 0.01)))
            if units < 1:
                best["mode"], units = "seller", 0
        q.append({"id": f"wg{int(time.time())}{added}", **gap, "best_source": best, "status": "needs_yes",
                  "fulfillment": "Walmart warehouse (WFS)" if best["mode"] == "wfs" else "supplier ships",
                  "units": units, "stock_cost": round(units * (best["cost"] + 0.75), 2),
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
            if approve and i.get("stock_cost", 0) > wfs_budget(db) + 0.01:
                return [dict(i, error=f"needs ${i['stock_cost']:.0f} of stock money; WFS budget left ${wfs_budget(db):.0f} "
                                       "(raise wfs_max_spend or wait for real profit)")]
            i["status"] = "approved" if approve else "rejected"
            if approve and i.get("restock_of"):
                b = Board(db)
                b.add_human_task("supplier_link", f"Reorder {i['units']} units (${i['stock_cost']:.0f}) of '{i['title'][:30]}'")
                b.add_human_task("wfs_inbound", f"WFS: send {i['units']} units of GTIN {i['gtin'] or '?'} in")
                continue
            if approve:
                s = i["best_source"]
                pid = db.insert("products", name=i["title"][:120], avenue="dropshipping", niche="walmart_gap",
                                status="testing", price=i["price"], channel="awaiting-supplier",
                                data={"walmart_gap": i, "supplier": s["source"]})
                i["product_id"] = pid
                b = Board(db)
                for need in i.get("compliance") or []:
                    b.add_human_task("compliance", f"Walmart item needs {need[:60]}")
                from . import connectors
                wm = connectors.get("walmart")
                done = False
                if s.get("mode") != "wfs":                    # no distributor feed behind it = no stock count: never listed blind.
                    b.add_human_task("supplier_link", f"Find a distributor for '{i['title'][:40]}' (feed + dropship); MIDAS lists it then")
                    continue                                  # with a connected distributor the picker finds and lists it itself
                if wm and wm.configured() and i.get("gtin"):
                    try:                                      # the yes lists it: offer setup by match, no Shopify
                        i["offer"] = wm.offer_match(f"wg-{pid}", i["gtin"], i["price"], max(1, i.get("units") or 5),
                                                    i.get("weight_lb", 1.0))
                        done = True
                    except Exception as e:
                        db.log("warn", "walmart", f"offer by match failed for {i['gtin']}: {e}")
                if not done:
                    b.add_human_task("walmart_offer", f"Walmart: add offer by match GTIN {i['gtin'] or '?'} at ${i['price']:.2f}")
                if s.get("mode") == "wfs":
                    b.add_human_task("supplier_link", f"Buy {i['units']} units (${i['stock_cost']:.0f}) from {s['source'][:30]}"
                                     + (" + brand invoice" if i["brand_check"] else ""))
                    b.add_human_task("wfs_inbound", f"WFS: convert GTIN {i['gtin'] or '?'} to WFS, send {i['units']} units in")
                else:
                    b.add_human_task("supplier_link", f"Source '{i['title'][:35]}' from {s['source'][:30]}"
                                     + (" (get brand invoice)" if i["brand_check"] else ""))
    db.set_setting("walmart_gaps", q)
    return [i for i in q if i["id"] == gap_id]


def restock_check(db, wm=None):
    """Our WFS items running low or out (Walmart's restock recommendations) -> reorder proposals for the owner's yes."""
    from . import connectors
    wm = wm or connectors.get("walmart")
    if not (wm and wm.configured()):
        return {"skipped": "no Walmart keys"}
    q = db.get_setting("walmart_gaps") or []
    ours = {i["gtin"]: i for i in q if i.get("status") == "approved" and i.get("best_source", {}).get("mode") == "wfs"}
    if not ours:                                  # nothing of ours is in Walmart's warehouse: nothing to ask about
        return {"restock_proposals": 0}
    added = 0
    for r in wm.restock():
        gtin = str(_g(r, "gtin", "upc", "productId", default=""))
        sku = str(_g(r, "sku", default=""))
        item = ours.get(gtin) or next((i for i in ours.values() if i.get("sku") == sku), None)
        if not item or any(x.get("restock_of") == item["id"] and x["status"] == "needs_yes" for x in q):
            continue
        want = int(_g(r, "suggestedUnits", "recommendedUnits", "suggestedQuantity", default=WFS_TEST_UNITS) or WFS_TEST_UNITS)
        unit = item["best_source"]["cost"] + 0.75
        units = int(min(want, wfs_budget(db) // max(unit, 0.01)))
        if units < 1:
            continue
        q.append({**{k: item[k] for k in ("title", "brand", "gtin", "price", "best_source", "brand_check")},
                  "id": f"wr{int(time.time())}{added}", "restock_of": item["id"], "status": "needs_yes",
                  "fulfillment": "Walmart warehouse (WFS)", "units": units, "stock_cost": round(units * unit, 2),
                  "gap": "restock: running low in Walmart's warehouse", "ts": time.time()})
        added += 1
    db.set_setting("walmart_gaps", q[-300:])
    return {"restock_proposals": added}
