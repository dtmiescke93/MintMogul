"""The owner dashboard's data, in one place: totals, every store, every product and where it's listed, traffic in and
out, latest sales and what needs the owner. Real money and practice (simulated) money are never mixed.

    overview(db, days=7, real=True)   -> totals (+ change vs the period before), stores, series, traffic, sales, needs
    products(db, days=7, real=True)   -> every product with the stores it's listed on and its numbers
    product(db, key, days=7, real=True) -> one product in detail (each store's listing, traffic sources)
"""
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from . import config, earnings, traffic

DAY = 86400
NAMES = {"polar": "Polar", "gumroad": "Gumroad", "etsy": "Etsy", "walmart": "Walmart", "ebay": "eBay", "amazon_kdp": "Amazon KDP",
         "kdp": "Amazon KDP", "shopify": "Shopify", "payhip": "Payhip", "lulu": "Lulu", "manual": "Entered by hand",
         "report": "Uploaded sales reports", "real_estate": "Real estate", "printify": "Printify",
         "commission:amazon_associates": "Amazon Associates", "commission:ebay_partner": "eBay Partner Network",
         "commission:ebay_partner_network": "eBay Partner Network", "storefront": "Northvale storefront (direct)"}
STOREFRONT_COSTS = ("marketplace_fee", "delivery_cost")
# store -> the label traffic.store_of() gives clicks that go there
CLICK_LABEL = {"Amazon KDP": "Amazon", "Gumroad": "Gumroad", "Etsy": "Etsy", "eBay": "eBay", "Lulu": "Lulu", "Payhip": "Payhip"}


def _name(source):
    if source in NAMES:
        return NAMES[source]
    if source.startswith("commission:"):
        return source.split(":", 1)[1].replace("_", " ").title() + " (commission)"
    return source.replace("_", " ").title()


def _qty(note):
    m = re.search(r"sale x(\d+)", note or "")
    return int(m.group(1)) if m else 1


def _since(days, offset=0):
    return time.time() - (days * (offset + 1)) * DAY if days else 0


def _store_of(r, real):
    return _name(earnings._source(r["note"])) if real or (r["channel"] == "storefront") else _practice_store(r)


def _money(db, days, real, offset=0):
    """Ledger rows for a period -> {store: {revenue, orders, costs}}, plus totals."""
    lo = _since(days, offset)
    hi = _since(days, offset - 1) if (days and offset) else time.time() + 1
    rows = [dict(r) for r in db.q("""SELECT l.ts, l.kind, l.amount, l.note, l.product_id, p.name, p.avenue, p.channel
                   FROM ledger l LEFT JOIN products p ON p.id=l.product_id
                   WHERE l.simulated=? AND l.ts>=? AND l.ts<?""", (0 if real else 1, lo, hi))]
    stores, costs = {}, 0.0
    for r in rows:
        amt = float(r["amount"] or 0)
        if r["kind"] != "revenue":
            costs += abs(amt)
            continue
        store = _store_of(r, real)
        d = stores.setdefault(store, {"revenue": 0.0, "orders": 0})
        d["revenue"] += amt
        d["orders"] += _qty(r["note"]) if amt > 0 else 0
    rev = sum(d["revenue"] for d in stores.values())
    return {"stores": stores, "revenue": round(rev, 2), "orders": sum(d["orders"] for d in stores.values()),
            "costs": round(costs, 2), "net": round(rev - costs, 2), "rows": rows}


def _practice_store(r):
    av = (r["avenue"] or "").lower()
    return {"digital_products": "Gumroad", "print_on_demand": "Etsy",
            "affiliate": "Amazon Associates"}.get(av, (r["channel"] or "Practice").replace("_", " ").title())


def _change(now, before):
    if not before:
        return None
    return round((now - before) / abs(before) * 100)


def _secret(k):
    try:
        return config.secret(k) or (config.owner_settings() or {}).get(k)
    except Exception:
        return config.secret(k)


def _pod_kinds():
    from . import podcatalog
    bps = podcatalog._load().get("blueprints") or []
    n = sum(1 for k in podcatalog.KINDS if podcatalog._candidates(bps, k)) if bps else 0
    return n or len(podcatalog.KINDS)


def stores(db, days=7, real=True, money=None, tr=None):
    money = money or _money(db, days, real)
    tr = tr or traffic.summary(db, days)
    clicks = {o["store"]: o["clicks"] for o in tr["out"]}
    on = lambda name: db.one("SELECT COUNT(*) c FROM products WHERE status NOT IN ('killed','rejected') AND "  # noqa: E731
                             "(listing_url LIKE ? OR data LIKE ?)", (f"%{name.lower()}.%", f"%{name.lower()}.%"))["c"]
    aff = db.one("SELECT COUNT(*) c FROM products WHERE avenue='affiliate' AND status NOT IN ('killed','rejected')")["c"]
    amazon_seller = any(_secret(k) for k in ("AMAZON_SP_REFRESH_TOKEN", "SP_API_REFRESH_TOKEN", "AMAZON_SELLER_ID"))
    ready = db.one("SELECT COUNT(*) c FROM products WHERE avenue='software_tools' AND status NOT IN ('killed','rejected') "
                   "AND COALESCE(listing_url,'')='' AND data LIKE '%\"download\"%'")["c"]
    reg = [   # owner: the four marketplaces + Gumroad and Payhip for digital (everything else is on hold, not shown)
        ("Walmart", 0, "Connected" if _secret("WALMART_CLIENT_ID") else "Not set up",
         "Needs your LLC and its new EIN first, then the Walmart Marketplace application."),
        ("Amazon", 0, "Connected" if amazon_seller else "Waiting on your seller account",
         "Amazon seller account (sell products). Opens after the LLC + EIN."),
        ("eBay", 0, "Connected" if _secret("EBAY_REFRESH_TOKEN") else ("Ready to connect" if _secret("EBAY_CLIENT_ID")
                                                                         else "Waiting on eBay approval"),
         "Keys are in. Tap Save on eBay's Marketplace Account Deletion page to switch them on."
         if _secret("EBAY_CLIENT_ID") and not _secret("EBAY_REFRESH_TOKEN") else ""),
        ("Etsy", on("Etsy"), "Live" if on("Etsy") else ("Ready to connect" if _secret("ETSY_API_KEY") else "Not set up"), ""),
        ("Polar", on("polar"), "Live" if on("polar") else ("Publishing" if _secret("POLAR_ACCESS_TOKEN") else "Not set up"),
         "MIDAS publishes the software tools here by itself and books every sale." if _secret("POLAR_ACCESS_TOKEN")
         else "Add POLAR_ACCESS_TOKEN and MIDAS publishes the software tools here by itself."),
        ("Gumroad", on("Gumroad"), "Live" if on("Gumroad") else (f"{ready} ready to publish" if ready else "Connected"),
         "Digital products (the software tools). Sales sync every 10 minutes." if _secret("GUMROAD_TOKEN")
         else "Add GUMROAD_TOKEN so sales sync automatically."),
        ("Payhip", on("Payhip"), "Live" if on("Payhip") else (f"{ready} ready to publish" if ready else "Not set up"),
         "Digital products (the software tools). Add Payhip sales on Sales until Payhip has a sales feed."),
    ]
    rows = []
    focus_money = lambda name: [m for k, m in money["stores"].items()  # noqa: E731
                                if k == name or (name == "Amazon" and k.startswith("Amazon"))]
    for name, listings, status, note in reg:
        ms = focus_money(name)
        c = clicks.get(CLICK_LABEL.get(name, name))
        if name == "Amazon":
            c = sum(v for k, v in clicks.items() if str(k).startswith("Amazon")) or None
        rows.append({"store": name, "status": status, "live": status in ("Live", "Connected"), "listings": listings,
                     "clicks_in": c, "visits": None, "orders": sum(m.get("orders", 0) for m in ms),
                     "revenue": round(sum(m.get("revenue", 0) for m in ms), 2), "note": note})
    rows.sort(key=lambda r: (-r["revenue"], not r["live"]))   # money first, even from a site now on hold
    return rows


def sources(db, days=7, real=True, money=None, tr=None):
    """Every place money can come from (incl. sites on hold): kept for sales routing and the full record."""
    money = money or _money(db, days, real)
    tr = tr or traffic.summary(db, days)
    clicks = {o["store"]: o["clicks"] for o in tr["out"]}
    on = lambda name: db.one("SELECT COUNT(*) c FROM products WHERE status NOT IN ('killed','rejected') AND "  # noqa: E731
                             "(listing_url LIKE ? OR data LIKE ?)", (f"%{name.lower()}.%", f"%{name.lower()}.%"))["c"]
    aff = db.one("SELECT COUNT(*) c FROM products WHERE avenue='affiliate' AND status NOT IN ('killed','rejected')")["c"]
    reg = [
        ("Gumroad", on("Gumroad"), "Live" if on("Gumroad") else ("Connected" if _secret("GUMROAD_TOKEN") else "Not set up"),
         "Sales sync automatically." if _secret("GUMROAD_TOKEN") else "Add GUMROAD_TOKEN so sales sync automatically."),
        ("Amazon Associates", aff, "Live" if _secret("AMAZON_ASSOC_TAG") else "Not set up",
         "Commission links on products from other brands."),
        ("eBay", 0, "Connected" if _secret("EBAY_REFRESH_TOKEN") else ("Ready to connect" if _secret("EBAY_CLIENT_ID")
                                                                         else "Waiting on eBay approval"), ""),
        ("Etsy", on("Etsy"), "Live" if on("Etsy") else "Not set up", ""),
        ("Walmart", 0, "Connected" if _secret("WALMART_CLIENT_ID") else "Not set up", "Needs your EIN first."),
        ("Printify", 0, ("Connected" if _secret("PRINTIFY_SHOP_ID") else "Needs shop ID") if _secret("PRINTIFY_TOKEN")
         else "Not set up", f"Prints and ships {_pod_kinds()} kinds of products in the US. Sales show under the store "
                            "the buyer paid on."),
    ]
    from . import sellsites
    rows, seen = [], set()
    for name, listings, status, note in reg:
        if sellsites.label(name, db):                    # kept for later, not selling now
            status, note = "On hold", "Kept for later. Your focus: Walmart, Amazon, eBay, Etsy, Gumroad and Payhip."
        m = money["stores"].get(name, {})
        c = None if name == "Northvale store" else clicks.get(CLICK_LABEL.get(name, name))
        rows.append({"store": name, "status": status, "live": status in ("Live", "Connected"), "listings": listings,
                     "clicks_in": c, "visits": tr["visits"] if name == "Northvale store" else None,
                     "orders": m.get("orders", 0), "revenue": round(m.get("revenue", 0), 2), "note": note})
        seen.add(name)
    for name, m in money["stores"].items():          # any other place money came from: shown, never hidden
        if name not in seen:
            rows.append({"store": name, "status": "Live", "live": True, "listings": None, "clicks_in": clicks.get(name),
                         "visits": None, "orders": m["orders"], "revenue": round(m["revenue"], 2), "note": ""})
    rows.sort(key=lambda r: (-r["revenue"], not r["live"]))   # money first, even from a site now on hold
    return rows


def _series(money, days, real=True):
    n = min(days or 30, 90)
    start = time.time() - (n - 1) * DAY
    labels = [time.strftime("%Y-%m-%d", time.localtime(start + i * DAY)) for i in range(n)]
    by = {}
    for r in money["rows"]:
        if r["kind"] != "revenue" or r["ts"] < start - DAY:
            continue
        d = time.strftime("%Y-%m-%d", time.localtime(r["ts"]))
        if d not in labels:
            continue
        s = by.setdefault(_store_of(r, real), {})
        s[d] = s.get(d, 0) + float(r["amount"] or 0)
    top = sorted(by, key=lambda k: -sum(by[k].values()))[:5]
    return {"days": labels, "lines": [{"store": k, "values": [round(by[k].get(d, 0), 2) for d in labels]} for k in top]}


def _needs(db):
    tasks = [t for t in (db.get_setting("_human_tasks") or []) if not t.get("done")]
    out = [{"title": t["title"], "minutes": t.get("minutes", 5), "kind": t.get("kind", ""), "file": t.get("file", ""),
            "copy": t.get("copy", ""), "price": t.get("price")} for t in tasks[-20:]][::-1]
    return out


FOCUS = ("Walmart", "Amazon", "eBay", "Etsy", "Polar", "Gumroad", "Payhip")


def _focus_series(series):
    """Chart lines for the four stores only (every Amazon line merged into Amazon)."""
    out = {}
    for l in series.get("lines") or []:
        name = "Amazon" if str(l.get("store", "")).startswith("Amazon") else l.get("store")
        if name not in FOCUS:
            continue
        if name in out:
            out[name]["values"] = [a + b for a, b in zip(out[name]["values"], l["values"])]
        else:
            out[name] = dict(l, store=name, values=list(l["values"]))
    return dict(series, lines=list(out.values()))


def overview(db, days=7, real=True):
    now, before = _money(db, days, real), _money(db, days, real, offset=1)
    tr = traffic.summary(db, days)
    sales = []
    for r in sorted([r for r in now["rows"] if r["kind"] == "revenue"], key=lambda r: -r["ts"])[:50]:
        sales.append({"ts": r["ts"], "amount": round(float(r["amount"] or 0), 2),
                      "store": _store_of(r, real),
                      "item": earnings._item(r["note"], r["name"])})
    return {"real": real, "days": days, "mode": config.get(db, "mode"),
            "totals": {"revenue": now["revenue"], "orders": now["orders"], "visits": tr["visits"], "clicks": tr["clicks"],
                       "net": now["net"], "costs": now["costs"],
                       "change": {"revenue": _change(now["revenue"], before["revenue"]),
                                  "orders": _change(now["orders"], before["orders"])}},
            "stores": stores(db, days, real, now, tr), "sources": sources(db, days, real, now, tr),
            "series": _focus_series(_series(now, days, real)),
            "traffic": {"in": tr["in"], "out": tr["out"], "daily": tr["daily"]},
            "sales": sales, "needs": _needs(db), "ts": time.time()}


def products(db, days=7, real=True):
    """Every launched product, with where it's listed and how it's doing."""
    tr = traffic.summary(db, days)
    since = _since(days)
    sim = 0 if real else 1
    money = {}
    for r in db.q("SELECT product_id, amount, note FROM ledger WHERE kind='revenue' AND simulated=? AND ts>=?", (sim, since)):
        m = money.setdefault(r["product_id"], [0.0, 0])
        m[0] += float(r["amount"] or 0)
        m[1] += _qty(r["note"]) if (r["amount"] or 0) > 0 else 0
    items, used = [], set()
    for p in db.q("SELECT * FROM products WHERE status NOT IN ('killed','rejected') ORDER BY id DESC LIMIT 300"):
        if p["id"] in used:
            continue
        d = json.loads(p["data"] or "{}")
        m = money.get(p["id"], [0.0, 0])
        url = d.get("shop_url") or d.get("amazon_url") or p["listing_url"] or ""
        aff = p["avenue"] == "affiliate"
        live = bool(url) and p["channel"] not in ("simulated", "awaiting-channel", "awaiting-supplier", "awaiting-compliance")
        listed = ([{"store": "Amazon Associates" if aff else traffic.store_of(url), "state": "live" if live else "draft", "url": url}]
                  if url or aff else [])
        if not listed and (d.get("files") or {}).get("download"):    # digital file + copy ready: waiting for the owner's publish
            listed = [{"store": st, "state": "ready", "url": ""} for st in d.get("stores") or []]
        imgs = d.get("images") if isinstance(d.get("images"), list) else []
        img = d.get("image") or d.get("image_url") or (imgs[0] if imgs else "")
        items.append({"key": f"p:{p['id']}", "name": p["name"], "image": img if str(img).startswith(("http", "files/", "/")) else "",
                      "about": str(d.get("description") or d.get("about") or d.get("why") or "")[:400],
                      "supplier": d.get("supplier") or d.get("source") or "", "type": "Commission link" if aff else
                      p["avenue"].replace("_", " ").capitalize(), "price": p["price"], "listed": listed,
                      "views": None, "clicks": None, "orders": m[1], "revenue": round(m[0], 2),
                      "status": "Selling" if m[1] else ("Listed" if any(li["state"] != "ready" for li in listed) else
                                                         "Ready to publish" if listed else "Not listed yet"),
                      "waiting": (p["channel"] or "").replace("awaiting-", "waiting for ") if (p["channel"] or "").startswith("awaiting") else ""})
    counts = {"all": len(items), "selling": sum(1 for i in items if i["status"] == "Selling"),
              "unlisted": sum(1 for i in items if i["status"] == "Not listed yet"),
              "ready": sum(1 for i in items if i["status"] == "Ready to publish"),
              "commission": sum(1 for i in items if i["type"] == "Commission link")}
    return {"items": items, "counts": counts, "real": real, "days": days}


def product(db, key, days=7, real=True):
    for it in products(db, days, real)["items"]:
        if it["key"] == key:
            src = {}
            if it.get("page"):
                since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (days - 1) * DAY)) if days else "0000"
                traffic._ensure(db)
                for r in db.q("SELECT label, SUM(n) n FROM traffic_daily WHERE kind='view' AND page=? AND day>=? GROUP BY label "
                              "ORDER BY n DESC", (it["page"], since)):
                    src[r["label"]] = r["n"]
                outs = db.q("SELECT label, SUM(n) n FROM traffic_daily WHERE kind='out' AND page=? AND day>=? GROUP BY label",
                            (it["page"], since))
                clicks = {r["label"]: r["n"] for r in outs}
                for li in it["listed"]:
                    li["clicks"] = clicks.get(li["store"]) if li["store"] != "Northvale store" else None
            cost = 0.0
            if it["key"].startswith("p:"):
                r = db.one("SELECT unit_cost FROM products WHERE id=?", (int(it["key"][2:]),))
                cost = float(dict(r).get("unit_cost") or 0) if r else 0.0
            return dict(it, sources=[{"source": k, "visits": v} for k, v in src.items()], cost=round(cost, 2), fees=FEES)
    return {"error": "not found"}


# Each store's cut on one sale: (percent of the price, fixed $). Published rates, rounded up; they change, so the
# console labels the result an estimate. Card processing is included where the store adds it on top.
FEES = {"Walmart": (0.15, 0), "Amazon": (0.15, 0), "eBay": (0.136, 0.40), "Etsy": (0.095, 0.45),
        "Gumroad": (0.10, 0.50), "Payhip": (0.079, 0.30), "Polar": (0.04, 0.40)}


# ------------------------------------------------------------------------------------------ programs & distributors
SIGNUP = {"Amazon": "https://sellercentral.amazon.com", "Kindle Direct Publishing": "https://kdp.amazon.com",
          "Merch on Demand": "https://merch.amazon.com", "Amazon Associates + Influencer storefront": "https://affiliate-program.amazon.com",
          "eBay": "https://www.ebay.com/sl/sell", "Walmart": "https://marketplace.walmart.com", "Etsy": "https://www.etsy.com/sell",
          "TikTok": "https://seller-us.tiktok.com", "Printify": "https://printify.com/app/stores", "Gumroad": "https://gumroad.com"}


def programs(db):
    """Every program MIDAS can use, grouped by site: what it gives, what it costs, and whether it's worth joining yet."""
    from . import programs as P
    rows = P.status(db)
    out = {}
    for r in rows:
        if r.get("uses_owned_inventory") and r.get("ineligibility_reason"):
            continue                                   # needs stock we don't hold: hidden while no-inventory is on
        link = SIGNUP.get(r["program"]) or SIGNUP.get(r["site"])
        out.setdefault(r["site"], []).append({"program": r["program"], "what": r["what"], "cost": r["cost"],
                                              "ready": r["qualifies"], "how": r["how"], "link": link})
    from . import sellsites
    order = ["Walmart", "Amazon", "eBay", "Etsy", "TikTok", "Printify", "Gumroad"]
    return {"sites": [{"site": k, "programs": v, "on_hold": bool(sellsites.label(k, db))}
                      for k, v in sorted(out.items(), key=lambda kv: (bool(sellsites.label(kv[0], db)),
                                                                      order.index(kv[0]) if kv[0] in order else 99, kv[0]))]}


def distributors(db, limit=60):
    """US distributors the scout teams found and checked, best first, with what each needs from the owner."""
    from . import distributor_scouts as ds
    ds.ensure(db)
    rows = db.q("SELECT * FROM distributors WHERE status NOT IN ('rejected') ORDER BY score DESC, confidence DESC LIMIT ?", (limit,))
    items = []
    for r in rows:
        sig = json.loads(r["signals"] or "[]") if "signals" in r.keys() else []
        flags = json.loads(r["red_flags"] or "[]") if "red_flags" in r.keys() else []
        items.append({"id": r["id"], "name": r["name"], "url": r["url"], "areas": json.loads(r["areas"] or "[]"),
                      "score": r["score"], "us": bool(r["us_confirmed"]), "status": r["status"],
                      "signals": sig[:6], "flags": flags[:4], "notes": r["notes"] or ""})
    runs = db.q("SELECT COUNT(*) n, MAX(last_run) last FROM scout_runs")[0]
    from . import distributor_fit
    return {"items": items, "scouts_run": runs["n"] or 0, "last_run": runs["last"], "total": len(items),
            "fit": distributor_fit.board(db)}


# ------------------------------------------------------------------------------------------ connectors (assistant)
CONNECTORS = [  # (name, what it's for, keys that must all be set) - names only, never values
    ("Walmart Marketplace", "List, price and restock on Walmart", ["WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"]),
    ("Walmart product data", "Walmart prices, stock and reviews (walmart.io)", ["WALMART_IO_CONSUMER_ID", "WALMART_IO_PRIVATE_KEY"]),
    ("eBay", "List and sell on eBay, market data", ["EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET"]),
    ("Etsy", "Etsy listings and market data", ["ETSY_API_KEY"]),
    ("Amazon Associates", "Amazon commission links", ["AMAZON_ASSOC_TAG"]),
    ("Printify", "Print-on-demand products", ["PRINTIFY_TOKEN"]),
    ("Gumroad", "Digital product sales", ["GUMROAD_TOKEN"]),
    ("Shopify", "Shopify store", ["SHOPIFY_STORE", "SHOPIFY_TOKEN"]),
    ("Meta ads", "Facebook / Instagram ads", ["META_ACCESS_TOKEN"]),
    ("OpenRouter", "AI brain (free models)", ["OPENROUTER_API_KEY"]),
    ("Gemini", "AI brain (free tier)", ["GEMINI_API_KEY"]),
    ("Groq", "AI brain (fast free tier)", ["GROQ_API_KEY"]),
    ("Composio", "1,000+ app connectors and web search", ["COMPOSIO_CONNECT_KEY"]),
    ("Tavily", "Web search", ["TAVILY_API_KEY"]),
    ("Google search", "Web search", ["GOOGLE_API_KEY"]),
    ("Brave search", "Web search", ["BRAVE_API_KEY"]),
    ("Serper", "Google results API", ["SERPER_API_KEY"]),
    ("Exa", "AI web search", ["EXA_API_KEY"]),
    ("Kaggle GPU", "Free ad pictures and clips", ["KAGGLE_API_TOKEN"]),
    ("Email (Brevo)", "Email to buyers and you", ["BREVO_API_KEY"]),
    ("Phone alerts (ntfy)", "Push alerts to your phone", ["NTFY_TOPIC"]),
]


def connectors(db=None):
    from . import config
    out = []
    for name, what, keys in CONNECTORS:
        have = [k for k in keys if config.secret(k)]
        out.append({"name": name, "what": what, "connected": len(have) == len(keys),
                    "missing": [k for k in keys if k not in have]})
    return {"items": out, "connected": sum(1 for x in out if x["connected"]), "total": len(out)}


def assistant(db=None):
    """What the console assistant can use: its plugins (tools) and connectors."""
    from . import agent
    tools = [{"name": n, "about": d} for n, (_, d, *_r) in agent.TOOLS.items()]
    return {"tools": tools, "connectors": connectors(db)}


# ------------------------------------------------------------------------------------------ brain (knowledge graph)
CH = {"walmart": "Walmart", "amazon": "Amazon", "ebay": "eBay", "etsy": "Etsy", "polar": "Polar", "gumroad": "Gumroad", "payhip": "Payhip"}


def brain(db, limit=260):
    """MIDAS's knowledge as one graph: the four stores, what the research teams found selling on each, top sellers,
    cross-store winners, the next-winners picks and fast-growing companies, our products, the distributors (with fit
    verdicts) and the categories they cover. -> {nodes:[{id,name,type,val,info}], links:[{source,target,kind}]}"""
    from . import research_teams
    nodes, links, seen = {}, [], set()

    def node(nid, name, kind, val=1, info=""):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "name": str(name)[:80], "type": kind, "val": val, "info": str(info)[:300]}
        else:
            nodes[nid]["val"] = max(nodes[nid]["val"], val)
        return nid

    def link(a, b, kind=""):
        k = (a, b) if a < b else (b, a)
        if a != b and k not in seen:
            seen.add(k)
            links.append({"source": a, "target": b, "kind": kind})

    core = node("core", "MIDAS", "core", 12, "The engine: research, restock, distributors, pricing")
    for ch, name in CH.items():
        link(core, node(f"s:{ch}", name, "store", 8, "Store"), "sells on")
    try:
        b = research_teams.brief(db)
    except Exception:
        b = {}
    for ch, site in (b.get("sites") or {}).items():
        if ch not in CH:
            continue
        for x in [x for x in site.get("proven") or [] if x.get("popular")][:10]:
            nid = node("w:" + x["product"].lower()[:60], x["product"], "winner", 2 + min(4, x.get("evidence", 0) / 3),
                       f"Selling now on {CH[ch]} · {x.get('confidence', '')} confidence · evidence {x.get('evidence', 0)}")
            link(f"s:{ch}", nid, "selling now")
        for sname in [s.get("name") if isinstance(s, dict) else s for s in site.get("top_sellers") or []][:5]:
            if sname:
                link(f"s:{ch}", node("t:" + str(sname).lower()[:60], sname, "seller", 2, f"Top seller on {CH[ch]}"), "top seller")
    for x in b.get("cross") or []:
        nid = node("w:" + x["product"].lower()[:60], x["product"], "winner", 5, "Winning on " + ", ".join(x.get("sites") or []))
        for ch in x.get("sites") or []:
            if ch in CH:
                link(f"s:{ch}", nid, "selling now")
    nw = b.get("next_winners") or {}
    for p in nw.get("products") or []:
        nid = node("n:" + p["product"].lower()[:60], p["product"], "next", 4, (p.get("why_now") or "") + (
            " · Next: " + p["first_step"] if p.get("first_step") else ""))
        link(core, nid, "next winner")
        for ch in p.get("stores") or []:
            if ch in CH:
                link(f"s:{ch}", nid, "rising on")
    for c in nw.get("companies") or []:
        link(core, node("c:" + c["name"].lower()[:60], c["name"], "company", 3, c.get("why") or "Growing fast"), "growing")
    for it in products(db, 30, True)["items"][:60]:
        nid = node("p:" + it["key"], it["name"], "product", 2 + min(4, (it.get("orders") or 0)),
                   f"{it['type']} · {it['status']}" + (f" · ${it['revenue']:,.2f}" if it.get("revenue") else ""))
        stores = {("Amazon" if str(l["store"]).startswith("Amazon") else l["store"]) for l in it["listed"]}
        hit = [k for k, v in CH.items() if v in stores]
        for ch in hit:
            link(f"s:{ch}", nid, "listed on")
        if not hit:
            link(core, nid, "not listed yet")
    try:
        from . import distributor_fit
        fit = {i["domain"]: i["verdict"] for i in distributor_fit.board(db)["items"]}
        for d in db.q("SELECT name, domain, areas, score, status FROM distributors WHERE status != 'rejected' "
                      "ORDER BY score DESC LIMIT 45"):
            v = fit.get(d["domain"], "")
            nid = node("d:" + d["domain"], d["name"] or d["domain"], "distributor", 2 + (d["score"] or 0) / 30,
                       f"{d['domain']} · {d['status']}" + (f" · fit: {v}" if v else ""))
            try:
                areas = json.loads(d["areas"] or "[]")
            except Exception:
                areas = []
            for a in areas[:4]:
                link(nid, node("k:" + str(a).lower(), str(a).replace("-", " ").title(), "category", 2, "Product category"), "supplies")
            if not areas:
                link(core, nid, "supplier")
    except Exception:
        pass
    keep = sorted(nodes.values(), key=lambda n: (n["type"] not in ("core", "store"), -n["val"]))[:limit]
    ids = {n["id"] for n in keep}
    links = [l for l in links if l["source"] in ids and l["target"] in ids]
    deg = {}
    for l in links:
        deg[l["source"]] = deg.get(l["source"], 0) + 1
        deg[l["target"]] = deg.get(l["target"], 0) + 1
    for n in keep:
        n["links"] = deg.get(n["id"], 0)
    counts = {}
    for n in keep:
        counts[n["type"]] = counts.get(n["type"], 0) + 1
    return {"nodes": keep, "links": links, "counts": counts, "ts": time.time()}


# ------------------------------------------------------------------------------------------------ the flow (Home)
SCHEDULE = [   # Central time, mirrors engine._slot (owner 2026-12-09: minimize CPU); last item: event modules it logs as
    ("Research teams", (0, 6, 12, 18), "all six stores: what sells, who sells it, what's next", ("research", "research_teams", "next_winners")),
    ("Restock + prices", (3, 9, 15, 21), "out-of-stock and fast sellers matched to supplier stock", ("restock", "restock_sync", "repricer")),
    ("Web leads", (1, 7, 13, 19), "supplier and product leads from search", ("web_leads", "hunter", "leads")),
    ("Market trends", (4,), "trends, competitors, the analyst agent", ("market_intel", "trends")),
    ("Digital packaging", (5,), "software tools tested and zipped", ("digital", "polar")),
    ("Daily batch", (7,), "one coordinated commerce pass", ("commerce-loop", "commerce_daily", "retail-loop")),
]
FLOW_STAGES = [
    ("found", "Found", "Popular products the research teams proved are selling"),
    ("sourced", "Sourced", "A US supplier that ships one unit, or a tested file"),
    ("listed", "Listed", "Live on a store, or ready for you to publish"),
    ("sold", "Sold", "Real orders in this period"),
    ("paid", "Paid", "Money kept after costs in this period"),
]


def _last_runs(db):
    try:
        return {r["module"]: r["last"] for r in db.q("SELECT module, MAX(ts) last FROM events GROUP BY module")}
    except Exception:  # noqa: BLE001
        return {}


def _next_runs(now=None, db=None):
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    t = datetime.fromtimestamp(now or time.time(), ZoneInfo("America/Chicago"))
    out, last = [], (_last_runs(db) if db is not None else {})
    for name, hours, what, mods in SCHEDULE:
        nxt = None
        for d in (0, 1):
            day = (t + timedelta(days=d)).replace(minute=0, second=0, microsecond=0)
            for h in sorted(hours):
                c = day.replace(hour=h)
                if c > t:
                    nxt = c
                    break
            if nxt:
                break
        ran = max([last[m] for m in mods if last.get(m)] or [0]) or None
        out.append({"job": name, "what": what, "at": nxt.timestamp(), "label": nxt.strftime("%-I %p").lower(), "last": ran})
    return sorted(out, key=lambda r: r["at"])


def _activity(db, n=8):
    skip = ("cycle", "market", "decide", "allocate", "risk", "pipeline", "creatives", "skills", "evolve")
    rows = []
    try:
        for r in db.q("SELECT ts, module, message FROM events WHERE level IN ('info','warn') ORDER BY id DESC LIMIT 200"):
            if r["module"] in skip or len(rows) >= n:
                continue
            rows.append({"ts": r["ts"], "who": r["module"].replace("_", " "), "what": str(r["message"])[:160]})
    except Exception:  # noqa: BLE001
        pass
    return rows


QUIET_MODULES = ("cycle", "market", "decide", "allocate", "risk", "pipeline", "creatives", "skills", "evolve")


def activity(db, n=300, who="", q="", everything=False, problems=False):
    """Everything MIDAS logged, newest first, for the owner to read: who did it, what, when, and whether it was a problem.
    Routine engine chatter is left out unless everything=True."""
    sql, args = "SELECT ts, module, level, message FROM events WHERE level IN ('info','warn','error')", []
    if who:
        sql += " AND module=?"; args.append(who)
    if problems:
        sql += " AND level IN ('warn','error')"
    if q:
        sql += " AND message LIKE ?"; args.append(f"%{q[:60]}%")
    try:
        rows = db.q(sql + " ORDER BY id DESC LIMIT ?", (*args, max(1, min(int(n), 1000))))
        jobs = db.q("SELECT module, COUNT(*) n FROM events WHERE level IN ('info','warn','error') GROUP BY module ORDER BY n DESC")
    except Exception:  # noqa: BLE001
        rows, jobs = [], []
    items = [{"ts": r["ts"], "who": r["module"].replace("_", " "), "job": r["module"], "level": r["level"], "what": str(r["message"])[:400]}
             for r in rows if everything or who or r["module"] not in QUIET_MODULES]
    return {"items": items, "jobs": [{"job": j["module"], "who": j["module"].replace("_", " "), "n": j["n"]} for j in jobs
                                     if everything or j["module"] not in QUIET_MODULES], "ts": time.time()}


def flow(db, days=7, real=True):
    """One universal pipeline for every product, physical or digital: found -> sourced -> listed -> sold -> paid.
    Each stage says how many, shows a few examples and why they are there. Nothing is estimated."""
    from . import research_teams
    try:
        b = research_teams.brief(db)
    except Exception:  # noqa: BLE001
        b = {}
    found = []
    for ch, site in (b.get("sites") or {}).items():
        for x in [x for x in site.get("proven") or [] if x.get("popular")]:
            found.append({"name": x["product"], "tag": CH.get(ch, ch), "why": f"{x.get('confidence', '')} confidence, "
                          f"evidence {x.get('evidence', 0)}".strip(", "), "score": x.get("evidence", 0)})
    for p in (b.get("next_winners") or {}).get("products") or []:
        found.append({"name": p["product"], "tag": "Next winner", "why": p.get("why_now") or "rising", "score": 99})
    found.sort(key=lambda r: -r["score"])
    seen, uniq = set(), []
    for f in found:
        k = f["name"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    sourced = []
    for t in (db.get_setting("restock_targets") or [])[:200]:
        if t.get("supplier") or t.get("distributor"):
            sourced.append({"name": t.get("title") or t.get("name") or "item", "tag": t.get("supplier") or t.get("distributor"),
                            "why": f"profit ${float(t.get('profit') or 0):.2f}" if t.get("profit") else "supplier stock matched"})
    try:
        from . import distributor_fit
        fits = [i for i in distributor_fit.board(db)["items"] if i.get("verdict") == "fits"]
    except Exception:  # noqa: BLE001
        fits = []
    prods = products(db, days, real)["items"]
    tools = [i for i in prods if i["type"] == "Software tools"]
    sourced += [{"name": i["name"], "tag": "Digital", "why": "tested and packaged"} for i in tools if i["listed"]]
    listed = [{"name": i["name"], "tag": ", ".join(sorted({l["store"] for l in i["listed"]})),
               "why": "live" if i["status"] in ("Listed", "Selling") else "ready for you to publish", "ready": i["status"] == "Ready to publish"}
              for i in prods if i["listed"] and i["type"] != "Commission link"]
    money = _money(db, days, real)
    sales = [r for r in money["rows"] if r["kind"] == "revenue" and float(r["amount"] or 0) > 0]
    sold = [{"name": earnings._item(r["note"], r["name"]), "tag": _store_of(r, real), "why": f"${float(r['amount']):.2f}"}
            for r in sorted(sales, key=lambda r: -r["ts"])]
    by_store = {}
    for r in sales:
        k = _store_of(r, real)
        by_store[k] = by_store.get(k, 0) + float(r["amount"] or 0)
    paid = [{"name": k, "tag": "store", "why": f"${v:,.2f}"} for k, v in sorted(by_store.items(), key=lambda x: -x[1])]
    stage = {"found": (len(uniq), uniq), "sourced": (len(sourced), sourced), "listed": (len(listed), listed),
             "sold": (money["orders"], sold), "paid": (money["net"], paid)}
    notes = {"found": f"{len(b.get('cross') or [])} winning on 2+ stores" if b.get("cross") else "research runs 12, 6, 12, 6",
             "sourced": f"{len(fits)} distributors fit your model" if fits else "distributor checks run Sundays",
             "listed": f"{sum(1 for x in listed if x.get('ready'))} ready for you to publish" if any(x.get("ready") for x in listed)
             else "needs a connected store", "sold": f"{len(by_store)} store{'s' if len(by_store) != 1 else ''} with sales",
             "paid": f"${money['revenue']:,.2f} in, ${money['costs']:,.2f} costs"}
    out = []
    for key, name, means in FLOW_STAGES:
        n, items = stage[key]
        out.append({"key": key, "name": name, "means": means, "count": n, "money": key == "paid",
                    "items": items[:3], "note": notes[key]})
    return {"stages": out, "next": _next_runs(db=db), "activity": _activity(db), "needs": _needs(db)[:4],
            "real": real, "days": days, "mode": config.get(db, "mode"), "ts": time.time()}


def product_action(db, action, keys, price=None):
    """The owner picked products on the Products page and chose what happens to them.
    sell:   MIDAS sells it. A software tool is packaged, published on Polar (when connected) and announced on the
            owner's connected social accounts with its buy link; otherwise it waits as one clear publish task.
    delete: it leaves the shop: hidden everywhere, never re-added, its open tasks closed. Sales history is kept."""
    import json as _j
    from . import digital, polar
    ids = []
    for k in keys or []:
        try:
            ids.append(int(str(k).split(":")[-1]))
        except ValueError:
            continue
    out = []
    for pid in ids[:100]:
        p = db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            out.append({"id": pid, "ok": False, "note": "not found"})
            continue
        d = _j.loads(p["data"] or "{}")
        if action == "delete":
            db.x("UPDATE products SET status='rejected' WHERE id=?", (pid,))
            with db.lock:
                tasks = db.get_setting("_human_tasks") or []
                for t in tasks:
                    if not t.get("done") and p["name"] in str(t.get("title", "")):
                        t["done"] = True
                db.set_setting("_human_tasks", tasks)
            db.log("info", "owner", f"deleted '{p['name']}' from the shop")
            out.append({"id": pid, "ok": True, "note": "deleted"})
            continue
        if action == "price":
            try:
                new = round(float(price), 2)
            except (TypeError, ValueError):
                return {"error": "price must be a number"}
            if new <= 0:
                return {"error": "price must be above $0"}
            db.x("UPDATE products SET price=? WHERE id=?", (new, pid))
            db.log("info", "owner", f"price of '{p['name']}' set to ${new:.2f} (was ${float(p['price'] or 0):.2f})")
            out.append({"id": pid, "ok": True, "note": f"price ${new:.2f}"})
            continue
        if action != "sell":
            return {"error": "action: sell | delete | price"}
        d["owner_sell"] = True
        db.update("products", pid, data=d)
        if p["status"] in ("rejected", "killed"):
            db.x("UPDATE products SET status='testing' WHERE id=?", (pid,))
        note = ""
        url = (d.get("polar") or {}).get("url") or (dict(p).get("listing_url") or "")
        if p["avenue"] == "software_tools":
            if not (d.get("files") or {}).get("download"):
                digital.tick(db)                                         # package it now
                d = _j.loads((db.one("SELECT data FROM products WHERE id=?", (pid,)) or {"data": "{}"})["data"] or "{}")
            f = (d.get("files") or {}).get("download")
            if not url and f and polar.configured():
                url = polar.publish(db, dict(db.one("SELECT * FROM products WHERE id=?", (pid,))), f).get("url") or ""
            note = "live on Polar" if url else ("waiting for POLAR_ACCESS_TOKEN to publish by itself" if f else "its file is being built")
        posted = _announce(db, pid, p["name"], url) if url else {}
        if posted:
            note += ", posted to " + ", ".join(posted)
        db.log("info", "owner", f"sell '{p['name']}': {note or 'queued'}")
        out.append({"id": pid, "ok": True, "note": note or "queued to sell", "url": url, "posted": posted})
    return {"ok": True, "done": out}


def _announce(db, pid, name, url):
    """Post the new product with its buy link on the owner's connected accounts (he chose Sell, so this goes out now)."""
    try:
        from . import config, social_composio as sc
        if not config.secret("COMPOSIO_CONNECT_KEY"):
            return {}
        was = {p: sc.live(db, p) for p in ("facebook", "x", "instagram")}
        for p in was:
            sc.set_live(db, p, True)
        try:
            return sc.cross_post(db, {"id": None, "product_id": pid, "title": name, "body": f"{name} is out now."}, url) or {}
        finally:
            for p, v in was.items():
                sc.set_live(db, p, v)
    except Exception as e:  # noqa: BLE001
        db.log("warn", "owner", f"announcing '{name}' failed: {str(e)[:150]}")
        return {}


# ------------------------------------------------------------------ suppliers (the distributors orders go to)
SUPPLIER_FIELDS = ("name", "feed_url", "format", "auth_secret", "order_email", "order_url", "status_url", "ship", "returns",
                   "marketplaces", "min_stock", "list_all", "paused", "handling_days", "ship_from_city", "ship_from_state",
                   "ship_from_zip")


def suppliers_view(db):
    from . import fulfill
    fulfill.ensure(db)
    stock = {r["supplier"]: dict(r) for r in db.q(
        "SELECT supplier, COUNT(*) items, SUM(stock>0) in_stock, MAX(ts) ts FROM supplier_stock GROUP BY supplier")}
    out = []
    for s in db.get_setting("suppliers") or []:
        st = stock.get(s.get("name"), {})
        how = "order API" if s.get("order_url") else "email" if s.get("order_email") else None
        prob = ("No way to place orders yet: add an order email or an order API" if not how else
                "Not marked as taking returns, so Walmart won't list its items" if not s.get("returns") else
                "No product feed address" if not s.get("feed_url") else None)
        out.append(dict({k: s.get(k) for k in SUPPLIER_FIELDS}, items=st.get("items", 0), in_stock=st.get("in_stock", 0),
                        synced=st.get("ts"), ordering=how, stores=[m.lower() for m in s.get("marketplaces") or ["walmart"]],
                        problem=prob))
    return {"suppliers": out}


def supplier_action(db, action, sup):
    from . import restock
    sup = {k: v for k, v in (sup or {}).items() if k in SUPPLIER_FIELDS}
    name = str(sup.get("name") or "").strip()[:60]
    if not name:
        return {"error": "a supplier needs a name"}
    lst = [s for s in (db.get_setting("suppliers") or []) if s.get("name") != name]
    old = next((s for s in (db.get_setting("suppliers") or []) if s.get("name") == name), {})
    if action == "delete":
        db.set_setting("suppliers", lst)
        db.log("info", "owner", f"supplier {name} removed")
        return {"ok": True}
    if action == "pause":
        sup = dict(old, paused=not old.get("paused"))
    elif action in ("save", "test"):
        sup = {**old, **sup, "name": name}
        for k in ("ship", "min_stock"):
            if sup.get(k) not in (None, ""):
                try:
                    sup[k] = float(sup[k])
                except (TypeError, ValueError):
                    return {"error": f"{k} must be a number"}
        if "returns" in sup:
            sup["returns"] = sup["returns"] in (True, "true", "1", "yes", "on", 1)
        if "marketplaces" in sup:
            mk = sup["marketplaces"]
            mk = [m.strip().lower() for m in (mk.split(",") if isinstance(mk, str) else mk or [])]
            mk = [m for m in mk if m in ("walmart", "ebay", "amazon")]
            if not mk:
                return {"error": "pick at least one store their agreement allows (Walmart, eBay, Amazon)"}
            sup["marketplaces"] = mk
        if sup.get("min_stock") not in (None, ""):
            sup["min_stock"] = int(sup["min_stock"])
        if sup.get("handling_days") not in (None, ""):
            hd = int(float(sup["handling_days"]))
            if not 0 <= hd <= 10:
                return {"error": "handling days: 0 to 10 (business days from order to the carrier)"}
            sup["handling_days"] = hd
        if sup.get("ship_from_zip") not in (None, ""):
            z = str(sup["ship_from_zip"]).strip()
            if not (len(z) == 5 and z.isdigit()):
                return {"error": "ships-from ZIP: 5 digits (the warehouse they ship from; eBay shows it as the item location)"}
            sup["ship_from_zip"] = z
        if sup.get("ship_from_state") not in (None, ""):
            st = str(sup["ship_from_state"]).strip().upper()
            if len(st) != 2 or not st.isalpha():
                return {"error": "ships-from state: 2 letters, like CA"}
            sup["ship_from_state"] = st
        if sup.get("order_email") and "@" not in str(sup["order_email"]):
            return {"error": "order email doesn't look like an email address"}
        for k in ("feed_url", "order_url", "status_url"):
            if sup.get(k) and not str(sup[k]).startswith("https://"):
                return {"error": f"{k.replace('_', ' ')} must start with https://"}
    else:
        return {"error": "action: save | test | pause | delete"}
    if action == "test":
        if not sup.get("feed_url"):
            return {"error": "add the product feed address first"}
        try:
            items = restock.load_feed(sup)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"couldn't read the feed: {str(e)[:160]}"}
        from . import fulfill
        fulfill.remember_stock(db, {name: items})
        good = [i for i in items if i.get("upc")]
        return {"ok": True, "items": len(items), "with_upc": len(good), "in_stock": sum(1 for i in good if i.get("stock", 0) > 0),
                "sample": [{k: i.get(k) for k in ("title", "upc", "cost", "stock")} for i in good[:3]]}
    db.set_setting("suppliers", lst + [sup])
    db.log("info", "owner", f"supplier {name} {'paused' if sup.get('paused') else 'saved'}")
    return {"ok": True, "supplier": sup}
