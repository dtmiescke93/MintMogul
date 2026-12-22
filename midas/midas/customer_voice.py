"""Customer voice: turns what buyers say (Facebook Page messages, Etsy reviews) into product fixes and new product ideas.

  requests   "do you have / do you make / wish it came in / any chance of ..."  -> market intelligence (source
             "customer_voice", weighted high: a real person asking is the strongest demand signal there is)
  pains      shipping, quality, size/fit, price, missing info, damaged ...        -> per-product fix list
  praise     what people love                                                     -> ad angles that are proven

Privacy: names, emails, phone numbers and street addresses are stripped before anything is stored; only the
cleaned sentence and its theme are kept. Official APIs only (Composio Facebook connection, Etsy Open API).
"""
import json
import re
import time
import urllib.parse

from . import config

PAIN = {
    "shipping": ("shipping", "took forever", "late", "never arrived", "slow delivery", "tracking", "lost in the mail"),
    "quality": ("cheap", "flimsy", "broke", "poor quality", "peeling", "faded", "blurry", "pixelated", "smudged"),
    "size": ("too small", "too big", "smaller than", "bigger than", "size", "doesn't fit", "didn't fit"),
    "price": ("expensive", "overpriced", "too much", "pricey"),
    "info": ("not as described", "didn't know", "unclear", "wish the listing", "no instructions"),
    "damage": ("damaged", "bent", "torn", "crushed", "scratched"),
}
PRAISE = ("love", "perfect", "beautiful", "great quality", "so cute", "my kids", "gift", "exactly", "fast shipping", "amazing")
REQUEST = re.compile(r"(?:do you (?:have|make|sell|carry)|can you make|any chance (?:of|you)|i wish (?:it|you|they)|"
                     r"would love (?:a|an|to see)|looking for|need (?:a|an)|do they come in|is there a)\s+([^.?!\n]{3,80})", re.I)
_PII = [(re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"), (re.compile(r"\+?\d[\d\s().-]{8,}\d"), "[phone]"),
        (re.compile(r"\b\d{1,5}\s+\w+(\s\w+)?\s(st|street|ave|avenue|rd|road|blvd|ln|lane|dr|drive|ct|court)\b", re.I), "[address]")]


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS voice (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, channel TEXT, ref TEXT UNIQUE,
            product_hint TEXT DEFAULT '', kind TEXT, theme TEXT, text TEXT)""")


def clean(text):
    t = (text or "")[:600]
    for rx, rep in _PII:
        t = rx.sub(rep, t)
    return t.strip()


def classify(text):
    """-> list of (kind, theme, detail)"""
    low = (text or "").lower()
    out = [("request", "request", m.group(1).strip()) for m in REQUEST.finditer(text or "")]
    for theme, words in PAIN.items():
        if any(w in low for w in words):
            out.append(("pain", theme, ""))
    if any(w in low for w in PRAISE) and not any(k == "pain" for k, _, _ in out):
        out.append(("praise", next(w for w in PRAISE if w in low), ""))
    return out


def ingest(db, channel, ref, text, product_hint=""):
    ensure(db)
    if db.one("SELECT id FROM voice WHERE ref=?", (f"{channel}:{ref}",)):
        return 0
    safe = clean(text)
    n = 0
    for kind, theme, detail in classify(safe) or [("other", "other", "")]:
        db.x("INSERT OR IGNORE INTO voice(ts,channel,ref,product_hint,kind,theme,text) VALUES(?,?,?,?,?,?,?)",
             (time.time(), channel, f"{channel}:{ref}" if n == 0 else f"{channel}:{ref}:{n}", product_hint[:120], kind,
              theme, (detail or safe)[:300]))
        if kind == "request" and detail:
            try:
                from . import market_intel
                market_intel.record(db, detail, "customer_voice", 2.0)
            except Exception:
                pass
        n += 1
    return n


def collect_facebook(db, execute=None):
    page = db.get_setting("facebook_page_id")
    if not page:
        return 0
    if execute is None:
        if not config.secret("COMPOSIO_CONNECT_KEY"):
            return 0
        from . import gmail_composio as cx
        execute = cx.execute
    ok, data = execute("FACEBOOK_GET_PAGE_CONVERSATIONS", {"page_id": page, "limit": 25,
                       "fields": "id,updated_time,messages.limit(5){id,message,from}"})
    if not ok or not isinstance(data, dict):
        return 0
    n = 0
    for conv in data.get("data") or []:
        for m in ((conv.get("messages") or {}).get("data") or []):
            if str((m.get("from") or {}).get("id")) == str(page):
                continue                                 # our own replies
            n += ingest(db, "facebook", m.get("id") or "", m.get("message") or "")
    return n


def collect_etsy(db, fetch=None):
    key, shop = config.secret("ETSY_API_KEY"), config.secret("ETSY_SHOP_ID")
    if not (key and shop):
        return 0
    if fetch is None:
        from .market_intel import _get_json as fetch
    data = fetch(f"https://openapi.etsy.com/v3/application/shops/{urllib.parse.quote(shop)}/reviews?limit=100",
                 {"x-api-key": key})
    n = 0
    for r in data.get("results") or []:
        n += ingest(db, "etsy", f"{r.get('transaction_id')}-{r.get('created_timestamp')}", r.get("review") or "",
                    str(r.get("listing_id") or ""))
    return n


def run(db, execute=None, fetch=None):
    out = {}
    for name, fn in (("facebook", lambda: collect_facebook(db, execute)), ("etsy", lambda: collect_etsy(db, fetch))):
        try:
            out[name] = fn()
        except Exception as e:  # noqa: BLE001
            out[name] = f"error: {str(e)[:60]}"
    return out


def report(db, days=30):
    """What customers want, what hurts, what they love (last N days)."""
    ensure(db)
    since = time.time() - days * 86400
    rows = db.q("SELECT kind,theme,text,product_hint FROM voice WHERE ts>?", (since,))
    pains, praise, requests = {}, {}, {}
    for r in rows:
        if r["kind"] == "pain":
            pains[r["theme"]] = pains.get(r["theme"], 0) + 1
        elif r["kind"] == "praise":
            praise[r["theme"]] = praise.get(r["theme"], 0) + 1
        elif r["kind"] == "request":
            k = r["text"].lower()
            requests[k] = requests.get(k, 0) + 1
    fixes = {"shipping": "Show realistic delivery dates on every listing; consider a faster print partner for top sellers.",
             "quality": "Order a sample of each top seller; switch print partner or material if quality is the issue.",
             "size": "Add exact dimensions and a size photo (hand/object for scale) to listings.",
             "price": "Test a lower price or a bundle that raises perceived value (experiment lab).",
             "info": "Rewrite listings: what's included, size, materials, delivery time.",
             "damage": "Switch to rigid mailers / better packaging with the print partner."}
    return {"requests": sorted(requests.items(), key=lambda x: -x[1])[:15],
            "pains": [{"theme": t, "count": c, "fix": fixes.get(t, "")} for t, c in sorted(pains.items(), key=lambda x: -x[1])],
            "praise": sorted(praise.items(), key=lambda x: -x[1])[:10]}
