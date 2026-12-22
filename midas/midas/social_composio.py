"""Cross-posting to Facebook Page, Instagram, X and TikTok through the owner's Composio connections (brand A only).

OFF until the owner turns each one on (setting social_live_<platform> = true, or the agent tool `social_go`).
While off, nothing is posted: a ready-to-post draft is recorded in social_drafts so the owner can see what WOULD go out.

Media is never uploaded from disk: each platform pulls the product's public image/video link (/pub/<token>/<file>),
so PUBLIC_URL must be set to the live app address for photo and video posts.

Platform notes
  facebook  Pages only (never a personal profile). Photo post with caption, or a text+link post when no image.
  instagram Business/Creator account linked to the Page. Image posts only (JPEG link), two steps: container, publish.
            Links in captions aren't clickable on Instagram, so the caption says "link in bio" instead.
  x         Text + link post (X counts every link as 23 characters).
  tiktok    Video only, pulled from a public link. Until TikTok audits the app, posts can only be SELF_ONLY
            (private on the account); the owner flips them public in the TikTok app.
"""
import json
import time
from pathlib import Path

from . import config

PLATFORMS = ("facebook", "instagram", "x", "tiktok", "pinterest")
# Owner chose a Top 10 list every 2 hours (Dec 6, 2026): Facebook / Instagram 12 a day, Pinterest 3 pins per list.
DAILY_CAP = {"facebook": 12, "instagram": 12, "x": 6, "tiktok": 2, "pinterest": 36}          # gentle: new accounts that post too much get throttled
_BACKOFF = 6 * 3600                                         # after "not connected", stop trying for 6 hours


def live(db, platform):
    return bool(db.get_setting(f"social_live_{platform}"))


def set_live(db, platform, on):
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform}")
    db.set_setting(f"social_live_{platform}", bool(on))


def status(db):
    return {p: {"live": live(db, p), "posted_today": _count(db, p),
                "cap": DAILY_CAP[p], "paused_until": db.get_setting(f"social_off_until_{p}") or 0} for p in PLATFORMS}


# ------------------------------------------------------------------------------------------------- helpers
def _today():
    return time.strftime("%Y-%m-%d")


def _count(db, p):
    c = db.get_setting(f"social_count_{p}") or {}
    return c.get(_today(), 0) if isinstance(c, dict) else 0


def _bump(db, p):
    db.set_setting(f"social_count_{p}", {_today(): _count(db, p) + 1})


def _paused(db, p):
    return float(db.get_setting(f"social_off_until_{p}") or 0) > time.time()


def _not_connected(err):
    e = str(err).lower()
    return any(w in e for w in ("no active connection", "not connected", "connection not found", "auth", "expired"))


def _media(db, product_id, content_id=None):
    """(image_url, video_url) public links for a product's best marketing files, if any."""
    from .n8n import PUBLIC_RE, public_url
    import re
    row = db.one("SELECT build_id, dir FROM builds WHERE product_id=? ORDER BY id DESC LIMIT 1", (product_id,))
    if not row or not row.get("dir"):
        return None, None
    d = Path(row["dir"])
    if not d.is_dir():
        return None, None
    names = sorted(f.name for f in d.iterdir() if f.is_file() and re.match(PUBLIC_RE, f.name))
    img = next((n for pref in ("mockup_", "pin_", "cover_front") for n in names if n.startswith(pref) and not n.endswith(".mp4")), None)
    if content_id is not None:                         # amplifier: a different image on every post
        from .amplifier import creative_variant
        img = creative_variant(int(content_id), names) or img
    vid = next((n for n in names if n.endswith(".mp4")), None)
    return (public_url(db, row["build_id"], img) if img else None), (public_url(db, row["build_id"], vid) if vid else None)


def _caption(c, link, limit):
    ad = "#ad" in f"{c.get('body') or ''} {c.get('title') or ''}".lower()
    try:                                       # affiliate tag on the shared link (Amazon / eBay product pages)
        from . import affiliate
        link, net = affiliate.tag_url(link) if link else (link, None)
        ad = ad or bool(net)
        if net and "#ad" not in (c.get("body") or "") + (c.get("title") or ""):
            c = dict(c, body=((c.get("body") or "").split("\n")[0] + " #ad").strip())
    except Exception:
        pass
    title = (c.get("title") or "").strip()
    body = (c.get("body") or "").strip().split("\n")[0]
    try:
        from . import voice
        body = voice.public(body, "social media caption", limit=len(body) + 40)
    except Exception:
        pass
    text = title if not body or body.lower().startswith(title.lower()) else f"{title} — {body}"
    if ad:                                     # the disclosure is put back after any rewrite and never cut off
        text = text.replace("#ad", "").rstrip()
        limit -= 4
    room = limit - (24 if link else 0)
    if len(text) > room:
        text = text[:room - 1].rsplit(" ", 1)[0] + "…"
    if ad:
        text += " #ad"
    return f"{text} {link}".strip() if link else text


def _draft(db, p, c, payload):
    drafts = db.get_setting("social_drafts") or []
    drafts.append({"ts": int(time.time()), "platform": p, "content_id": c.get("id"), "product_id": c.get("product_id"),
                   "payload": payload})
    db.set_setting("social_drafts", drafts[-100:])
    return None


def _run(db, p, slug, args, c):
    """Post if live, under the daily cap and connected; otherwise keep a draft. Returns a url/str or None."""
    if not live(db, p):
        return _draft(db, p, c, {"tool": slug, "args": args})
    if _paused(db, p) or _count(db, p) >= DAILY_CAP[p]:
        return None
    if not config.secret("COMPOSIO_CONNECT_KEY"):
        return None
    from . import gmail_composio as cx
    ok, data = cx.execute(slug, args)
    if not ok:
        if _not_connected(data):
            db.set_setting(f"social_off_until_{p}", time.time() + _BACKOFF)
            db.log("warn", "social", f"{p}: not connected in Composio, pausing 6h")
            return None
        raise RuntimeError(f"{p}: {str(data)[:200]}")
    if isinstance(data, dict) and isinstance(data.get("error"), dict):     # TikTok reports some failures this way
        raise RuntimeError(f"{p}: {data['error']}")
    _bump(db, p)
    return data if isinstance(data, dict) else {"ok": True}


# ----------------------------------------------------------------------------------------------- platforms
def facebook(db, c, link):
    page = db.get_setting("facebook_page_id")
    if not page and live(db, "facebook") and config.secret("COMPOSIO_CONNECT_KEY"):
        from . import gmail_composio as cx
        ok, data = cx.execute("FACEBOOK_LIST_MANAGED_PAGES", {"fields": "id,name", "limit": 25})
        pages = (data.get("data") or []) if ok and isinstance(data, dict) else []
        want = (db.get_setting("brand_name") or "northvale").lower()
        pick = next((x for x in pages if want.split()[0] in str(x.get("name", "")).lower()), pages[0] if pages else None)
        page = str(pick["id"]) if pick else None
        if page:
            db.set_setting("facebook_page_id", page)
    img, _ = _media(db, c["product_id"], c.get("id"))
    msg = _caption(c, link, 600)
    if img:
        r = _run(db, "facebook", "FACEBOOK_CREATE_PHOTO_POST", {"page_id": page or "", "url": img, "message": msg}, c)
    else:
        args = {"page_id": page or "", "message": msg}
        if link:
            args["link"] = link
        r = _run(db, "facebook", "FACEBOOK_CREATE_POST", args, c)
    if not r:
        return None
    pid = r.get("post_id") or r.get("id") if isinstance(r, dict) else None
    return f"https://www.facebook.com/{pid}" if pid else "posted to Facebook"


def instagram(db, c, link):
    img, _ = _media(db, c["product_id"], c.get("id"))
    if not img:
        return None                                     # Instagram needs a picture
    img = img.rsplit(".", 1)[0] + ".jpg"                # the server makes a JPEG copy on demand; Instagram wants JPEG
    cap = _caption(c, "", 2000) + "\n\nShop: link in bio"
    if not live(db, "instagram"):
        return _draft(db, "instagram", c, {"tool": "INSTAGRAM_POST_IG_USER_MEDIA", "args": {"image_url": img, "caption": cap}})
    if _paused(db, "instagram") or _count(db, "instagram") >= DAILY_CAP["instagram"]:
        return None
    from . import gmail_composio as cx
    uid = db.get_setting("instagram_user_id")
    if not uid:
        ok, data = cx.execute("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me"})
        uid = str((data or {}).get("id") or "") if ok and isinstance(data, dict) else ""
        if not uid:
            if _not_connected(data):
                db.set_setting("social_off_until_instagram", time.time() + _BACKOFF)
            return None
        db.set_setting("instagram_user_id", uid)
    box = _run(db, "instagram", "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": uid, "image_url": img, "caption": cap}, c)
    cid = str((box or {}).get("id") or "") if isinstance(box, dict) else ""
    if not cid:
        return None
    ok, pub = cx.execute("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", {"ig_user_id": uid, "creation_id": cid})
    if not ok:
        raise RuntimeError(f"instagram publish: {str(pub)[:200]}")
    mid = (pub or {}).get("id") if isinstance(pub, dict) else None
    return f"instagram media {mid}" if mid else "posted to Instagram"


def x(db, c, link):
    r = _run(db, "x", "TWITTER_CREATION_OF_A_POST", {"text": _caption(c, link, 280)}, c)
    if not r:
        return None
    tid = ((r.get("data") or {}).get("id") or r.get("id")) if isinstance(r, dict) else None
    return f"https://x.com/i/status/{tid}" if tid else "posted to X"


def tiktok(db, c, link):
    _, vid = _media(db, c["product_id"])
    if not vid:
        return None                                     # TikTok is video-only here
    privacy = db.get_setting("tiktok_privacy") or "SELF_ONLY"
    r = _run(db, "tiktok", "TIKTOK_PUBLISH_VIDEO",
             {"video_url": vid, "caption": _caption(c, link, 2000), "privacy_level": privacy,
              "brand_organic_toggle": True}, c)
    return ("sent to TikTok (" + privacy.lower().replace("_", " ") + ")") if r else None


HANDLERS = {"facebook": facebook, "instagram": instagram, "x": x, "tiktok": tiktok}


# ------------------------------------------------------------------- posts that aren't one of our own products
def page_id(db):
    """The Northvale Facebook Page (never the owner's personal profile)."""
    page = db.get_setting("facebook_page_id")
    if page or not config.secret("COMPOSIO_CONNECT_KEY"):
        return page
    from . import gmail_composio as cx
    ok, data = cx.execute("FACEBOOK_LIST_MANAGED_PAGES", {"fields": "id,name", "limit": 25})
    pages = (data or {}).get("data", []) if ok and isinstance(data, dict) else []
    if pages:
        page = str(pages[0]["id"])
        db.set_setting("facebook_page_id", page)
    return page


def facebook_photo(db, image_url, message, c=None):
    return _run(db, "facebook", "FACEBOOK_CREATE_PHOTO_POST",
                {"page_id": page_id(db) or "" if live(db, "facebook") else "", "url": image_url, "message": message}, c or {})


def instagram_image(db, image_url, caption, c=None):
    c = c or {}
    if not live(db, "instagram"):
        return _draft(db, "instagram", c, {"tool": "INSTAGRAM_POST_IG_USER_MEDIA", "args": {"image_url": image_url,
                                                                                          "caption": caption}})
    if _paused(db, "instagram") or _count(db, "instagram") >= DAILY_CAP["instagram"]:
        return None
    from . import gmail_composio as cx
    uid = db.get_setting("instagram_user_id")
    if not uid:
        ok, data = cx.execute("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me"})
        uid = str((data or {}).get("id") or "") if ok and isinstance(data, dict) else ""
        if not uid:
            return None
        db.set_setting("instagram_user_id", uid)
    box = _run(db, "instagram", "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": uid, "image_url": image_url, "caption": caption}, c)
    cid = str((box or {}).get("id") or "") if isinstance(box, dict) else ""
    if not cid:
        return None
    ok, pub = cx.execute("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", {"ig_user_id": uid, "creation_id": cid})
    return pub if ok else None


def pin(db, board_id, image_url, title, description, link, c=None):
    """One Pin on a board. Affiliate pins carry #affiliate in the description (Pinterest's disclosure rule)."""
    return _run(db, "pinterest", "PINTEREST_CREATE_PIN",
                {"board_id": str(board_id), "media_source": {"source_type": "image_url", "url": image_url},
                 "title": title[:100], "description": description[:800], "link": link, "alt_text": title[:500]}, c or {})


def cross_post(db, c, link=""):
    """After a product post goes out (e.g. a Pinterest pin), mirror it to the other brand-A accounts.
    Never raises: one platform failing must not stop the others."""
    from . import social_router
    prod = db.one("SELECT * FROM products WHERE id=?", (c.get("product_id"),)) or {"id": c.get("product_id"), "title": c.get("title")}
    if social_router.account_for(db, dict(prod)) != "A":
        return {}
    out = {}
    for p, fn in HANDLERS.items():
        try:
            res = fn(db, c, link)
            if res:
                out[p] = res
        except Exception as e:  # noqa: BLE001
            db.log("warn", "social", f"{p} post failed: {str(e)[:200]}")
    if out:
        db.log("info", "social", "cross-posted: " + json.dumps(out)[:300])
    return out
