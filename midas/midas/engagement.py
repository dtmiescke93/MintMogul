"""Easy engagement on Top 10 posts: someone comments "3" (or "#3", "link", "where?") and gets a reply with that pick's
link within ~10 minutes. Only on our own Facebook Page and Instagram posts, only while that platform is switched on,
at most once per comment, and gently paced (a burst of replies looks like a bot to the platforms).
"""
import re
import time

MAX_PER_RUN = 15
LINK_WORDS = re.compile(r"\b(link|where|price|buy|want|how much|info)\b", re.I)


def _pick(text, n_items):
    """The pick number a comment asks for, or 0 for 'send the links' without a number, or None to leave it."""
    t = (text or "").strip()
    m = re.search(r"(?:^|[^\d$])#?(\d{1,2})(?!\d|\s*(?:%|\$|dollars|bucks))", t)
    if m and 1 <= int(m.group(1)) <= n_items:
        return int(m.group(1))
    return 0 if LINK_WORDS.search(t) else None


def _reply_text(lst, k, platform):
    if k:
        i = lst["items"][k - 1]
        msg = f"Here's #{k}, {i['name']}: {i['url']} (we earn a small commission if you buy) 🙌"
    else:
        msg = (f"Our #1 pick is {lst['items'][0]['name']}: {lst['items'][0]['url']} Comment any number for that one's link! 🙌")
    return msg[:300] if platform == "instagram" else msg


def tick(db, execute=None):
    """Answer new comments on recent Top 10 posts. Returns how many replies went out."""
    from . import config, social_composio as sc
    if not config.secret("COMPOSIO_CONNECT_KEY") and execute is None:
        return {"skipped": "Composio not connected"}
    if execute is None:
        from . import gmail_composio as cx
        execute = cx.execute
    done = set(db.get_setting("_replied_comments") or [])
    page = db.get_setting("facebook_page_id")
    sent = 0
    cutoff = time.time() - 7 * 86400
    for lst in reversed(db.get_setting("_toplists") or []):
        if lst["ts"] < cutoff or sent >= MAX_PER_RUN:
            continue
        jobs = []
        if lst.get("fb_post_id") and sc.live(db, "facebook"):
            ok, data = execute("FACEBOOK_GET_COMMENTS", {"object_id": lst["fb_post_id"], "limit": 50,
                                                         "fields": "id,message,from", "filter": "toplevel"})
            for cm in ((data or {}).get("data") or []) if ok and isinstance(data, dict) else []:
                if str((cm.get("from") or {}).get("id") or "") == str(page or "-"):
                    continue                                      # our own comments
                jobs.append(("facebook", cm.get("id"), cm.get("message")))
        if lst.get("ig_media_id") and sc.live(db, "instagram"):
            ok, data = execute("INSTAGRAM_GET_IG_MEDIA_COMMENTS", {"ig_media_id": lst["ig_media_id"], "limit": 50,
                                                                   "fields": "id,text,username"})
            for cm in ((data or {}).get("data") or []) if ok and isinstance(data, dict) else []:
                if (cm.get("username") or "").lower() == "northvale_supply_co":
                    continue
                jobs.append(("instagram", cm.get("id"), cm.get("text")))
        for platform, cid, text in jobs:
            if not cid or cid in done or sent >= MAX_PER_RUN:
                continue
            k = _pick(text, len(lst["items"]))
            done.add(cid)
            if k is None:
                continue
            msg = _reply_text(lst, k, platform)
            if platform == "facebook":
                ok, _ = execute("FACEBOOK_CREATE_COMMENT", {"object_id": cid, "message": msg})
            else:
                ok, _ = execute("INSTAGRAM_POST_IG_COMMENT_REPLIES", {"ig_comment_id": cid, "message": msg})
            if ok:
                sent += 1
    db.set_setting("_replied_comments", list(done)[-5000:])
    if sent:
        db.log("info", "engagement", f"answered {sent} comment(s) with product links")
    return {"replied": sent}
