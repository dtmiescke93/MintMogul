"""Replica scout: find apps people complain about, rebuild what they DO (clean-room), fix what users hate, sell ours.

Built on the Replica skill by Jake Schincariol (MIT, github.com/Jakeschincariol/replica-skill):
  * replica_tools.reviews  ranks real complaints (every quote copied exactly, with its link; thin themes flagged)
  * replica_tools.sweep    blocks launch while anything of the original (name, domain, colours) is left
  * replica_tools.listing  lints store listings (limits, ranking claims, the original's name)
  * replica_tools.parity   feature parity score from replica/features.csv
The full build (recon -> architect -> design -> build -> backend -> test -> diff -> entrepreneur -> brand -> launch ->
deploy) runs in Claude Code with the eleven /replica-* skills; MIDAS finds the opportunity, proves the demand with
real reviews, and queues the build for the owner's yes.
Rules (from the skill): features and flows only, never code, logos, copy, content or private APIs; public pages and
the owner's own accounts only; always rebrand before launch.
"""
import json
import re
import time

# Apps worth a better version, grouped by the line they'd sell in. Wholesaling tools first: we use them every day.
TARGETS = {
    "real estate wholesaling tool": ["Propwire", "PropStream", "DealMachine", "BatchLeads", "InvestorLift", "REsimpli"],
    "small business tool": ["Calendly", "Linktree", "Jotform", "Wave invoicing", "Later social scheduler"],
    "creator tool": ["Gumroad", "Beacons", "Canva templates"],
}
SOURCES = ("g2.com", "capterra.com", "trustpilot.com", "reddit.com", "apps.apple.com", "play.google.com")


def _search(q, n=8):
    try:
        from hq import browser
        return browser.search(q, n)
    except Exception:
        return []


def collect_reviews(app, search=None):
    """Public review snippets about an app, copied exactly, each with its link (what reviews.py requires)."""
    search = search or _search
    rows, seen = [], set()
    for site in SOURCES:
        for h in search(f"site:{site} {app} review complaints", 6):
            url, text = h.get("url") or h.get("link") or "", (h.get("snippet") or "").strip()
            if not re.match(r"^https?://", url) or len(text) < 30 or text.lower() in seen:
                continue
            seen.add(text.lower())
            m = re.search(r"\b([1-5])(?:\.0)?\s*(?:/\s*5|out of 5|stars?)\b", text)
            rows.append({"line": len(rows) + 2, "source": site.split(".")[0], "url": url, "date": None,
                         "rating": float(m.group(1)) if m else None, "text": text})
    return rows


def analyse(rows):
    from .replica_tools import reviews as R
    themes, req = R.load_themes()
    return R.analyse(rows, themes, req)


def scout(db, per_run=2, search=None):
    """Rotate through target apps; turn real, well-sourced complaints into 'rebuild + fix' opportunities."""
    flat = [(cat, app) for cat, apps in TARGETS.items() for app in apps]
    cur = int(db.get_setting("replica_cursor") or 0)
    batch = [flat[(cur + i) % len(flat)] for i in range(min(per_run, len(flat)))]
    db.set_setting("replica_cursor", cur + len(batch))
    made = []
    for cat, app in batch:
        rows = collect_reviews(app, search)
        if len(rows) < 6:
            continue
        res = analyse(rows)
        strong = [t for t in res["themes"] if t["kind"] != "praise" and not t["thin"]][:3] if res["themes"] else []
        if not strong:
            continue
        fixes = "; ".join(t["label"] for t in strong)
        title = f"{cat.title()} that fixes: {strong[0]['label']}"[:120]       # never the original's name
        if db.one("SELECT id FROM opportunities WHERE title=?", (title,)):
            continue
        oid = db.insert("opportunities", title=title, avenue="saas_micro_tools", niche=cat, source="replica", score=min(.9, .5 + .05 * len(strong)),
                        est_price=29, status="queued",
                        data=json.dumps({"replica": {"target": app, "category": cat, "fixes": fixes, "evidence": strong,
                                                     "reviews": res["reviews"], "sources": res["sources"]}}))
        made.append(oid)
        db.log("info", "replica", f"opportunity #{oid}: {title} ({res['reviews']} reviews, {len(res['sources'])} sources)")
    return {"opportunities": made}


def build_task(db, opp_id):
    """Owner's yes on a replica opportunity -> the exact Claude Code steps, with the evidence attached."""
    from .board import Board
    o = db.one("SELECT * FROM opportunities WHERE id=?", (opp_id,))
    if not o:
        return {"error": "no such opportunity"}
    r = (json.loads(o.get("data") or "{}") or {}).get("replica") or {}
    steps = ["/replica-recon " + r.get("target", ""), "/replica-architect", "/replica-design", "/replica-build",
             "/replica-backend", "/replica-test", "/replica-diff", "/replica-entrepreneur", "/replica-brand",
             "/replica-launch", "/replica-deploy"]
    Board(db).add_human_task("replica_build", f"Claude Code: run Replica for '{o['title'][:40]}' (fixes: {r.get('fixes', '')[:40]})")
    return {"steps": steps, "fixes": r.get("fixes"), "evidence": r.get("evidence", [])[:3],
            "rule": "rebuild features only; rebrand; sweep must be clean before deploy"}


def preflight(path, avoid, domains=(), colors=()):
    """Launch gate: nothing of the original may remain. Returns (ok, hits)."""
    from .replica_tools import sweep
    hits = sweep.sweep(path, avoid=[a for a in avoid if a], domains=list(domains), colors=list(colors))
    return not hits, hits[:20]


def lint_listing(listing, avoid):
    from .replica_tools import listing as L
    return L.lint(listing, avoid=avoid)
