"""Who may be emailed. Every public form is double opt-in: nothing is added to a list until the person confirms from
their own inbox, so nobody can use our forms to email a stranger. STOP or Unsubscribe from anyone ends every list, for good
(subscribers, real-estate sellers and buyers), and is checked again at the moment of sending.
"""
import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.parse

DAILY = 50                    # confirmation emails a day, everyone together
AGAIN = 7 * 86400             # one confirmation per person, per list, a week
WHAT = {"subscriber": "our product emails", "buyer": "our off-market property deals", "seller": "a reply about your property"}
STOP_RE = re.compile(r"^\W*(?:please\s+)?(?:stop|unsubscribe|remove me|take me off|opt(?:\s|-)?out)\b", re.I)


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS optins (token TEXT PRIMARY KEY, kind TEXT, email TEXT, data TEXT, ts REAL, mailed REAL,
            confirmed REAL)""")
    db.x("CREATE TABLE IF NOT EXISTS suppressed (email TEXT PRIMARY KEY, ts REAL, why TEXT)")


def mail(to, subject, body, headers=None):
    """One plain email, exactly as written: SMTP if set up, else the owner's Gmail. -> (ok, detail)"""
    from . import config, gmail_composio
    host, user, pw, frm = (config.secret(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "FROM_EMAIL"))
    if host and user and pw and frm:
        import smtplib
        import ssl
        from email.message import EmailMessage
        m = EmailMessage()
        m["Subject"], m["From"], m["To"] = subject[:150], frm, to
        for k, v in (headers or {}).items():
            m[k] = v
        m.set_content(body)
        try:
            with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context(), timeout=30) as s:
                s.login(user, pw)
                s.send_message(m)
            return True, "sent"
        except Exception as e:  # noqa: BLE001
            return False, str(e)[:200]
    return gmail_composio.send(to, subject, body, verbatim=True)


def _base():
    from . import config
    return (config.secret("PUBLIC_URL") or config.secret("SITE_URL") or "").rstrip("/")


def _addr(email):
    m = re.search(r"[^\s<>\"']+@[^\s<>\"']+\.[A-Za-z]{2,}", str(email or ""))
    return m[0].lower() if m else ""


def suppressed(db, email):
    ensure(db)
    e = _addr(email)
    return bool(e) and (bool(db.one("SELECT 1 FROM suppressed WHERE email=?", (e,))) or e in set(db.get_setting("re_optout") or []))


def stop(db, email, why="asked to stop"):
    ensure(db)
    e = _addr(email)
    if not e:
        return False
    db.x("INSERT OR IGNORE INTO suppressed(email, ts, why) VALUES (?,?,?)", (e, time.time(), why[:80]))
    db.x("UPDATE subscribers SET unsubscribed=1 WHERE LOWER(email)=?", (e,))
    db.set_setting("re_optout", sorted(set(db.get_setting("re_optout") or []) | {e}))
    db.log("info", "consent", "someone opted out: removed from every list")
    return True


# ------------------------------------------------------------------ double opt-in
def ask(db, kind, email, data):
    """Someone typed this address into a form. Email it one confirmation link (if it may be emailed at all)."""
    from . import config
    ensure(db)
    e, now = _addr(email), time.time()
    if not e or suppressed(db, e):
        return False
    old = db.one("SELECT mailed, ts FROM optins WHERE email=? AND kind=? AND ts>? ORDER BY ts DESC", (e, kind, now - AGAIN))
    if old or not _base():
        return False
    if db.one("SELECT COUNT(*) c FROM optins WHERE mailed>?", (now - 86400,))["c"] >= DAILY:
        db.log("warn", "consent", "sign-up confirmations reached today's cap; the rest are ignored")
        return False
    tok = secrets.token_urlsafe(24)
    db.x("INSERT INTO optins(token, kind, email, data, ts, mailed) VALUES (?,?,?,?,?,?)", (tok, kind, e, json.dumps(data)[:4000], now, now))
    ok, why = mail(e, "Please confirm your email", f"Someone (hopefully you) asked for {WHAT[kind]} at this address.\n\nTo confirm, open:\n"
                   f"{_base()}/confirm?t={tok}\n\nIf it wasn't you, ignore this email and you won't hear from us again.\n\n"
                   f"{config.secret('BUSINESS_ADDRESS') or ''}")
    if not ok:
        db.x("UPDATE optins SET mailed=0 WHERE token=?", (tok,))
        db.log("warn", "consent", f"confirmation email not sent: {str(why)[:120]}")
    return ok


def confirm(db, token):
    """The person pressed Confirm: now they join."""
    ensure(db)
    r = db.one("SELECT * FROM optins WHERE token=? AND ts>?", (str(token or ""), time.time() - AGAIN))
    if not r:
        return False
    if r["confirmed"]:
        return True
    d, e = json.loads(r["data"] or "{}"), r["email"]
    db.x("UPDATE optins SET confirmed=? WHERE token=?", (time.time(), r["token"]))
    if r["kind"] == "subscriber":
        db.x("INSERT OR IGNORE INTO subscribers(ts,email,source,opted_in) VALUES(?,?,?,1)", (time.time(), e, str(d.get("source", ""))[:80]))
        try:
            from . import n8n
            n8n.emit("subscriber", n8n.subscriber_context(db, e, str(d.get("source", ""))[:80]))
        except Exception:  # noqa: BLE001
            pass
    elif r["kind"] == "buyer":
        from . import realestate
        realestate.add_buyer(db, d.get("name") or e, e, d.get("buys") or "any property", source="signup")
    elif r["kind"] == "seller":
        from . import re_global
        re_global.add_lead(db, d.get("country", ""), d.get("address", ""), d.get("price") or 0, e, "form", source="sell_page",
                           consent=True, lang=d.get("lang", ""))
    return True


# ------------------------------------------------------------------ unsubscribe link + STOP replies
def _sig(db, email):
    k = db.get_setting("_consent_key")
    if not k:
        k = secrets.token_hex(24)
        db.set_setting("_consent_key", k)
    return hmac.new(k.encode(), email.encode(), hashlib.sha256).hexdigest()[:32]


def unsubscribe_url(db, email):
    e = _addr(email)
    return f"{_base()}/unsubscribe?e={urllib.parse.quote(e)}&s={_sig(db, e)}" if _base() and e else ""


def unsubscribe(db, email, sig):
    e = _addr(email)
    return bool(e) and hmac.compare_digest(_sig(db, e), str(sig or "")) and stop(db, e, "unsubscribe link")


def read_stops(db, search=None):
    """Replies that say STOP / unsubscribe in the owner's Gmail (hourly). Only the person's own first words count, not
    our quoted email under them."""
    from . import gmail_composio
    from .fulfill import _replies
    ensure(db)
    if search is None and not gmail_composio.ready():
        return 0
    ok, res = (search or gmail_composio.execute)("GMAIL_FETCH_EMAILS", {
        "query": "in:inbox -from:me newer_than:7d (stop OR unsubscribe OR \"remove me\" OR \"take me off\")", "max_results": 100})
    n = 0
    for m in _replies(res) if ok else []:
        first = next((ln for ln in str(m["text"]).splitlines() if ln.strip() and not ln.lstrip().startswith(">")), "")
        if STOP_RE.search(first) and not suppressed(db, m["sender"]):
            n += bool(stop(db, m["sender"], "replied STOP"))
    return n


def page(title, text, action="", button=""):
    form = f'<form method="post" action="{action}"><button style="font:inherit;padding:12px 20px;border-radius:10px;border:0;background:#0f7b5f;color:#fff">{button}</button></form>' if button else ""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{title}</title>'
            f'<body style="font:17px/1.6 system-ui;max-width:34rem;margin:15vh auto;padding:0 20px"><h1 style="font-size:24px">{title}</h1><p>{text}</p>{form}')
