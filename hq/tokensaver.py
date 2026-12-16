"""Tokensaver: every token-saving method we found, stacked into one layer that every brain in the project goes through.

Wired into hq.skillmesh (so MIDAS, HQ agents and Sellbird all get it) and the two brain doors (hq.freebrain.chat,
midas.llm.chat). Each piece is its own on/off switch; all are on by default.

  1. Ponytail (DietrichGebert/ponytail, MIT)       lean answers + least code; full rules for code writers   PONYTAIL
  2. Caveman (JuliusBrussee/caveman, Apache-2.0)   terse internal voice: answer first, no ceremony, every
                                                   fact / number / code / path kept verbatim. INTERNAL calls only
                                                   (research, planning, review, JSON) - never customer text   CAVEMAN
  3. Headroom-style input compression              JSON minified + long arrays trimmed, HTML to text, logs
     (headroomlabs-ai/headroom, Apache-2.0)        deduped, blank lines + trailing spaces gone. Uses the real
                                                   Headroom package when installed (pip install headroom-ai),
                                                   else this built-in version                               TOKENSAVER_COMPRESS
  4. Answer cache                                  the same request inside CACHE_HOURS is answered from disk,
                                                   no model call at all                                     TOKENSAVER_CACHE_HOURS
  5. Savings meter                                 chars in/out saved per method -> toolsense ('tokensaver')
RTK (rtk-ai/rtk) compresses shell output for coding agents; it is a separate binary, so it is listed in AGENTS.md
for people working on the repo, not run here.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MIDAS_DATA") or os.environ.get("MINTMOGUL_DATA") or ROOT / "data")
CAVE_MARK = "Caveman voice"
PUBLIC_JOBS = {"listing", "ad", "social", "video", "email", "cold_email", "seo_page", "landing", "launch", "referral",
               "retention", "design", "pricing"}
CAVEMAN = (f"{CAVE_MARK} (internal): answer first, then reason, then next step. No greeting, hedging, recap or "
           "closer. Short words, one idea per sentence. Never drop not/never/no/only. Numbers, code, commands, "
           "paths, names, JSON keys and errors exactly as they are.")
STATS = {"compress_saved": 0, "cache_hits": 0, "calls": 0}


def _flag(name, default="on"):
    """TOKENSAVER=off turns every piece off at once."""
    off = ("0", "off", "false", "no")
    if os.environ.get("TOKENSAVER", "on").strip().lower() in off:
        return False
    return os.environ.get(name, default).strip().lower() not in off


# ------------------------------------------------------------------------------------------- 2. Caveman (internal)
def caveman_line(job, json_mode=False):
    """The Caveman voice rule for internal calls; '' for anything customers or the public will read."""
    if not _flag("CAVEMAN"):
        return ""
    if job in PUBLIC_JOBS:
        return ""
    if json_mode or job in (None, "research", "plan", "review", "handoff", "notes", "build", "code_review",
                            "code_audit", "measure", "growth", "design_audit", "learn_video"):
        return CAVEMAN
    return ""


# ------------------------------------------------------------------------------------------- 3. input compression
_JSON_BLOCK = re.compile(r"(\{[\s\S]{200,}\}|\[[\s\S]{200,}\])")
_TAGS = re.compile(r"<(script|style)[\s\S]*?</\1>|<[^>]{1,400}>", re.I)


def _crush(obj, keep=12, depth=0):
    """SmartCrusher-lite: long arrays keep the first `keep` items plus a count; deep nesting stays as is."""
    if isinstance(obj, list):
        items = [_crush(x, keep, depth + 1) for x in obj[:keep]]
        if len(obj) > keep:
            items.append(f"...({len(obj) - keep} more)")
        return items
    if isinstance(obj, dict):
        return {k: _crush(v, keep, depth + 1) for k, v in obj.items() if v not in (None, "", [], {})}
    return obj


def _json_min(m):
    s = m.group(0)
    try:
        return json.dumps(_crush(json.loads(s)), separators=(",", ":"), ensure_ascii=False)
    except Exception:
        return s


def compress_text(t):
    if not isinstance(t, str) or len(t) < 400:
        return t
    out = t
    if out.count("<") > 20 and re.search(r"</(div|p|span|html|body|li)>", out, re.I):      # HTML -> text
        out = _TAGS.sub(" ", out)
    out = _JSON_BLOCK.sub(_json_min, out)
    lines, seen, kept = out.splitlines(), {}, []
    for ln in lines:                                       # logs: identical lines once, with a count
        k = ln.strip()
        if k and len(k) > 20 and k in seen:
            seen[k] += 1
            continue
        seen.setdefault(k, 1)
        kept.append(ln.rstrip())
    out = "\n".join(kept)
    dup = {k: n for k, n in seen.items() if n > 1}
    if dup:
        out += "\n[repeated lines: " + "; ".join(f"x{n} {k[:60]}" for k, n in list(dup.items())[:8]) + "]"
    out = re.sub(r"\n{3,}", "\n\n", out)
    out = re.sub(r"[ \t]{3,}", "  ", out)
    return out if len(out) < len(t) else t


def compress(messages):
    """Messages with big contents compressed. Real Headroom first when installed; never raises."""
    if not _flag("TOKENSAVER_COMPRESS") or not isinstance(messages, list):
        return messages
    before = sum(len(m.get("content") or "") for m in messages if isinstance(m.get("content"), str))
    if before < 2000:
        return messages
    out = None
    if _flag("TOKENSAVER_HEADROOM") and before > 6000:
        try:
            from headroom import compress as _hr                 # optional: pip install headroom-ai
            out = _hr(messages).messages
        except Exception:
            out = None
    if out is None:
        out = [dict(m, content=compress_text(m["content"])) if isinstance(m.get("content"), str) else m
               for m in messages]
    after = sum(len(m.get("content") or "") for m in out if isinstance(m.get("content"), str))
    STATS["compress_saved"] += max(0, before - after)
    return out


# ------------------------------------------------------------------------------------------- 4. answer cache
def _db():
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DATA / "tokensaver.db"), timeout=5)
    c.execute("CREATE TABLE IF NOT EXISTS answers (k TEXT PRIMARY KEY, ts REAL, text TEXT, route TEXT)")
    return c


def _hours():
    try:
        return float(os.environ.get("TOKENSAVER_CACHE_HOURS", "12"))
    except ValueError:
        return 12.0


def cache_key(messages, **kw):
    blob = json.dumps({"m": messages, **{k: kw[k] for k in sorted(kw)}}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def cached(key):
    """(text, route) or None."""
    if _hours() <= 0 or not _flag("TOKENSAVER_CACHE"):
        return None
    try:
        with _db() as c:
            r = c.execute("SELECT text, route, ts FROM answers WHERE k=?", (key,)).fetchone()
        if r and time.time() - r[2] < _hours() * 3600 and r[0]:
            STATS["cache_hits"] += 1
            return r[0], (r[1] or "") + "+cache"
    except Exception:
        pass
    return None


def remember(key, text, route=""):
    if _hours() <= 0 or not text or not _flag("TOKENSAVER_CACHE"):
        return
    try:
        with _db() as c:
            c.execute("INSERT OR REPLACE INTO answers VALUES(?,?,?,?)", (key, time.time(), text, route or ""))
            c.execute("DELETE FROM answers WHERE ts<?", (time.time() - 7 * 86400,))
    except Exception:
        pass


def cacheable(messages, temperature=0.5, private=False):
    """Creative, high-temperature calls want variety (new ad angles), so they are never cached."""
    return _flag("TOKENSAVER_CACHE") and not private and (temperature is None or temperature <= 0.6)


# ------------------------------------------------------------------------------------------- 5. meter
def report():
    """Savings so far this process; also logged for toolsense."""
    try:
        from hq import skillmesh
        skillmesh.observe("tokensaver", "compress", True, 0, STATS["compress_saved"])
        skillmesh.observe("tokensaver", "cache", True, 0, STATS["cache_hits"])
    except Exception:
        pass
    return dict(STATS)
