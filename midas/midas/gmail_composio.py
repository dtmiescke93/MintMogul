"""Send email through the owner's Gmail via Composio (OAuth "Allow" instead of an SMTP app password).

Used only when the SMTP_* keys aren't set. Needs COMPOSIO_API_KEY, plus COMPOSIO_USER_ID (the Composio user the
Gmail connection belongs to) or COMPOSIO_GMAIL_ACCOUNT_ID (that connection's id). Plain text only; attachments
stay with SMTP, so callers get attached=False and can tell the owner.
"""
import json
import urllib.request

from . import config

URL = "https://backend.composio.dev/api/v3/tools/execute/GMAIL_SEND_EMAIL"


def ready():
    return bool(config.secret("COMPOSIO_API_KEY") and
                (config.secret("COMPOSIO_USER_ID") or config.secret("COMPOSIO_GMAIL_ACCOUNT_ID")))


def send(to, subject, body, opener=None):
    """Returns (ok, detail). opener is for tests."""
    if not ready():
        return False, "Gmail via Composio not set up (COMPOSIO_API_KEY + COMPOSIO_USER_ID)"
    req_body = {"arguments": {"recipient_email": to, "subject": subject[:150], "body": body, "include_signature": True},
                "version": config.secret("COMPOSIO_TOOL_VERSION") or "latest"}
    if config.secret("COMPOSIO_GMAIL_ACCOUNT_ID"):
        req_body["connected_account_id"] = config.secret("COMPOSIO_GMAIL_ACCOUNT_ID")
    if config.secret("COMPOSIO_USER_ID"):
        req_body["user_id"] = config.secret("COMPOSIO_USER_ID")
    req = urllib.request.Request(URL, json.dumps(req_body).encode(),
                                 {"x-api-key": config.secret("COMPOSIO_API_KEY"), "Content-Type": "application/json"},
                                 method="POST")
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r:  # noqa: S310
            d = json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return False, f"Composio Gmail error: {str(e)[:200]}"
    ok = bool(d.get("successful", d.get("success", False)))
    return ok, "sent via Gmail (Composio)" if ok else str(d.get("error") or d)[:200]
