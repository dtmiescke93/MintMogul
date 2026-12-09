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

from . import config, earnings, site, traffic

DAY = 86400
NAMES = {"gumroad": "Gumroad", "etsy": "Etsy", "walmart": "Walmart", "ebay": "eBay", "amazon_kdp": "Amazon KDP",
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


def _storefront_rows(real, lo, hi, path=None):
    """Money taken by the storefront's own checkout (MintMogul's ledger, a separate database), shaped like MIDAS
    ledger rows so it shows up as its own store. Read-only; missing database = nothing."""
    path = Path(path or Path(os.environ.get("MINTMOGUL_DATA") or Path(__file__).resolve().parents[2] / "var") / "mintmogul.db")
    if not path.exists():
        return []
    out = []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            for r in con.execute("""SELECT l.ts, l.kind, l.amount, l.memo, p.slug FROM ledger l
                                    LEFT JOIN products p ON p.id=l.product_id WHERE l.simulated=?""", (0 if real else 1,)):
                try:
                    ts = datetime.fromisoformat(str(r["ts"])).timestamp()
                except ValueError:
                    continue
                if not (lo <= ts < hi):
                    continue
                kind = "revenue" if r["kind"] in ("revenue", "refund") else "fee"
                item = (r["slug"] or "").replace("-", " ") or "storefront item"
                verb = "reversed" if r["kind"] == "refund" else "sale"
                out.append({"ts": ts, "kind": kind, "amount": float(r["amount"] or 0), "note": f"storefront {verb}: {item}",
                            "product_id": None, "name": None, "avenue": None, "channel": "storefront"})
        finally:
            con.close()
    except sqlite3.Error:
        return []
    return out


def _store_of(r, real):
    return _name(earnings._source(r["note"])) if real or (r["channel"] == "storefront") else _practice_store(r)


def _money(db, days, real, offset=0):
    """Ledger rows for a period -> {store: {revenue, orders, costs}}, plus totals."""
    lo = _since(days, offset)
    hi = _since(days, offset - 1) if (days and offset) else time.time() + 1
    rows = [dict(r) for r in db.q("""SELECT l.ts, l.kind, l.amount, l.note, l.product_id, p.name, p.avenue, p.channel
                   FROM ledger l LEFT JOIN products p ON p.id=l.product_id
                   WHERE l.simulated=? AND l.ts>=? AND l.ts<?""", (0 if real else 1, lo, hi))]
    rows += _storefront_rows(real, lo, hi)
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
    return {"kdp_books": "Amazon KDP", "digital_products": "Gumroad", "print_on_demand": "Etsy",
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


def _book_links(db):
    """Every finished book with its saved store links (bought or not)."""
    out = []
    for b in db.q("SELECT build_id, token, title, listing, product_id, ts FROM builds WHERE status='ready' OR status IS NULL "
                  "ORDER BY id DESC LIMIT 500"):
        lst = json.loads(b["listing"] or "{}")
        links = {k: v for k, v in (lst.get("store_links") or {}).items() if v}
        out.append({"build_id": b["build_id"], "token": b["token"], "title": b["title"], "product_id": b["product_id"],
                    "links": links, "slug": site.slug(b["title"]),
                    "price": (lst.get("amazon_kdp") or {}).get("list_price_usd"), "ts": b["ts"]})
    return out


def _pod_kinds():
    from . import podcatalog
    bps = podcatalog._load().get("blueprints") or []
    n = sum(1 for k in podcatalog.KINDS if podcatalog._candidates(bps, k)) if bps else 0
    return n or len(podcatalog.KINDS)


def _storefront_status():
    try:
        import tomllib
        pol = tomllib.loads((Path(__file__).resolve().parents[2] / "policy.toml").read_text())
        live = bool(pol.get("live_payments") or (pol.get("autonomy") or {}).get("live_payments"))
    except Exception:  # noqa: BLE001
        live = False
    if not os.environ.get("MINTMOGUL_PAY_TO_EVM"):
        return "Needs your wallet address"
    if (os.environ.get("MINTMOGUL_X402_NETWORK") or "eip155:84532") in ("eip155:84532", "eip155:11155111", "base-sepolia"):
        return "On a test network (no real money)"
    return "Live" if live else "Off until you say go"


def stores(db, days=7, real=True, money=None, tr=None):
    money = money or _money(db, days, real)
    tr = tr or traffic.summary(db, days)
    books = _book_links(db)
    clicks = {o["store"]: o["clicks"] for o in tr["out"]}
    on = lambda name: sum(1 for b in books if any(traffic.store_of(u) == name for u in b["links"].values()))  # noqa: E731
    live_pages = len(site.books(db))
    aff = db.one("SELECT COUNT(*) c FROM products WHERE avenue='affiliate' AND status NOT IN ('killed','rejected')")["c"]
    amazon_seller = any(_secret(k) for k in ("AMAZON_SP_REFRESH_TOKEN", "SP_API_REFRESH_TOKEN", "AMAZON_SELLER_ID"))
    reg = [   # owner: only these four stores (everything else is on hold and not shown as a store)
        ("Walmart", 0, "Connected" if _secret("WALMART_CLIENT_ID") else "Not set up",
         "Needs your LLC and its new EIN first, then the Walmart Marketplace application."),
        ("Amazon", 0, "Connected" if amazon_seller else "Waiting on your seller account",
         "Amazon seller account (sell products). Opens after the LLC + EIN."),
        ("eBay", 0, "Connected" if _secret("EBAY_REFRESH_TOKEN") else ("Ready to connect" if _secret("EBAY_CLIENT_ID")
                                                                         else "Waiting on eBay approval"),
         "Keys are in. Tap Save on eBay's Marketplace Account Deletion page to switch them on."
         if _secret("EBAY_CLIENT_ID") and not _secret("EBAY_REFRESH_TOKEN") else ""),
        ("Etsy", on("Etsy"), "Live" if on("Etsy") else ("Ready to connect" if _secret("ETSY_API_KEY") else "Not set up"), ""),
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
    books = _book_links(db)
    clicks = {o["store"]: o["clicks"] for o in tr["out"]}
    on = lambda name: sum(1 for b in books if any(traffic.store_of(u) == name for u in b["links"].values()))  # noqa: E731
    live_pages = len(site.books(db))
    aff = db.one("SELECT COUNT(*) c FROM products WHERE avenue='affiliate' AND status NOT IN ('killed','rejected')")["c"]
    reg = [
        ("Amazon KDP", on("Amazon"), "Live" if on("Amazon") else "No books listed yet",
         "Sales come in from your KDP sales report (Amazon shares no visit numbers)."),
        ("Gumroad", on("Gumroad"), "Live" if on("Gumroad") else ("Connected" if _secret("GUMROAD_TOKEN") else "Not set up"),
         "Sales sync automatically." if _secret("GUMROAD_TOKEN") else "Add GUMROAD_TOKEN so sales sync automatically."),
        ("Northvale store", live_pages, "Live" if live_pages else "No books for sale yet",
         "Your own pages. They send shoppers to the stores above."),
        ("Amazon Associates", aff, "Live" if _secret("AMAZON_ASSOC_TAG") else "Not set up",
         "Commission links on products from other brands."),
        ("eBay", 0, "Connected" if _secret("EBAY_REFRESH_TOKEN") else ("Ready to connect" if _secret("EBAY_CLIENT_ID")
                                                                         else "Waiting on eBay approval"), ""),
        ("Etsy", on("Etsy"), "Live" if on("Etsy") else "Not set up", ""),
        ("Walmart", 0, "Connected" if _secret("WALMART_CLIENT_ID") else "Not set up", "Needs your EIN first."),
        ("Printify", 0, ("Connected" if _secret("PRINTIFY_SHOP_ID") else "Needs shop ID") if _secret("PRINTIFY_TOKEN")
         else "Not set up", f"Prints and ships {_pod_kinds()} kinds of products in the US. Sales show under the store "
                            "the buyer paid on."),
        ("Northvale storefront (direct)", None, _storefront_status(),
         "Direct checkout for digital products and APIs (paid in USDC to your wallet)."),
    ]
    from . import sellsites
    rows, seen = [], set()
    for name, listings, status, note in reg:
        if sellsites.label(name, db):                    # kept for later, not selling now
            status, note = "On hold", "Kept for later. Your focus: Walmart, Amazon, eBay and Etsy."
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
    out = [{"title": t["title"], "minutes": t.get("minutes", 5), "kind": t.get("kind", "")} for t in tasks[-8:]][::-1]
    unlisted = [b for b in _book_links(db) if not b["links"]]
    if unlisted:
        out.insert(0, {"title": f"List {len(unlisted)} finished book{'s' if len(unlisted) != 1 else ''} on a store "
                                f"(Products → Not listed yet)", "minutes": 5 * len(unlisted), "kind": "list_books"})
    return out


FOCUS = ("Walmart", "Amazon", "eBay", "Etsy")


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
    """Every finished book and every launched product, with where it's listed and how it's doing."""
    tr = traffic.summary(db, days)
    since = _since(days)
    sim = 0 if real else 1
    money = {}
    for r in db.q("SELECT product_id, amount, note FROM ledger WHERE kind='revenue' AND simulated=? AND ts>=?", (sim, since)):
        m = money.setdefault(r["product_id"], [0.0, 0])
        m[0] += float(r["amount"] or 0)
        m[1] += _qty(r["note"]) if (r["amount"] or 0) > 0 else 0
    items, used = [], set()
    for b in _book_links(db):
        page = f"/books/{b['slug']}"
        p = db.one("SELECT * FROM products WHERE id=?", (b["product_id"],)) if b["product_id"] else None
        if p:
            used.add(p["id"])
        m = money.get(b["product_id"], [0.0, 0])
        listed = [{"store": traffic.store_of(u), "state": "live", "url": u} for u in b["links"].values()]
        if b["links"]:
            listed.append({"store": "Northvale store", "state": "live", "url": page})
        items.append({"key": f"b:{b['build_id']}", "name": b["title"], "type": "Book", "price": b["price"],
                      "image": f"files/{b['build_id']}/cover_front.png",
                      "listed": listed, "views": tr["page_views"].get(page, 0),
                      "clicks": sum(tr["page_out"].get(page, {}).values()), "orders": m[1], "revenue": round(m[0], 2),
                      "status": "Selling" if m[1] else ("Listed" if b["links"] else "Not listed yet"), "page": page})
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
        imgs = d.get("images") if isinstance(d.get("images"), list) else []
        img = d.get("image") or d.get("image_url") or (imgs[0] if imgs else "")
        items.append({"key": f"p:{p['id']}", "name": p["name"], "image": img if str(img).startswith(("http", "files/", "/")) else "",
                      "about": str(d.get("description") or d.get("about") or d.get("why") or "")[:400],
                      "supplier": d.get("supplier") or d.get("source") or "", "type": "Commission link" if aff else
                      p["avenue"].replace("_", " ").capitalize(), "price": p["price"], "listed": listed,
                      "views": None, "clicks": None, "orders": m[1], "revenue": round(m[0], 2),
                      "status": "Selling" if m[1] else ("Listed" if listed else "Not listed yet"),
                      "waiting": (p["channel"] or "").replace("awaiting-", "waiting for ") if (p["channel"] or "").startswith("awaiting") else ""})
    counts = {"all": len(items), "selling": sum(1 for i in items if i["status"] == "Selling"),
              "unlisted": sum(1 for i in items if i["status"] == "Not listed yet"),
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
            return dict(it, sources=[{"source": k, "visits": v} for k, v in src.items()])
    return {"error": "not found"}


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
CH = {"walmart": "Walmart", "amazon": "Amazon", "ebay": "eBay", "etsy": "Etsy"}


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
    # categories that research covers link to the core so the map stays one piece
    for k in [n for n in nodes if n.startswith("k:")]:
        link(core, k, "covers")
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
