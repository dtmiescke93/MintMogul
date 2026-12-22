"""Polar.sh: MIDAS publishes its software tools by itself (owner 2026-12-09: "I want it to post digital products itself").

Gumroad and Payhip have no product-creation API; Polar does (and is the merchant of record, so it handles sales tax).
One tool = one Polar product:
    file upload (downloadable) -> "File downloads" benefit -> one-time product at the tool's price -> benefit attached
    -> checkout link (the public buy link, saved as the product's listing_url)
Every step is saved on the product (data["polar"]), so a run that stops halfway resumes where it left off and nothing
is ever created twice. Sales come back through the orders API (sync_sales), booked once each by order id.

Secrets: POLAR_ACCESS_TOKEN (an Organization Access Token with products, benefits, files, checkout_links, orders
scopes). POLAR_SANDBOX=1 uses the sandbox. Without a token nothing happens and the Gumroad/Payhip tasks stay.
"""
import base64
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

UA = {"User-Agent": "MIDAS/1.0 (Northvale Supply Co)"}


def base():
    return "https://sandbox-api.polar.sh/v1" if str(config.secret("POLAR_SANDBOX") or "") == "1" else "https://api.polar.sh/v1"


def configured():
    return bool(config.secret("POLAR_ACCESS_TOKEN"))


def _call(method, path, body=None, http=None):
    if http:
        return http(method, path, body)
    req = urllib.request.Request(base() + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={**UA, "Authorization": f"Bearer {config.secret('POLAR_ACCESS_TOKEN')}",
                                          "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Polar {method} {path}: {e.code} {e.read()[:300]!r}") from None


def _put_part(url, headers, data, put=None):
    if put:
        return put(url, headers, data)
    req = urllib.request.Request(url, data=data, method="PUT", headers={**(headers or {})})
    with urllib.request.urlopen(req, timeout=300) as r:
        return (r.headers.get("ETag") or "").strip('"')


def publish(db, product, file_path, http=None, put=None):
    """Create (or finish creating) the Polar product for one tool. -> {"url", "product_id"} or {"error"}."""
    d = json.loads(product.get("data") or "{}")
    st = d.setdefault("polar", {})
    lst = d.get("listing") or {}

    def save():
        db.update("products", product["id"], data=d)
    try:
        if not st.get("file_id"):
            raw = Path(file_path).read_bytes()
            sha = base64.b64encode(hashlib.sha256(raw).digest()).decode()
            f = _call("POST", "/files/", {"name": Path(file_path).name, "mime_type": "application/zip", "size": len(raw),
                                          "checksum_sha256_base64": sha, "service": "downloadable",
                                          "upload": {"parts": [{"number": 1, "chunk_start": 0, "chunk_end": len(raw),
                                                                "checksum_sha256_base64": sha}]}}, http)
            part = f["upload"]["parts"][0]
            etag = _put_part(part["url"], part.get("headers") or {}, raw, put)
            _call("POST", f"/files/{f['id']}/uploaded", {"id": f["upload"]["id"], "path": f["upload"]["path"],
                                                        "parts": [{"number": 1, "checksum_etag": etag,
                                                                   "checksum_sha256_base64": sha}]}, http)
            st["file_id"] = f["id"]
            save()
        if not st.get("benefit_id"):
            b = _call("POST", "/benefits/", {"type": "downloadables", "description": product["name"][:42].ljust(3, "."),
                                             "properties": {"files": [st["file_id"]]}}, http)
            st["benefit_id"] = b["id"]
            save()
        if not st.get("product_id"):
            p = _call("POST", "/products/", {"name": (lst.get("title") or product["name"])[:64],
                                             "description": lst.get("description") or product["name"],
                                             "visibility": "public",
                                             "prices": [{"amount_type": "fixed", "price_currency": "usd",
                                                         "price_amount": int(round(float(product["price"] or 0) * 100))}]}, http)
            st["product_id"] = p["id"]
            save()
        if not st.get("benefits_attached"):
            _call("POST", f"/products/{st['product_id']}/benefits", {"benefits": [st["benefit_id"]]}, http)
            st["benefits_attached"] = True
            save()
        if not st.get("url"):
            c = _call("POST", "/checkout-links/", {"payment_processor": "stripe", "products": [st["product_id"]],
                                                   "label": product["name"][:60]}, http)
            st["url"] = c["url"]
            d["shop_url"] = c["url"]
            d["polar_url"] = c["url"]
            db.update("products", product["id"], data=d, listing_url=c["url"], channel="polar", status="live")
            db.log("info", "digital", f"published '{product['name']}' on Polar: {c['url']}")
        return {"url": st["url"], "product_id": st["product_id"]}
    except Exception as e:  # noqa: BLE001
        save()
        db.log("warn", "digital", f"Polar publish stopped for '{product['name']}' (resumes next run): {e}")
        return {"error": str(e)}


def sync_sales(db, http=None, pages=5):
    """Paid Polar orders -> MIDAS ledger, once each, on the right tool (by Polar product id). -> number booked."""
    from . import sales_sync
    by_pid = {}
    for p in db.q("SELECT id, data FROM products WHERE avenue='software_tools'"):
        pid = (json.loads(p["data"] or "{}").get("polar") or {}).get("product_id")
        if pid:
            by_pid[pid] = p["id"]
    booked = 0
    for page in range(1, pages + 1):
        r = _call("GET", f"/orders/?page={page}&limit=100", None, http)
        items = r.get("items") or []
        for o in items:
            back = (o.get("refunded_amount") or 0) / 100
            if back or o.get("status") in ("refunded", "partially_refunded"):
                sales_sync.apply_refund(db, f"polar:polar-{o['id']}", back, "polar", (o.get("product") or {}).get("name") or "")
                continue
            if o.get("status") not in (None, "paid"):
                continue
            amount = (o.get("net_amount") if o.get("net_amount") is not None else o.get("amount") or 0) / 100
            title = (o.get("product") or {}).get("name") or ""
            res = sales_sync.record_sale(db, title, amount, 1, "polar", product_id=by_pid.get(o.get("product_id")),
                                         sale_id=f"polar-{o['id']}")
            booked += 0 if res.get("duplicate") or not res.get("ok") else 1
        if len(items) < 100:
            break
    return booked
