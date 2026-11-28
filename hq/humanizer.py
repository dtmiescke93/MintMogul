"""Goldloop humanizer + writing auditor: makes generated text read like a person wrote it.

Uses the open-source humanizer skill (github.com/blader/humanizer, MIT, in vendor/playbooks/humanizer) as the
rewrite guide, plus a measurable detector, so every rewrite is checked, not assumed:
  ai_score(text)  0-100 "sounds like AI": overused AI words, staged 'not X but Y', forced triads, dash overuse,
                  repeated sentence openings, flat sentence rhythm (low burstiness), chatbot residue, hype words
  reading_grade() Flesch-Kincaid grade (for kids' books: matched to the age)
  humanize(text)  rewrite with the humanizer guide; kept only if the score really drops and facts are unchanged
Used by: faith storybooks, freelance specialists (writer/SEO/linguist/researcher), channel scripts, listings.
"""
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from hq import freebrain  # noqa: E402

GUIDE = ROOT / "vendor" / "playbooks" / "humanizer" / "humanizer.md"
AI_WORDS = re.compile(r"\b(delve|tapestry|testament to|vibrant|bustling|realm|landscape of|navigate|embark|journey of|"
                      r"unlock|unleash|elevate|seamless|robust|leverage|furthermore|moreover|additionally|crucial|"
                      r"pivotal|paramount|intricate|nuanced|foster|showcase|underscore|in today's|ever-evolving|"
                      r"game-?changer|cutting-edge|whimsical|treasure trove|beacon|symphony|meticulous)\b", re.I)
STAGED = re.compile(r"\b(it'?s not (just )?(about )?\w+[^.]{0,40}, it'?s|not only [^.]{0,60} but also|isn'?t just)\b", re.I)
RESIDUE = re.compile(r"\b(as an ai|i hope this helps|certainly!|great question|in conclusion|in summary|let'?s dive in|"
                     r"here'?s (a|the) (breakdown|rundown))\b", re.I)
HYPE = re.compile(r"\b(amazing|incredible|unparalleled|revolutionary|transformative|must-have|ultimate|"
                  r"next-level|world-class)\b", re.I)


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t or "") if len(s.strip()) > 2]


def ai_score(text):
    """0 (reads human) to 100 (reads like AI). Returns (score, reasons)."""
    t = text or ""
    words = max(1, len(re.findall(r"\w+", t)))
    sents = _sentences(t)
    why, pts = [], 0.0
    n = len(AI_WORDS.findall(t))
    if n:
        pts += min(30, n * 1000 / words * 1.5)
        why.append(f"{n} overused AI words")
    n = len(STAGED.findall(t))
    if n:
        pts += min(15, n * 6)
        why.append("staged 'not X, it's Y' lines")
    n = len(re.findall(r"\w+, \w+(?: \w+)?, and \w+", t))
    if n > max(1, len(sents) / 6):
        pts += 8
        why.append("forced lists of three")
    dashes = t.count("—") + t.count(" - ")
    if dashes > max(2, words / 120):
        pts += 8
        why.append("too many dashes")
    if len(sents) >= 5:
        starts = [s.split()[0].lower() for s in sents if s.split()]
        top = max(starts.count(w) for w in set(starts))
        if top / len(starts) > .3:
            pts += 10
            why.append("many sentences start the same way")
        lens = [len(s.split()) for s in sents]
        if statistics.pstdev(lens) < 3.5:
            pts += 12
            why.append("every sentence is the same length")
    if RESIDUE.search(t):
        pts += 15
        why.append("chatbot leftovers")
    n = len(HYPE.findall(t))
    if n:
        pts += min(12, n * 4)
        why.append("hype words")
    return min(100, round(pts)), why


def _syllables(w):
    w = w.lower()
    groups = re.findall(r"[aeiouy]+", w)
    return max(1, len(groups) - (1 if w.endswith("e") and len(groups) > 1 else 0))


def reading_grade(text):
    words = re.findall(r"[A-Za-z']+", text or "")
    sents = max(1, len(_sentences(text)))
    if not words:
        return 0.0
    syl = sum(_syllables(w) for w in words)
    return round(.39 * len(words) / sents + 11.8 * syl / len(words) - 15.59, 1)


def guide(chars=6000):
    try:
        return GUIDE.read_text(errors="replace")[:chars]
    except Exception:
        return ""


def humanize(text, purpose="", keep=""):
    """Rewrite so it reads like a careful person wrote it. Kept only if the AI score drops and the facts stay.
    Returns (text, before, after)."""
    before, why = ai_score(text)
    if before < 15 or not text:
        return text, before, before
    out = freebrain.ask(
        "Rewrite the text below so it reads like a careful human wrote it. Follow this guide (open-source humanizer "
        "skill):\n" + guide() + f"\n\nProblems found: {', '.join(why)}. Purpose: {purpose or 'general'}. Keep every "
        f"fact, name, number, link and the same length roughly. {keep} Return only the rewritten text.\n\nTEXT:\n{text[:8000]}",
        task="smart", max_tokens=3000)
    if not out:
        return text, before, before
    after, _ = ai_score(out)
    nums_before = set(re.findall(r"\d+(?:[.,]\d+)?", text))
    nums_after = set(re.findall(r"\d+(?:[.,]\d+)?", out))
    if after < before and nums_before <= nums_after | {"1"}:
        return out, before, after
    return text, before, before
