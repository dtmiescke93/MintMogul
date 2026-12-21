"""eBay Marketplace Account Deletion notifications (required before eBay switches on production API keys).

  GET  /ebay/account-deletion?challenge_code=X  -> {"challengeResponse": sha256(X + token + endpoint)}
  POST /ebay/account-deletion                   -> 200 immediately; any data we hold about that eBay user is erased

Settings (GitHub secrets / env):
  EBAY_VERIFICATION_TOKEN  32-80 characters (letters, digits, _ and -), the same value typed into eBay's form
  EBAY_DELETION_ENDPOINT   optional; defaults to PUBLIC_URL + /ebay/account-deletion (must match eBay's form exactly)

The software stores no eBay buyer details today; erasure covers anything a future feature keeps under that user.
Only a one-way hash of the user id is logged, as proof the request was handled.
"""
import hashlib
import re
import json
import time

from . import config

PATH = "/ebay/account-deletion"


def endpoint():
    explicit = config.secret("EBAY_DELETION_ENDPOINT")
    if explicit:
        return explicit.strip()
    base = (config.secret("PUBLIC_URL") or "").strip().rstrip("/")
    return base + PATH if base else ""


def challenge(code):
    token = (config.secret("EBAY_VERIFICATION_TOKEN") or "").strip()
    ep = endpoint()
    if not (code and token and ep):
        return None
    return hashlib.sha256((str(code) + token + ep).encode("utf-8")).hexdigest()


def handle(db, body):
    """Erase what we hold about the user in the notification. Never raises (eBay retries on non-2xx)."""
    try:
        data = ((body or {}).get("notification") or {}).get("data") or {}
        ids = [str(data.get(k)) for k in ("userId", "username", "eiasToken") if data.get(k)]
        if not [i for i in ids if len(i) >= 3]:
            return {"erased": 0}
        erased = 0
        ids = [i for i in ids if len(i) >= 3]                  # exact user only: never a pattern or a fragment
        for tbl, col in (("voice", "ref"), ("ebay_users", "user_id"), ("ebay_orders", "buyer_user_id")):
            try:
                for r in db.q(f"SELECT rowid AS rid, {col} AS v FROM {tbl} WHERE {col} IS NOT NULL"):
                    if any(i == str(r["v"]) or i in re.split(r"[:/|\s]", str(r["v"])) for i in ids):
                        db.x(f"DELETE FROM {tbl} WHERE rowid=?", (r["rid"],))
                        erased += 1
            except Exception:
                continue
        log = db.get_setting("ebay_deletions") or []
        log.append({"ts": int(time.time()), "user": hashlib.sha256(ids[0].encode()).hexdigest()[:16], "erased": erased})
        db.set_setting("ebay_deletions", log[-500:])
        return {"erased": erased}
    except Exception:
        return {"erased": 0}


def setup_help():
    return {"endpoint": endpoint() or "set PUBLIC_URL first (the live app address)",
            "token_set": bool(config.secret("EBAY_VERIFICATION_TOKEN")),
            "paste_into_ebay": "Application Keys -> Notifications -> Marketplace Account Deletion: the endpoint above + "
                               "the same verification token, then Save (eBay sends a test challenge)."}
