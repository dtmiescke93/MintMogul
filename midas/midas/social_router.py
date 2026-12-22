"""Two brands, two sets of social accounts, no overlap.

Account A posts through Composio (logins live in Composio). Account B posts through the owner's own n8n
(logins live in n8n). MIDAS only decides WHICH brand a product belongs to, by niche, and hands the post to
that brand's route. Neither route gets any access into MIDAS: Composio is called out to, n8n receives a
signed event (N8N_SHARED_SECRET).

Rule that keeps both accounts safe: a product is only ever posted by ONE brand. Identical posts across
accounts look like spam to Facebook / Instagram / Pinterest and can get both flagged.

Settings (owner can change any time):
  social_routes = {"A": {"via": "composio", "label": "Northvale Supply Co.", "niches": [...]},
                   "B": {"via": "n8n", "label": "...", "niches": [...]}}
A product whose niche matches no list goes to A (the default brand).
"""
import json
import time

DEFAULT_ROUTES = {
    "A": {"via": "composio", "label": "Northvale Supply Co.",
          "niches": ["kids", "coloring", "books", "printable", "stickers", "activity", "education"]},
    "B": {"via": "n8n", "label": "Brand B", "niches": []},     # empty until the owner sets up account B in n8n
}


def routes(db):
    r = db.get_setting("social_routes")
    return r if isinstance(r, dict) and r else DEFAULT_ROUTES


def set_routes(db, a_niches=None, b_niches=None, a_label=None, b_label=None):
    r = json.loads(json.dumps(routes(db)))
    for key, niches, label in (("A", a_niches, a_label), ("B", b_niches, b_label)):
        r.setdefault(key, dict(DEFAULT_ROUTES[key]))
        if niches is not None:
            r[key]["niches"] = [n.strip().lower() for n in (niches if isinstance(niches, list) else str(niches).split(","))
                                if n.strip()]
        if label:
            r[key]["label"] = str(label)[:60]
    overlap = set(r["A"].get("niches", [])) & set(r["B"].get("niches", []))
    if overlap:                                        # a niche can belong to one brand only
        raise ValueError(f"niche in both brands: {sorted(overlap)}")
    db.set_setting("social_routes", r)
    return r


def _text(product):
    d = product.get("data")
    if isinstance(d, str):
        try:
            d = json.loads(d or "{}")
        except ValueError:
            d = {}
    return " ".join(str(x) for x in (product.get("niche"), product.get("avenue"), product.get("name"), product.get("title"),
                                      (d or {}).get("niche"), (d or {}).get("line"))).lower()


def account_for(db, product):
    """Which brand owns this product. Once posted, a product stays with that brand forever."""
    pid = product.get("id")
    owned = (db.get_setting("social_owner") or {}).get(str(pid)) if pid is not None else None
    if owned:
        return owned
    text = _text(product)
    r = routes(db)
    b = r.get("B") or {}
    if b.get("niches") and any(n in text for n in b["niches"]):
        return "B"
    return "A"


def claim(db, product_id, account):
    """Record which brand posted the product; refuse if the other brand already did (no duplicates)."""
    owners = db.get_setting("social_owner") or {}
    cur = owners.get(str(product_id))
    if cur and cur != account:
        return False
    owners[str(product_id)] = account
    if len(owners) > 20000:                            # keep the newest only
        owners = dict(list(owners.items())[-20000:])
    db.set_setting("social_owner", owners)
    return True


def send_to_n8n(db, account, channel, product, payload):
    """Account B: hand the post to n8n, which posts with its own stored logins."""
    from . import n8n
    ok = n8n.emit("social_post", {"account": account, "brand": routes(db).get(account, {}).get("label", account),
                                  "channel": channel, "product_id": product.get("id"), "title": product.get("name") or product.get("title"),
                                  "ts": time.time(), **payload})
    if not ok:
        raise RuntimeError("n8n not set up (N8N_WEBHOOK_URL / N8N_SHARED_SECRET) for brand " + account)
    return f"sent to n8n ({routes(db).get(account, {}).get('label', account)})"
