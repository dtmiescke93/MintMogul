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
    url = config.secret("N8N_WEBHOOK_URL")
    if not url or not _secret():
        return False
    now = time.time()
    _sent[:] = [t for t in _sent if now - t < 3600]
    if len(_sent) >= 200:
        return False
    _sent.append(now)
    body = json.dumps({"event": event, "ts": int(now), "data": data}, default=str).encode()

    def go():
        try:
            urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST", headers={
                "Content-Type": "application/json", "X-Midas-Signature": sign(body)}), timeout=15).read()
        except Exception:
            pass
    threading.Thread(target=go, daemon=True, name="midas-n8n").start()
    return True


PUBLIC_RE = r"^(mockup_[\w-]+\.(png|jpg)|cover_front\.(png|jpg)|pin_[\w-]+\.(png|jpg)|[\w-]+\.mp4)$"


def public_url(db, build_id, name):
    base = (config.secret("PUBLIC_URL") or "").rstrip("/")
    r = db.one("SELECT token FROM builds WHERE build_id=?", (build_id,))
    return f"{base}/pub/{r['token']}/{name}" if base and r and r["token"] else None


def handle(db, action, data, engine=None):
    from . import sales_sync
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
    return {"ok": False, "error": "unknown action"}


def _post_result(db, d):
    """Organic results teach the ad team which angles people respond to (counted at half weight vs paid)."""
    from . import adteam
    try:
        clicks, likes, views = (int(float(d.get(k, 0) or 0)) for k in ("clicks", "likes", "views"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "numbers expected"}
    st = adteam._state(db)
    ang = d.get("angle")
    if ang in adteam.ANGLES:
        a = st["angles"].setdefault(ang, {"impr": 0, "clicks": 0, "sales": 0, "spend": 0})
        a["impr"] += views * .5
        a["clicks"] += (clicks + likes * .2) * .5
        adteam._save(db, st)
    pid = d.get("product_id")
    if pid:
        p = db.one("SELECT data FROM products WHERE id=?", (int(pid),))
        if p:
            pd = json.loads(p["data"] or "{}")
            o = pd.setdefault("org_stats", {}).setdefault(str(d.get("platform") or "n8n")[:20], {"clicks": 0, "actions": 0})
            o["clicks"] = o.get("clicks", 0) + clicks
            o["actions"] = o.get("actions", 0) + 1
            db.update("products", int(pid), data=pd)
    return {"ok": True}


def next_posts(db, n=3):
    """The next social posts: the ad team's best compliant ads, reused as organic posts with public images."""
    from . import adteam
    st = adteam._state(db)
    posted = set(db.get_setting("_n8n_posted") or [])
    out = []
    pool = {(a["product_id"], a["angle"]): a for a in st.get("library", []) + st.get("ads", [])}
    for a in sorted(pool.values(), key=lambda a: -(a.get("sales_est", 0) * 10 + a.get("clicks", 0))):
        key = f"{a['product_id']}:{a['angle']}"
        if key in posted:
            continue
        name = a["image"].rsplit("/", 1)[-1].rsplit(".", 1)[0] + ".jpg"      # Instagram only accepts JPEG
        url = public_url(db, a["build_id"], name)
        if not url:
            continue
        out.append({"key": key, "product_id": a["product_id"], "angle": a["angle"], "image_url": url,
                    "caption": f"{a['headline']}\n\n{a['body']}\n\n{a['link']}", "link": a["link"]})
        posted.add(key)
        if len(out) >= n:
            break
    db.set_setting("_n8n_posted", sorted(posted)[-2000:])
    return out
