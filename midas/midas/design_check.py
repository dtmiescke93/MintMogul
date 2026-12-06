"""Weekly design check of every public page, with Hallmark's audit (vendor/skills-hallmark: anti-AI-slop gates).

Reads the live store pages (/books/, each book page) and the public site (public-site/*.html), asks the free brain to
run `hallmark audit` on each with the Hallmark + Apple design + impeccable skills, and keeps the punch list:

  design_audits table   page, score 0-100, top issues with fixes, when
  board task            only when a page scores under DESIGN_MIN_SCORE (default 60), so the owner isn't spammed
  agent tool `skills`   action=advice job=design gives the same skills to any agent that builds a page

It never edits a page by itself (Hallmark's audit verb is read-only); fixes go through a normal code change.
"""
import time
from pathlib import Path

from . import config, llm

ROOT = Path(__file__).resolve().parents[2]
WEEK = 7 * 86400


def _table(db):
    db.x("""CREATE TABLE IF NOT EXISTS design_audits (id INTEGER PRIMARY KEY, page TEXT, score REAL, issues TEXT,
            created_at REAL)""")


def pages(db, limit=4):
    """[(name, html)] of the public pages worth checking."""
    out = []
    try:
        from . import site
        r = site.render(db, "/books/")
        if r and r[0] == 200:
            out.append(("/books/", r[1]))
        for b in site.books(db)[:max(0, limit - 1)]:
            path = f"/books/{b.get('slug') or site.slug(b['title'])}"
            r = site.render(db, path)
            if r and r[0] == 200:
                out.append((path, r[1]))
    except Exception:
        pass
    for f in sorted((ROOT / "public-site").glob("*.html")):
        out.append((f"public-site/{f.name}", f.read_text(errors="replace")))
    return out[:limit + 2]


def audit_page(name, html, ask=None):
    """-> {"score": 0-100, "issues": [{"gate", "problem", "fix", "severity"}]}"""
    ask = ask or (lambda p: llm.ask_json(p, system="You are a senior product designer. Answer with one JSON object only.",
                                          default={}, job="design_audit"))
    d = ask(f"""hallmark audit {name}
Score this page against Hallmark's anti-AI-slop gates and Apple's clarity / deference / depth. Do not rewrite it.
Return JSON {{"score": 0-100, "issues": [{{"gate": "...", "problem": "...", "fix": "...", "severity": "high|medium|low"}}]}}
with at most 8 issues, worst first.

PAGE HTML:
{html[:12000]}""") or {}
    try:
        score = max(0.0, min(100.0, float(d.get("score", 0))))
    except (TypeError, ValueError):
        score = 0.0
    issues = [i for i in (d.get("issues") or []) if isinstance(i, dict)][:8]
    return {"score": score, "issues": issues}


def run(db, now=None, force=False, ask=None):
    """Weekly: audit the public pages, keep the results, raise a board task for any page under the bar."""
    now = now or time.time()
    _table(db)
    if not force and now - float(db.get_setting("_design_check_at", 0) or 0) < WEEK:
        return {"skipped": "ran this week"}
    db.set_setting("_design_check_at", now)
    try:
        bar = float(config.secret("DESIGN_MIN_SCORE", 60))
    except (TypeError, ValueError):
        bar = 60.0
    done = []
    for name, html in pages(db):
        r = audit_page(name, html, ask)
        if not r["issues"] and not r["score"]:
            continue                                   # brain unavailable: nothing to record
        db.insert("design_audits", page=name, score=r["score"], issues=r["issues"], created_at=now)
        done.append({"page": name, "score": r["score"]})
        if r["score"] < bar and r["issues"]:
            from .board import Board
            top = "; ".join(i.get("fix", "")[:60] for i in r["issues"][:2])
            Board(db).add_human_task("design_fix", f"Design {name} scored {r['score']:.0f}: {top}")
    return {"audited": done}


def latest(db, limit=20):
    _table(db)
    return db.q("SELECT page, score, issues, created_at FROM design_audits ORDER BY id DESC LIMIT ?", (limit,))
