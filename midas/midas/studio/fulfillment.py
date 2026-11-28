"""Print-on-demand fulfillment for physical books sold outside Amazon.

Amazon orders are printed and shipped by Amazon KDP itself. For every other channel (your Shopify store,
direct sales, Etsy physical listings...) MIDAS sends paid orders to the **Lulu Print API**:
  - no setup or API fees; you pay Lulu per printed book only after a customer has paid you
  - 8.5 x 11 B&W paperback coloring books start around $4.28 to print (plus shipping)
  - sandbox mode for safe testing (LULU_SANDBOX=1, test orders are never printed or charged)
Lulu fetches the PDFs from a public URL, so builds are exposed read-only at
  {PUBLIC_BASE_URL}/pub/<build_token>/interior.pdf  (unguessable token, no other files reachable)
Alternative with zero code: install the "Lulu Direct" Shopify app and upload the same PDFs there.
"""
import base64
import json
import secrets
import ssl
import time
import urllib.request

from .. import config

_ctx = ssl.create_default_context()


def base():
    return "https://api.sandbox.lulu.com" if str(config.secret("LULU_SANDBOX", "1")) not in ("0", "false", "False") \
        else "https://api.lulu.com"


def configured():
    return bool(config.secret("LULU_CLIENT_KEY") and config.secret("LULU_CLIENT_SECRET") and config.secret("PUBLIC_BASE_URL"))


_tok = {"v": None, "exp": 0}


def token():
    if _tok["v"] and _tok["exp"] > time.time() + 60:
        return _tok["v"]
    auth = base64.b64encode(f"{config.secret('LULU_CLIENT_KEY')}:{config.secret('LULU_CLIENT_SECRET')}".encode()).decode()
    req = urllib.request.Request(f"{base()}/auth/realms/glasstree/protocol/openid-connect/token",
                                 data=b"grant_type=client_credentials", method="POST",
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30, context=_ctx) as r:
        d = json.loads(r.read())
    _tok.update(v=d["access_token"], exp=time.time() + int(d.get("expires_in", 3600)))
    return _tok["v"]


def _api(method, path, body=None):
    req = urllib.request.Request(f"{base()}{path}", data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60, context=_ctx) as r:
        return json.loads(r.read().decode() or "{}")


def public_url(build_token, filename):
    return f"{config.secret('PUBLIC_BASE_URL').rstrip('/')}/pub/{build_token}/{filename}"


def quote(build, address, shipping="MAIL", qty=1):
    """Cost to print + ship one order (call before accepting a price)."""
    body = {"line_items": [{"page_count": build["pages"], "pod_package_id": build["listing"]["lulu"]["pod_package_id"],
                            "quantity": qty}],
            "shipping_address": {k: address.get(k) for k in ("city", "country_code", "postcode", "state_code", "street1")},
            "shipping_option": shipping}
    return _api("POST", "/print-job-cost-calculations/", body)


def create_print_job(build, order_ref, address, email, shipping="MAIL", qty=1):
    body = {"external_id": str(order_ref)[:100], "contact_email": email, "shipping_level": shipping,
            "shipping_address": {k: address.get(k) for k in ("name", "street1", "street2", "city", "state_code", "country_code",
                                                              "postcode", "phone_number") if address.get(k)},
            "line_items": [{"external_id": f"{order_ref}-1", "title": build["title"][:255], "quantity": qty,
                            "printable_normalization": {
                                "pod_package_id": build["listing"]["lulu"]["pod_package_id"],
                                "cover": {"source_url": public_url(build["token"], "cover_lulu.pdf")},
                                "interior": {"source_url": public_url(build["token"], "interior.pdf")}}}]}
    return _api("POST", "/print-jobs/", body)


def job_status(job_id):
    return _api("GET", f"/print-jobs/{job_id}/")


def new_token():
    return secrets.token_urlsafe(16)
