"""Where "Top 10" products come from: official APIs only, never scraping.

    ebay(query)     eBay Browse API (your App ID + Cert ID); links come back already carrying your eBay Partner Network
                    campaign, and eBay allows affiliates to show its listing photos
    amazon(query)   Amazon's product API for Associates (opens after your first 3 qualifying sales); off until its keys
                    are set: AMAZON_CREATORS_CREDENTIAL_ID / AMAZON_CREATORS_CREDENTIAL_SECRET
    walmart(query)  Walmart's affiliate product API (after Walmart Creator approves you); off until WALMART_AFFILIATE_KEY

Every candidate passes the quality bar (quality()) before it can be in a list: new condition, a US seller with a long,
clean record, not suspiciously cheap next to the others (a classic fake sign), nothing regulated or counterfeit-worded,
and brand-name electronics only from very large, near-perfect sellers.
"""
import base64
import re
import time
import urllib.parse

from . import config

EBAY_TOKEN = {"tok": None, "exp": 0}
LAST_ERRORS = {}                       # source -> its last error, shown in the log when a list comes up empty
FAKE = ("replica", "1:1", "aaa quality", "inspired by", "dupe", "knockoff", "knock-off", "mirror quality", "unbranded designer",
        "first copy", "super copy", "compatible with", "not original", "oem style")
ELECTRONICS = re.compile(r"\b(earbuds?|headphones?|airpods|speaker|charger|power bank|smartwatch|watch|tablet|laptop|phone|"
                         r"iphone|samsung|apple|sony|bose|beats|jbl|anker|gaming|console|controller|camera|drone|tv)\b", re.I)


def _get(url, headers, timeout=25):
    from .connectors import _req
    return _req("GET", url, headers, None, timeout)


def _ebay_token(post=None):
    if EBAY_TOKEN["tok"] and time.time() < EBAY_TOKEN["exp"] - 60:
        return EBAY_TOKEN["tok"]
    cid, sec = config.secret("EBAY_CLIENT_ID"), config.secret("EBAY_CLIENT_SECRET")
    if not (cid and sec):
        return None
    import json
    import urllib.request
    from .connectors import _ctx
    if post is None:
        def post(url, data, headers):
            req = urllib.request.Request(url, data=data, method="POST", headers=headers)
            with urllib.request.urlopen(req, timeout=25, context=_ctx) as r:
                return json.loads(r.read())
    r = post("https://api.ebay.com/identity/v1/oauth2/token",
             urllib.parse.urlencode({"grant_type": "client_credentials",
                                     "scope": "https://api.ebay.com/oauth/api_scope"}).encode(),
             {"Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode(),
              "Content-Type": "application/x-www-form-urlencoded"})
    EBAY_TOKEN.update(tok=r["access_token"], exp=time.time() + int(r.get("expires_in", 7200)))
    return EBAY_TOKEN["tok"]


def ebay(query, limit=50, lo=None, hi=None, get=None, token=None):
    """New, fixed-price items located in the US. -> [{source, id, title, price, image, url, seller_pct, seller_score}]"""
    tok = token or _ebay_token()
    if not tok:
        return []
    filt = ["conditions:{NEW}", "itemLocationCountry:US", "buyingOptions:{FIXED_PRICE}", "priceCurrency:USD"]
    if lo or hi:
        filt.append(f"price:[{lo or ''}..{hi or ''}]")
    camp = config.secret("EBAY_CAMPAIGN_ID")
    h = {"Authorization": f"Bearer {tok}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"}
    if camp:
        h["X-EBAY-C-ENDUSERCTX"] = f"affiliateCampaignId={camp}"
    url = ("https://api.ebay.com/buy/browse/v1/item_summary/search?" +
           urllib.parse.urlencode({"q": query, "limit": min(200, limit), "filter": ",".join(filt)}))
    r = (get or _get)(url, h) or {}
    out = []
    for it in r.get("itemSummaries", []) or []:
        try:
            price = float((it.get("price") or {}).get("value") or 0)
        except (TypeError, ValueError):
            continue
        s = it.get("seller") or {}
        link = it.get("itemAffiliateWebUrl") or it.get("itemWebUrl")
        if not link or not price:
            continue
        if not it.get("itemAffiliateWebUrl"):
            from . import affiliate
            link = affiliate.tag_url(link)[0]
        out.append({"source": "eBay", "id": it.get("itemId"), "title": (it.get("title") or "").strip(), "price": price,
                    "image": ((it.get("image") or {}).get("imageUrl") or ""), "url": link,
                    "seller_pct": float(s.get("feedbackPercentage") or 0), "seller_score": int(s.get("feedbackScore") or 0),
                    "seller": s.get("username") or ""})
    return out


def amazon(query, limit=20):
    """Off until Amazon opens its product API to this Associates account (after 3 qualifying sales)."""
    if not (config.secret("AMAZON_CREATORS_CREDENTIAL_ID") and config.secret("AMAZON_CREATORS_CREDENTIAL_SECRET")):
        return []
    return []          # wired when the keys exist: the Creators API search goes here (same item shape as ebay())


def walmart(query, limit=20):
    """Off until Walmart Creator approves the account and its affiliate API key is set."""
    if not config.secret("WALMART_AFFILIATE_KEY"):
        return []
    return []


_PICK_SKIP = {"for", "the", "a", "an", "and", "of", "with", "set", "pack", "best", "top", "new", "under", "men", "women",
              "kids", "gift", "gifts", "amazon", "com", "dp"}


def amazon_picks(db, query, n=2, days=3):
    """Amazon products the owner added by link (approved, tagged with his Associates ID) that fit this list's
    product type and weren't posted in the last few days. No price or photo: Amazon only allows those from its API."""
    from . import commission_lane
    commission_lane.ensure(db)
    want = {w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if w not in _PICK_SKIP and len(w) > 2}
    if not want:
        return []
    posted = db.get_setting("_amazon_picks_posted") or {}
    out = []
    for r in db.q("SELECT title, url FROM commission_products WHERE platform='amazon_associates' AND status='approved' "
                  "ORDER BY ts DESC LIMIT 300"):
        r = dict(r)
        words = {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", (r["title"] or "").lower())}
        if not {w.rstrip("s") for w in want} & words or "tag=" not in (r["url"] or ""):
            continue
        if time.time() - float(posted.get(r["url"]) or 0) < days * 86400:
            continue
        out.append({"title": r["title"], "url": r["url"], "price": None, "image": "", "source": "Amazon"})
        if len(out) >= n:
            break
    return out


def status():
    return {"eBay": bool(config.secret("EBAY_CLIENT_ID") and config.secret("EBAY_CLIENT_SECRET")),
            "Amazon": bool(config.secret("AMAZON_CREATORS_CREDENTIAL_ID")), "Walmart": bool(config.secret("WALMART_AFFILIATE_KEY"))}


def quality(items):
    """Only items that pass every rule; reasons for the rest. -> (kept, dropped[(title, why)])"""
    from . import guardrails
    if not items:
        return [], []
    prices = sorted(i["price"] for i in items)
    median = prices[len(prices) // 2]
    kept, dropped = [], []
    for i in items:
        t = i["title"].lower()
        why = None
        if i.get("source") == "eBay" and (i["seller_pct"] < 98.5 or i["seller_score"] < 500):
            why = "seller record too short or not clean enough"
        elif ELECTRONICS.search(t) and (i["seller_pct"] < 99.0 or i["seller_score"] < 5000):
            why = "brand electronics only from very large, near-perfect sellers"
        elif any(f in t for f in FAKE):
            why = "counterfeit wording"
        elif i["price"] < median * 0.5:
            why = "far cheaper than the rest (possible fake)"
        elif not guardrails.check_product(i["title"], "", avenue="affiliate")[0]:
            why = "regulated or restricted product"
        elif not i.get("image"):
            why = "no photo"
        if why:
            dropped.append((i["title"][:80], why))
        else:
            kept.append(i)
    return kept, dropped


def find(query, n=10, lo=None, hi=None, sources=None):
    """The top n distinct items across every connected source, in the marketplace's own best-match order (it already
    weighs sales and relevance); the quality bar removes weak sellers and fakes first."""
    items = []
    for name, fn in (sources or {"eBay": lambda: ebay(query, 60, lo, hi), "Amazon": lambda: amazon(query),
                                 "Walmart": lambda: walmart(query)}).items():
        try:
            items += fn() or []
        except Exception as e:  # noqa: BLE001  (one source down never stops the list; the error is kept for the log)
            LAST_ERRORS[name] = f"{type(e).__name__}: {str(e)[:200]}"
            continue
        LAST_ERRORS.pop(name, None)
    kept, dropped = quality(items)
    seen, top = set(), []
    for i in kept:
        key = " ".join(re.findall(r"[a-z0-9]+", i["title"].lower())[:4])
        if key in seen:
            continue
        seen.add(key)
        top.append(i)
        if len(top) >= n:
            break
    return top, dropped
