"""Publishes organic content where an API is connected; everything else waits in the
content queue (Organic tab) as a ready-to-post draft with one-tap copy.

Wired:  Pinterest pins (PINTEREST_TOKEN + PINTEREST_BOARD_ID), mirrored to Facebook Page / X / TikTok (social_composio.py)
        SEO articles to WordPress (WORDPRESS_URL/USER/APP_PASSWORD) or a Shopify blog (SHOPIFY_* + SHOPIFY_BLOG_ID)
        Email to your opted-in subscribers over SMTP (SMTP_* + FROM_EMAIL + BUSINESS_ADDRESS)
Never auto-posted: community posts (every community has its own rules; you post those yourself).
"""
import base64
import json
import ssl
import time
import urllib.request

from . import config, guardrails

_ctx = ssl.create_default_context()


def _req(method, url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=30, context=_ctx) as r:
        return json.loads(r.read().decode() or "{}")


def _product_link(db, pid):
    p = db.one("SELECT listing_url FROM products WHERE id=?", (pid,))
    return (p or {}).get("listing_url") or ""


def pinterest(db, c):
    from . import social_router
    prod = db.one("SELECT * FROM products WHERE id=?", (c["product_id"],)) or {"id": c["product_id"], "title": c["title"]}
    acct = social_router.account_for(db, dict(prod))
    if not social_router.claim(db, c["product_id"], acct):
        return None                                      # already posted by the other brand: never duplicate
    if acct != "A":                                      # brand B posts through its own n8n logins
        return social_router.send_to_n8n(db, acct, "pinterest", dict(prod),
                                         {"text": c["body"][:500], "link": _product_link(db, c["product_id"])})
    tok, board = config.secret("PINTEREST_TOKEN"), config.secret("PINTEREST_BOARD_ID")
    from . import gmail_composio as cx
    via_composio = not tok and bool(config.secret("COMPOSIO_CONNECT_KEY"))
    if via_composio and not board:          # Pinterest approved through Composio: use the owner's first board
        board = db.get_setting("pinterest_board_id")
        if not board:
            ok, data = cx.execute("PINTEREST_LIST_BOARDS", {"page_size": 25})
            items = ((data.get("items") or data.get("boards") or []) if ok and isinstance(data, dict) else [])
            board = str(items[0].get("id")) if items else None
            if board:
                db.set_setting("pinterest_board_id", board)
    if not ((tok or via_composio) and board):
        return None
    cr = db.one("SELECT image_url FROM creatives WHERE product_id=? AND status IN ('winner','live') ORDER BY status='winner' DESC LIMIT 1",
                (c["product_id"],))
    body = {"board_id": board, "title": c["title"][:100], "description": c["body"][:500],
            "media_source": {"source_type": "image_url", "url": (cr or {}).get("image_url", "")}}
    prod = db.one("SELECT data FROM products WHERE id=?", (c["product_id"],))
    try:                       # real pin images made by the product multiplier (rotate through them)
        pins = (json.loads((prod or {}).get("data") or "{}").get("listing", {}).get("files") or {}).get("pins") or []
        if pins:
            import base64
            n = db.one("SELECT COUNT(*) c FROM content WHERE product_id=? AND channel='pinterest'", (c["product_id"],))["c"]
            data = base64.b64encode(open(pins[n % len(pins)], "rb").read()).decode()
            body["media_source"] = {"source_type": "image_base64", "content_type": "image/png", "data": data}
    except Exception:
        pass
    link = _product_link(db, c["product_id"])
    if link.startswith("http"):
        body["link"] = link
    if via_composio:
        ok, r = cx.execute("PINTEREST_CREATE_PIN", body)
        if not ok:
            raise RuntimeError(f"pinterest via composio: {r}")
        r = r if isinstance(r, dict) else {}
    else:
        r = _req("POST", "https://api.pinterest.com/v5/pins", {"Authorization": f"Bearer {tok}"}, body)
    return f"https://www.pinterest.com/pin/{r.get('id')}/" if r.get("id") else "posted"


def seo_article(db, c):
    url, user, pw = config.secret("WORDPRESS_URL"), config.secret("WORDPRESS_USER"), config.secret("WORDPRESS_APP_PASSWORD")
    if url and user and pw:
        auth = base64.b64encode(f"{user}:{pw}".encode()).decode()
        r = _req("POST", url.rstrip("/") + "/wp-json/wp/v2/posts", {"Authorization": f"Basic {auth}"},
                 {"title": c["title"], "content": c["body"].replace("\n", "<br>"), "status": "publish"})
        return r.get("link", "posted")
    store, tok, blog = config.secret("SHOPIFY_STORE"), config.secret("SHOPIFY_TOKEN"), config.secret("SHOPIFY_BLOG_ID")
    if store and tok and blog:
        q = """mutation($a: ArticleCreateInput!){ articleCreate(article:$a){ article{ id handle } userErrors{ message } } }"""
        r = _req("POST", f"https://{store.replace('https://', '').rstrip('/')}/admin/api/2025-01/graphql.json",
                 {"X-Shopify-Access-Token": tok},
                 {"query": q, "variables": {"a": {"blogId": blog, "title": c["title"], "body": c["body"].replace("\n", "<br>"),
                                                 "isPublished": True, "author": {"name": "Team"}}}})
        art = ((r.get("data") or {}).get("articleCreate") or {}).get("article") or {}
        return f"/blogs/{art.get('handle', '')}" if art else None
    return None


def email(db, c):
    addr = config.secret("BUSINESS_ADDRESS")
    subs = db.q("SELECT email FROM subscribers WHERE opted_in=1 AND unsubscribed=0 LIMIT 2000")
    if not subs:
        return None
    body = (c["body"] or "").replace("[business address]", addr or "").replace("[unsubscribe link]", "reply STOP")
    from . import affiliate, consent
    body = affiliate.untag_amazon(body)        # Amazon affiliate links are never allowed in email
    ok, why = guardrails.check_outreach("list", True, True, bool(addr))      # the footer below always has both
    if not ok:
        raise RuntimeError(why)
    db.x("CREATE TABLE IF NOT EXISTS email_sent (content_id INTEGER, email TEXT, ts REAL, PRIMARY KEY(content_id, email))")
    had = {r["email"] for r in db.q("SELECT email FROM email_sent WHERE content_id=?", (c["id"],))}
    sent = failed = 0
    for s in subs:
        if sent >= 200:                        # Gmail's daily sending limits are low; keep list sends small
            break
        to = s["email"]
        if to in had or consent.suppressed(db, to):
            continue
        url = consent.unsubscribe_url(db, to)
        foot = f"\n\n--\n{addr}\nUnsubscribe: {url + ' or ' if url else ''}reply STOP"     # added here, so no rewrite can lose it
        ok, _ = consent.mail(to, c["title"][:120], body + foot, {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"} if url else None)
        if ok:
            sent += 1
            db.x("INSERT OR IGNORE INTO email_sent(content_id, email, ts) VALUES (?,?,?)", (c["id"], to, time.time()))
        else:
            failed += 1
    return f"sent to {sent} subscribers" + (f", {failed} not sent" if failed else "") if sent or had else None


HANDLERS = {"pinterest": pinterest, "seo": seo_article, "email": email}


def publish(db, content_id):
    c = db.one("SELECT * FROM content WHERE id=?", (content_id,))
    if not c or c["channel"] not in HANDLERS:
        return False
    try:                                   # humanizer gate: every post / pin / email body reads like a person wrote it
        from . import voice
        hb = voice.public(c.get("body") or "", f"{c['channel']} post", keep="Keep [business address] and [unsubscribe link] placeholders exactly.")
        from . import affiliate                 # Amazon / eBay product links earn their commission, with disclosure
        hb, _ = affiliate.tag_text(hb)
        if hb and hb != c.get("body"):
            db.update("content", content_id, body=hb)
            c = dict(c, body=hb)
    except Exception:
        pass
    try:
        url = HANDLERS[c["channel"]](db, c)
        if c["channel"] == "pinterest":            # mirror product posts to Facebook / X / TikTok (each OFF until turned on)
            from . import social_composio
            extra = social_composio.cross_post(db, dict(c), _product_link(db, c["product_id"]))
            url = url or (next(iter(extra.values())) if extra else None)
        if url:
            db.update("content", content_id, status="posted", url=str(url)[:300])
            return True
        return False   # not connected: stays 'ready' for the owner
    except Exception as e:
        db.update("content", content_id, status="failed", note=str(e)[:300])
        db.log("warn", "publisher", f"{c['channel']} publish failed: {e}")
        return False
