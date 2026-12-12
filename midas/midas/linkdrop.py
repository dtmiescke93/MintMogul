"""Add a product by link: the owner pastes one link, MIDAS works out which store or program it belongs to and puts it
in the right place.

    your own listing (Gumroad, Amazon, Etsy, Payhip, TPT, eBay)
        -> attached to the matching product as its store link (click counts and sales tracking follow it);
           no matching product -> added as its own product so its sales are counted
    someone else's product (Amazon, Walmart, eBay, TikTok Shop...)
        -> the commission lane (Amazon Associates, eBay Partner Network, Walmart Creator...), where it must pass the
           quality bar (US warehouse, good reviews, real commission, genuine) before anything promotes it
    a Printify product -> linked as merch (Printify's own API gives its title)

Read-only toward the stores: nothing is listed, posted or bought anywhere. Amazon pages are never fetched (the title
comes from the link itself, a matching product, or the owner); Gumroad and Printify are read only through their APIs.
"""
import json
import re
from urllib.parse import urlparse

from . import config, sales_sync

OWN_STORES = {"gumroad.com": "Gumroad", "etsy.com": "Etsy", "payhip.com": "Payhip",
              "teacherspayteachers.com": "Teachers Pay Teachers"}
AFFILIATE = {"walmart.com": ("Walmart", "walmart_creator"), "tiktok.com": ("TikTok Shop", "tiktok_shop_affiliate"),
             "target.com": ("Target", "target")}
ASIN = re.compile(r"/(?:dp|gp/product|gp/aw/d|d)/([A-Z0-9]{10})(?:[/?]|$)", re.I)


def _host(url):
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _ends(host, base):
    return host == base or host.endswith("." + base)


def _slug_title(path):
    """Words from a URL slug: /Farm-Friends-Coloring-Book/dp/B0.. -> 'Farm Friends Coloring Book'."""
    best = ""
    for part in path.split("/"):
        words = re.sub(r"[-_+]+", " ", part).strip()
        if len(words.split()) >= 2 and len(words) > len(best) and not re.search(r"\d{6,}", words):
            best = words
    return best.title() if best and best.islower() else best


def classify(url):
    """-> {store, kind: own|affiliate|merch|either, slot: shop|amazon, title_hint, id} or {error}."""
    u = (url or "").strip()
    p = urlparse(u)
    if p.scheme != "https" or not p.hostname or len(u) > 600:
        return {"error": "paste a full https:// link to the product"}
    host = _host(u)
    if host in ("amzn.to", "a.co") or _ends(host, "amzn.to"):
        return {"error": "that's a short Amazon link; open it and paste the full amazon.com link instead"}
    for base, name in OWN_STORES.items():
        if _ends(host, base):
            pid = None
            if base == "gumroad.com":
                m = re.search(r"/l/([^/?#]+)", p.path)
                pid = m.group(1) if m else None
            elif base == "etsy.com":
                m = re.search(r"/listing/(\d+)", p.path)
                pid = m.group(1) if m else None
            return {"store": name, "kind": "own", "slot": "amazon" if name == "Amazon KDP" else "shop",
                    "title_hint": _slug_title(p.path), "id": pid}
    if re.match(r"amazon\.(com|ca|co\.uk|de|fr|es|it|com\.au|co\.jp|in|com\.mx)$", host):
        m = ASIN.search(p.path)
        if not m:
            return {"error": "that Amazon link has no product in it (look for /dp/ in the link)"}
        return {"store": "Amazon", "kind": "either", "slot": "amazon", "title_hint": _slug_title(p.path.split("/dp/")[0]),
                "id": m.group(1).upper(), "network": "amazon_associates"}
    if _ends(host, "ebay.com"):
        m = re.search(r"/itm/(?:[^/]+/)?(\d{9,})", p.path)
        return {"store": "eBay", "kind": "either", "slot": "shop", "title_hint": _slug_title(p.path),
                "id": m.group(1) if m else None, "network": "ebay_partner_network"}
    if _ends(host, "printify.com"):
        m = re.search(r"products?/([0-9a-f]{24})", u)
        return {"store": "Printify", "kind": "merch", "slot": "shop", "title_hint": "", "id": m.group(1) if m else None}
    for base, (name, net) in AFFILIATE.items():
        if _ends(host, base):
            return {"store": name, "kind": "affiliate", "slot": "shop", "title_hint": _slug_title(p.path), "network": net}
    return {"error": f"{host} isn't a store or program MIDAS works with yet"}


def _gumroad_product(permalink, get=None):
    """(name, price) of one of the owner's Gumroad products, via Gumroad's API; None if it isn't theirs."""
    tok = config.secret("GUMROAD_TOKEN")
    if not tok or not permalink:
        return None
    from . import connectors
    get = get or (lambda url: connectors._req("GET", url))
    for pr in (get(f"https://api.gumroad.com/v2/products?access_token={tok}") or {}).get("products", []):
        names = {str(pr.get(k) or "").lower().rstrip("/").rsplit("/", 1)[-1] for k in ("short_url", "custom_permalink", "id")}
        if permalink.lower() in names:
            return {"title": pr.get("name"), "price": (pr.get("price") or 0) / 100, "published": pr.get("published")}
    return None


def _printify_product(pid, get=None):
    tok, shop = config.secret("PRINTIFY_TOKEN"), config.secret("PRINTIFY_SHOP_ID")
    if not (tok and shop and pid):
        return None
    from . import connectors
    h = {"Authorization": f"Bearer {tok}"}
    get = get or (lambda url: connectors._req("GET", url, h))
    r = get(f"https://api.printify.com/v1/shops/{shop}/products/{pid}.json") or {}
    if not r.get("title"):
        return None
    prices = [v.get("price", 0) for v in r.get("variants", []) if v.get("is_enabled")]
    return {"title": r["title"], "price": (min(prices) / 100) if prices else None}


def _books(db):
    """Our own products a pasted listing link can belong to (name, title it's listed under, saved links)."""
    out = []
    for p in db.q("SELECT id, name, listing_url, data FROM products WHERE status NOT IN ('killed','rejected') "
                  "AND avenue != 'affiliate' ORDER BY id DESC LIMIT 500"):
        d = json.loads(p["data"] or "{}")
        links = {k: v for k, v in (("shop", d.get("shop_url") or ""), ("amazon", d.get("amazon_url") or "")) if v}
        lt = d.get("listing_title") or ((d.get("listing") or {}).get("title") if isinstance(d.get("listing"), dict) else "")
        out.append({"product_id": p["id"], "title": p["name"], "listing_title": lt or "",
                    "links": links})
    return out


GENERIC = {"book", "books", "coloring", "colouring", "activity", "for", "kids", "kid", "the", "a", "an", "and", "of",
           "with", "ages", "age", "toddlers", "toddler", "workbook", "printable", "pages", "page", "edition", "vol",
           "volume", "boys", "girls", "children", "childrens", "fun", "easy", "big", "my", "first", "to", "in", "on"}


def _norm(s):
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in GENERIC)


def match_product(db, title, ask=None, strict=False):
    """Our product this title is for: the same distinctive words first (generic words like 'printable planner'
    don't count); if none, the AI picks from the list (or says none). strict: for stores where the link may
    be someone else's product (Amazon, eBay), only a near-exact match counts without the AI."""
    books = _books(db)
    t = _norm(title)
    if not t or not books:
        return None
    tw = set(t.split())
    best, score = None, 0.0
    for b in books:
        for name in (b["title"], b["listing_title"]):
            n = _norm(name)
            if not n:
                continue
            s = 1.0 if n == t else .95 if (n in t or t in n) else len(tw & set(n.split())) / max(1, min(len(tw), len(n.split())))
            if s > score:
                best, score = b, s
    if score >= (.95 if strict else .6):
        return best
    if ask is None:
        try:
            from . import llm
            ask = lambda p: llm.ask_json(p, default={})  # noqa: E731
        except Exception:  # noqa: BLE001
            return None
    try:
        menu = "\n".join(f"{i}: {b['title']}" for i, b in enumerate(books[:80]))
        r = ask(f"A store listing is titled: {title!r}. Which of these products is it the same product as? Reply JSON "
                f"{{\"index\": <number or null>}}. Use null unless it is clearly the same product.\n{menu}") or {}
        i = r.get("index") if isinstance(r, dict) else None
        return books[int(i)] if i is not None and 0 <= int(i) < len(books[:80]) else None
    except Exception:  # noqa: BLE001
        return None


def _attach(db, book, slot, url):
    """Save the store link on the product (shop or Amazon slot); its sales and clicks then land on it."""
    links = dict(book["links"])
    replaced = links.get(slot) if links.get(slot) and links.get(slot) != url else None
    links[slot] = url
    p = db.one("SELECT data FROM products WHERE id=?", (book["product_id"],))
    d = json.loads((p or {}).get("data") or "{}")
    d["shop_url"], d["amazon_url"] = links.get("shop", ""), links.get("amazon", "")
    db.update("products", book["product_id"], data=d, listing_url=links.get("shop") or links.get("amazon") or "")
    db.log("info", "linkdrop", f"store link saved for '{book['title'][:50]}'")
    from . import digital
    digital.close_published(db)                      # its "Publish" task in Needs you is done now
    return {"ok": True, "links": links}, replaced


def add(db, url, kind=None, title=None, price=None, screenshot=None, ask=None, get=None):
    """Put one product link where it belongs. kind: None (decide), 'mine' or 'affiliate'. -> result for the owner."""
    c = classify(url)
    if c.get("error"):
        return {"ok": False, "error": c["error"]}
    url = url.strip()
    if kind not in (None, "", "auto", "mine", "affiliate"):
        return {"ok": False, "error": "kind must be mine or affiliate"}
    info = {}
    if c["store"] == "Gumroad":
        info = _gumroad_product(c.get("id"), get) or {}
        if not info and config.secret("GUMROAD_TOKEN"):
            return {"ok": False, "store": "Gumroad", "error": "that product isn't in your Gumroad account. Gumroad "
                    "links are for your own products; publish it on Gumroad first, then paste its link again"}
    if c["store"] == "Printify":
        info = _printify_product(c.get("id"), get) or {}
    title = (title or info.get("title") or c.get("title_hint") or "").strip()[:160]
    price = price if price not in (None, "") else info.get("price")
    book = match_product(db, title, ask, strict=c["kind"] == "either") if title and c["store"] != "Printify" else None
    mine = c["kind"] in ("own", "merch") or kind == "mine" or (c["kind"] == "either" and kind != "affiliate" and book)
    if kind == "affiliate" and c["kind"] in ("own", "merch"):
        return {"ok": False, "error": f"{c['store']} links are your own listings, not someone else's product"}

    if not mine:                                     # someone else's product: the commission lane and its quality bar
        from . import affiliate, commission_lane
        if screenshot:
            res = commission_lane.import_results(db, c["store"], image_path=screenshot)
            if res:
                return {"ok": True, "where": "commission lane", "store": c["store"], "program": c.get("network"),
                        "results": res, "message": f"Checked {len(res)} product(s) from the screenshot against the "
                        "quality bar; approved ones get promoted with your commission link."}
        tagged, net = affiliate.tag_url(url)
        v = commission_lane.add(db, {"title": title or c["store"] + " product", "url": tagged, "price": price or 0,
                                     "owner_pick": c.get("network") == "amazon_associates"}, c.get("network"))
        need = [] if v["ok"] else ["a screenshot of the product page (rating, reviews, ships from, commission %)"]
        prog = {"amazon_associates": "Amazon Associates", "ebay_partner_network": "eBay Partner Network",
                "walmart_creator": "Walmart Creator", "tiktok_shop_affiliate": "TikTok Shop affiliate"}.get(c.get("network"), c["store"])
        return {"ok": True, "where": "commission lane", "store": c["store"], "program": prog, "approved": v["ok"],
                "why": v["why"], "tagged": bool(net), "need": need,
                "message": (f"Added to {prog}. It passed the quality bar, so MIDAS will promote it." if v["ok"] else
                            f"Saved for {prog}, but it can't be promoted until it passes the quality bar: "
                            + "; ".join(v["why"]) + ". Add a screenshot of the product page and it'll be checked again.")
                + ("" if net or c.get("network") not in ("amazon_associates", "ebay_partner_network") else
                   " Your commission ID for this program isn't set yet, so the link earns nothing until it is.")}

    if book:                                         # own listing of one of our products: becomes its store link
        r, replaced = _attach(db, book, c["slot"], url)
        if r.get("error"):
            return {"ok": False, "error": r["error"]}
        store = "Amazon KDP" if c["store"] == "Amazon" else c["store"]
        return {"ok": True, "where": "product", "store": store, "product": book["title"], "product_id": book["product_id"],
                "replaced": replaced,
                "message": f"Linked to '{book['title']}' as its {store} listing. Its clicks and sales are counted "
                           f"under {store}."
                           + (f" (This replaced the earlier link {replaced}.)" if replaced else "")}

    # own listing with no matching product: a new product, so sales and clicks have somewhere to land
    if not title:
        return {"ok": False, "error": "couldn't tell what this product is called; add its title and paste the link again"}
    store = "Amazon KDP" if c["store"] == "Amazon" else c["store"]
    avenue = {"Printify": "print_on_demand", "Etsy": "digital_products"}.get(store, "digital_products")
    old = db.one("SELECT id FROM products WHERE listing_url=?", (url,))
    data = {"added_by_link": True, "store": store, ("amazon_url" if c["slot"] == "amazon" else "shop_url"): url}
    if c["store"] == "Printify" and c.get("id"):
        data["printify_product_id"] = c["id"]
    if old:
        return {"ok": True, "where": "product", "store": store, "product_id": old["id"], "message": "Already added."}
    pid = db.insert("products", name=title, avenue=avenue, price=float(price or 0), status="owner_listed",
                    channel=store.lower().replace(" ", "_"), listing_url=url, data=json.dumps(data))
    db.log("info", "linkdrop", f"owner added '{title[:60]}' on {store} by link")
    note = ""
    if c["store"] == "Printify":
        note = " Printify only prints and ships: buyers need a store connected to your Printify shop to buy it."
    return {"ok": True, "where": "product", "store": store, "product_id": pid,
            "message": f"Added '{title}' as your {store} product. Its sales will be counted under {store}." + note}


def from_text(text):
    """Pull the first https link out of a chat message ('add this: https://...')."""
    m = re.search(r"https://[^\s<>\"']+", text or "")
    return m.group(0).rstrip(").,;") if m else None

