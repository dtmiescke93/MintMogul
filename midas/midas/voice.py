"""One gate for every public text MIDAS writes: listings, ad copy, social captions, emails, posts.

Runs the open-source humanizer (hq.humanizer -> blader/humanizer guide) on the free brain. The humanizer only keeps a
rewrite when its AI-writing score drops and every number survives; this gate also refuses a rewrite that grows past
the channel's length limit. Text that already reads human (score < 15) costs no model call.

Cached by text hash (same draft never rewritten twice) and capped per day (HUMANIZE_DAILY, default 400 rewrites).
HUMANIZE=off turns it off. Fails open: any error returns the original text.
"""
import hashlib
import time

from . import config

_CACHE = {}
_DAY = {"day": "", "n": 0}


def _on():
    return str(config.secret("HUMANIZE", "on")).lower() not in ("0", "off", "false", "no")


def _budget():
    day = time.strftime("%Y-%m-%d")
    if _DAY["day"] != day:
        _DAY.update(day=day, n=0)
    try:
        cap = int(config.secret("HUMANIZE_DAILY", 400))
    except (TypeError, ValueError):
        cap = 400
    return _DAY["n"] < cap


def _humanizer():
    from . import llm
    llm._freebrain()                       # puts the repo root on the path so hq imports
    from hq import humanizer
    return humanizer


def public(text, purpose="", limit=None, keep=""):
    """The text as it should go out. Same text back when off, short, already human, over budget or on any error."""
    if not text or not isinstance(text, str) or len(text) < 40 or not _on():
        return text
    key = hashlib.sha1(f"{purpose}|{limit}|{text}".encode()).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    try:
        h = _humanizer()
        score, _ = h.ai_score(text)
        if score < 15:                     # already reads human: no model call
            _CACHE[key] = text
            return text
        if not _budget():
            return text
        _DAY["n"] += 1
        out, before, after = h.humanize(text, purpose, keep)
        if not out or (limit and len(out) > limit) or after >= before:
            out = text
    except Exception:
        out = text
    if len(_CACHE) > 5000:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def listing(d):
    """A listing dict with its description humanized (title and tags stay keyword-exact for SEO)."""
    if isinstance(d, dict) and d.get("description"):
        d = dict(d)
        d["description"] = public(d["description"], "store product listing description", keep="Keep it honest and benefit-led.")
    return d


def ad(c, limit=200):
    """An ad creative with its body humanized, still inside the platform's length."""
    if isinstance(c, dict) and c.get("body"):
        c = dict(c)
        c["body"] = public(c["body"], f"{c.get('platform', 'social')} ad body", limit=limit)
    return c
