"""MIDAS <-> n8n bridge (n8n Community Edition: free when self-hosted for your own business).

n8n has ready-made nodes for apps MIDAS has no direct key for (Gmail, Google Sheets, Facebook/Instagram Graph,
Pinterest, YouTube, Buffer...). The bridge lets each side do what it's best at:

  MIDAS -> n8n   emit(event, data): POSTs JSON to N8N_WEBHOOK_URL, signed with HMAC-SHA256 (X-Midas-Signature).
                 Events: sale, book_ready, task, ad_brief, post_ready (a social post with a public image link).
  n8n -> MIDAS   POST /hook/<action> with the same signature (no dashboard password needed, nothing else accepted):
                 sale          a sale n8n saw (e.g. an Etsy / TPT / Payhip "you made a sale" email) -> real ledger
                 post_result   likes/clicks of a post n8n published -> organic learning + ad-team angle learning
                 content       n8n asks for the next posts to publish (images as public links)
Ready-to-import workflows live in n8n/workflows/ (see n8n/README.md).
"""
import hashlib
import hmac
import json
import threading
import time
import urllib.request

from . import config

_sent = []


def _secret():
    return config.secret("N8N_SHARED_SECRET") or ""


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(_secret().encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, header: str) -> bool:
    if not _secret() or not header:
        return False
    return hmac.compare_digest(sign(body), str(header).strip())


def emit(event, data):
    urls = [u.strip() for u in (config.secret("N8N_WEBHOOK_URL") or "").split(",") if u.strip()]   # one or more workflows
    if not urls or not _secret():
        return False
    now = time.time()
    _sent[:] = [t for t in _sent if now - t < 3600]
    if len(_sent) >= 200:
        return False
    _sent.append(now)
    body = json.dumps({"event": event, "ts": int(now), "data": data}, default=str).encode()

    def go():
        for url in urls:
            try:
                urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST", headers={
                    "Content-Type": "application/json", "X-Midas-Signature": sign(body)}), timeout=15).read()
            except Exception:
                pass
    threading.Thread(target=go, daemon=True, name="midas-n8n").start()
    return True


PUBLIC_RE = r"^(mockup_[\w-]+\.(png|jpg)|cover_front\.(png|jpg)|pin_[\w-]+\.(png|jpg)|preview_(cover|[1-3])\.jpg|[\w-]+\.mp4)$"


def public_url(db, build_id, name):
    base = (config.secret("PUBLIC_URL") or "").rstrip("/")
    r = db.one("SELECT token FROM builds WHERE build_id=?", (build_id,))
    return f"{base}/pub/{r['token']}/{name}" if base and r and r["token"] else None


def handle(db, action, data, engine=None):
    from . import sales_sync
    if action == "trend_seed":                          # trends Goldloop starts itself (from the daily scan)
        seeds = [{k: str(x.get(k, ""))[:200] for k in ("name", "format", "hashtag", "channel")}
                 for x in (data.get("seeds") or [])[:5] if isinstance(x, dict) and x.get("name")]
        old = db.get_setting("trend_seeds") or []
        db.set_setting("trend_seeds", (old + seeds)[-20:])
        return {"ok": True, "saved": len(seeds)}
    if action == "channel_stats":                       # subscribers/followers/views from n8n or other platforms
        from . import channels
        channels.record_stats(db, data.get("stats") or [])
        return {"ok": True, "progress": channels.progress(db)}
    if action in ("channel_videos", "channel_uploaded", "channel_decide"):
        from . import channels
        if action == "channel_videos":                      # n8n workflow 4: what to upload next
            return {"ok": True, "videos": channels.next_uploads(db, int(data.get("n", 2) or 2))}
        if action == "channel_uploaded":
            channels.mark_uploaded(db, str(data.get("id", "")), str(data.get("url", ""))[:300])
            return {"ok": True}
        return {"ok": True, "item": channels.decide(db, str(data.get("id", "")), bool(data.get("approve")))}
    if action == "re_reply":                            # replies to deal emails, forwarded by n8n
        from . import realestate
        return realestate.reply(db, str(data.get("deal_id", "")), text=str(data.get("text", ""))[:4000],
                                party=str(data.get("party") or "seller"), buyer=str(data.get("from", ""))[:120],
                                amount=float(data.get("amount") or 0))
    if action == "sale":
        if not data.get("sale_id"):
            return {"ok": False, "error": "sale_id required (so the same email is never counted twice)"}
        return sales_sync.record_sale(db, data.get("title"), data.get("amount", 0), data.get("qty", 1),
                                      str(data.get("channel") or "n8n")[:20], data.get("product_id"),
                                      sale_id=str(data["sale_id"])[:80], note="via n8n")
    if action == "post_result":
        return _post_result(db, data)
    if action == "content":
        return {"posts": next_posts(db, int(data.get("n", 3)))}
    if action == "video":                        # approved channel videos (each handed out once)
        from . import channels
        n = int(data.get("n", 1) or 1)
        return {"videos": next_videos(db, n) + channels.next_uploads(db, n, claim=True)}
    if action == "demand":
        return demand_signals(db, data.get("terms") or [], str(data.get("source") or "n8n")[:30])
    if action == "backup":
        return backup(db)
    if action == "status":                       # for Claude via n8n's MCP server: how is everything doing?
        return status_brief(db)
    return {"ok": False, "error": "unknown action"}


def _post_result(db, d):
    """Organic results: per-product clicks and the amplifier's best posting hours."""
    try:
        clicks, likes, views = (int(float(d.get(k, 0) or 0)) for k in ("clicks", "likes", "views"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "numbers expected"}
    pid = d.get("product_id")
    if pid:
        p = db.one("SELECT data FROM products WHERE id=?", (int(pid),))
        if p:
            pd = json.loads(p["data"] or "{}")
            o = pd.setdefault("org_stats", {}).setdefault(str(d.get("platform") or "n8n")[:20], {"clicks": 0, "actions": 0})
            o["clicks"] = o.get("clicks", 0) + clicks
            o["actions"] = o.get("actions", 0) + 1
            db.update("products", int(pid), data=pd)
    try:                                         # teaches the amplifier the best posting hours per platform
        from . import amplifier
        amplifier.record_result(db, str(d.get("platform") or "pinterest")[:20], float(d.get("posted_at") or time.time()),
                                clicks + likes / 5)
    except Exception:
        pass
    return {"ok": True}


def next_posts(db, n=3):
    """The next social posts (the book ad team that filled this was removed; the amplifier posts on its own)."""
    return []


def subscriber_context(db, email, source):
    """What the welcome emails need."""
    return {"email": email, "source": source}


def next_videos(db, n=1):
    """Book ad shorts were removed with the books; channel videos come from channels.next_uploads."""
    return []


def demand_signals(db, terms, source):
    """Demand the scout or n8n found -> new product ideas for ANY product line, through the same guardrails.
    Items: {"term", "count"} (digital line) or {"title", "avenue", "count", "why"} for any other line."""
    from . import avenues, guardrails
    made = []
    for t in terms[:20]:
        if not isinstance(t, dict):
            continue
        term = " ".join(str(t.get("term") or t.get("title") or "").split())[:60].strip()
        count = int(t.get("count", 1) or 1) if str(t.get("count", 1)).isdigit() else 1
        avenue = t.get("avenue") if t.get("avenue") in avenues.AVENUES else "digital_products"
        if len(term) < 3:
            continue
        if avenue == "digital_products" and not t.get("title"):
            title = f"{term[:40].title()} Printable Planner"
        else:
            title = " ".join(str(t.get("title") or term).split())[:90]
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (title,)) or \
           db.one("SELECT id FROM products WHERE lower(name)=lower(?)", (title,)):
            continue
        ok, why = guardrails.check_product(title, term, str(t.get("why", "")), avenue=avenue)
        if not ok:
            continue
        price = avenues.AVENUES[avenue].get("price", 9.99)
        price = price[0] if isinstance(price, (list, tuple)) else price
        db.insert("opportunities", title=title, avenue=avenue, niche=term.lower()[:60], source=source,
                  score=round(min(.85, .45 + .05 * count), 2), est_price=float(price or 9.99), status="queued",
                  reason=(str(t.get("why")) or f"{count} signals in {source}")[:300],
                  data={"signal": source, "mentions": count})
        made.append(title)
    if made:
        db.log("info", "n8n", f"{len(made)} new ideas from {source}: " + ", ".join(made)[:300])
    return {"ok": True, "ideas": made}


def backup(db):
    """Consistent snapshot of the whole MIDAS database (gzip + base64) for n8n to store in your Google Drive."""
    import base64
    import gzip
    import sqlite3
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        dst = sqlite3.connect(str(Path(d) / "b.db"))
        with db.lock:
            db.conn.backup(dst)
        dst.close()
        raw = gzip.compress((Path(d) / "b.db").read_bytes())
    if len(raw) > 40_000_000:
        return {"ok": False, "error": "database too large to send in one piece"}
    return {"ok": True, "filename": time.strftime("midas-backup-%Y-%m-%d.db.gz"), "bytes": len(raw),
            "b64": base64.b64encode(raw).decode()}


def status_brief(db):
    """Short, owner-only status for chat (Claude via the n8n MCP server)."""
    tasks = [t["title"] for t in (db.get_setting("_human_tasks") or []) if not t.get("done")][-5:]
    return {"subscribers": db.one("SELECT COUNT(*) n FROM subscribers")["n"],
            "queued_ideas": db.one("SELECT COUNT(*) n FROM opportunities WHERE status='queued'")["n"], "your_tasks": tasks,
            "next": _next(db)}


def _next(db):
    """The loop feeder's plan (what sells -> what to make, say and study next)."""
    try:
        n = db.get_setting("goldloop_next") or {}
        n = json.loads(n) if isinstance(n, str) else n
        return {k: n.get(k) for k in ("themes", "angles", "hunt", "avenues")} if n else {}
    except Exception:
        return {}
