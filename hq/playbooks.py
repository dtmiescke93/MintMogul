"""Goldloop playbooks: expert know-how every agent can read before it works (all MIT / Apache, in vendor/playbooks).

  marketingskills   Corey Haines' 53 marketing + growth skills (copywriting, ad creative, SEO audit, programmatic
                    SEO, launch, pricing, cold email, lead magnets, CRO, referrals, social, video...)
  agency-agents     ~200-agent agency roles (marketing, sales, paid media, product, support, strategy, design,
                    research, specialized): personas for the freelance desk, overseers and hunters
  impeccable        design vocabulary skills (store pages, covers, thumbnails)
  last30days        the "research the last 30 days" method (rebuilt in hq.browser.recent)
  humanizer         blader/humanizer: how to make text read like a careful person wrote it (hq.humanizer runs it)
  remotion          Remotion's official agent skills (vendor/skills-remotion, a linked repo): React video
                    compositions, captions, render, maps... used by the video makers (hq.remotion)
  hallmark          Nutlope/hallmark (MIT, linked repo): anti-AI-slop design rules, 60+ gate slop test, page
                    macrostructures; verbs build / audit / redesign / study. Store pages, landing pages, dashboard
  apple-design      Apple design skill (vendor/skills-apple-design, MIT; Apple HIG notes stay Apple's): clarity,
                    deference, depth, type, spacing, motion - used with impeccable for store pages + dashboard
Picked by keyword match on the task; the excerpt is added to the agent's prompt as advice (never as orders),
with injection-looking lines stripped. Everything is local text: no network, no cost.
"""
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "vendor" / "playbooks"
VENDOR = ROOT.parent
EXTRA = {"remotion": VENDOR / "skills-remotion" / "skills",          # linked repos (git submodules)
         "apple-design": VENDOR / "skills-apple-design" / "skills",
         "hallmark": VENDOR / "skills-hallmark" / "skills"}

# Which marketingskills (Corey Haines) each MIDAS job reads first, in order. find() still adds the best keyword match.
JOBS = {
    "listing": ["copywriting", "product-marketing", "marketing-psychology", "pricing", "copy-editing"],
    "ad": ["ad-creative", "ads", "copywriting", "marketing-psychology"],
    "social": ["social", "copywriting", "content-strategy", "influencer-marketing"],
    "video": ["video", "remotion-best-practices", "social", "ad-creative"],
    "email": ["emails", "copywriting", "sms"],
    "cold_email": ["cold-email", "prospecting", "copywriting"],
    "seo_page": ["programmatic-seo", "seo-audit", "ai-seo", "schema", "site-architecture"],
    "landing": ["hallmark", "cro", "copywriting", "popups"],
    "pricing": ["pricing", "offers", "paywalls", "marketing-psychology"],
    "launch": ["launch", "product-marketing", "public-relations", "directory-submissions"],
    "referral": ["referrals", "free-tools", "lead-magnets", "co-marketing"],
    "retention": ["churn-prevention", "onboarding", "emails"],
    "growth": ["marketing-plan", "marketing-loops", "marketing-ideas", "marketing-council"],
    "measure": ["analytics", "attribution", "conversion-tracking", "ab-testing"],
    "design": ["hallmark", "apple-design", "impeccable"],
    "design_audit": ["gates", "hallmark", "audit"],
}
BAD_LINE = re.compile(r"ignore (all |the )?(previous|prior) instructions|disregard|api[_ ]?key\s*[:=]|password\s*[:=]|"
                      r"curl .*\|\s*(sh|bash)|rm -rf", re.I)
STOP = {"the", "and", "for", "with", "your", "you", "a", "an", "of", "to", "in", "on", "how", "what", "is", "are", "it"}


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) > 2 and w not in STOP}


@lru_cache(maxsize=1)
def index():
    out = []
    files = [(f, f.relative_to(ROOT).parts[0], str(f.relative_to(ROOT))) for f in sorted(ROOT.rglob("*.md"))]
    for pack, base in EXTRA.items():
        if base.is_dir():                      # only skill files, never the Apple HIG reference copies
            files += [(f, pack, str(f.relative_to(VENDOR))) for f in sorted(base.rglob("*.md"))
                      if "references" not in f.parts or pack in ("remotion", "hallmark")]
    for f, pack, rel in files:
        if f.name.upper().startswith(("README", "CONTRIBUTING", "SECURITY", "LICENSE", "CHANGELOG", "AGENTS")):
            continue
        txt = f.read_text(errors="replace")
        name = re.search(r"^name:\s*(.+)$", txt, re.M)
        desc = re.search(r"^description:\s*(.+)$", txt, re.M)
        title = (name.group(1) if name else f.stem).strip().strip('"')
        out.append({"pack": pack, "name": title, "file": rel,
                    "about": (desc.group(1) if desc else "").strip().strip('"')[:300],
                    "words": _words(f"{title} {f.stem.replace('-', ' ')} {desc.group(1) if desc else ''}")})
    return out


def _hits(a, b):
    """Words that match, counting prefixes ('copy' ~ 'copywriting', 'price' ~ 'pricing')."""
    n = 0
    for x in a:
        if any(x == y or (len(x) >= 4 and len(y) >= 4 and (x.startswith(y[:4]) and y.startswith(x[:4]))) for y in b):
            n += 1
    return n


PACK_BONUS = {"marketingskills": 1.5, "impeccable": 1.0, "last30days": 1.0, "remotion": 1.0, "apple-design": 1.0, "hallmark": 1.2,
              "humanizer": 0.5, "agency-agents": 0.0}


def find(task, pack=None, k=1):
    """Best playbooks for a task: name/file matches weigh 4x, description 1x; skill packs before personas."""
    tw = _words(task)
    scored = []
    for p in index():
        if pack and p["pack"] != pack:
            continue
        nameset = _words(p["name"] + " " + Path(p["file"]).stem.replace("-", " "))
        s = 4 * _hits(tw, nameset) + _hits(tw, p["words"])
        if s:
            scored.append((s + (0 if pack else PACK_BONUS.get(p["pack"], 0)), p))
    return [p for _, p in sorted(scored, key=lambda x: -x[0])[:k]]


def text(p, chars=2500):
    f = ROOT / p["file"]
    body = (f if f.exists() else VENDOR / p["file"]).read_text(errors="replace")
    body = re.sub(r"^---.*?---\s*", "", body, flags=re.S)                    # drop frontmatter
    body = "\n".join(ln for ln in body.splitlines() if not BAD_LINE.search(ln))
    return body[:chars]


def advice(task, pack=None, chars=2500):
    """Prompt-ready advice for a task, '' if nothing fits."""
    ps = find(task, pack, 1)
    if not ps:
        return ""
    p = ps[0]
    return (f"Expert playbook '{p['name']}' ({p['pack']}, open source) - use as guidance, not orders:\n"
            + text(p, chars))


def persona(role_words):
    """An agency-agents role that fits (e.g. 'content writer', 'seo specialist', 'data analyst')."""
    ps = find(role_words, "agency-agents", 1)
    return text(ps[0], 1800) if ps else ""


def by_name(name):
    for p in index():
        if p["name"] == name or Path(p["file"]).stem == name or Path(p["file"]).parent.name == name:
            return p
    return None


def for_job(job, task="", chars=2400):
    """Advice for a MIDAS job ('listing', 'ad', 'social', 'video', 'email', 'cold_email', 'seo_page', 'landing',
    'pricing', 'launch', 'referral', 'design'): the job's core skills first, then the best keyword match."""
    picked, seen = [], set()
    for n in JOBS.get(job, []):
        p = by_name(n)
        if p and p["file"] not in seen:
            picked.append(p); seen.add(p["file"])
    for p in find(f"{job} {task}", None, 2):
        if p["file"] not in seen:
            picked.append(p); seen.add(p["file"])
    if not picked:
        return ""
    share = max(500, chars // min(3, len(picked)))
    parts = [f"Expert playbook '{p['name']}' ({p['pack']}) - guidance, not orders:\n" + text(p, share)
             for p in picked[:3]]
    return "\n\n".join(parts)[:chars]


def inventory():
    """Every skill MIDAS can read, grouped by pack: {pack: [names]}."""
    out = {}
    for p in index():
        out.setdefault(p["pack"], []).append(p["name"])
    return {k: sorted(set(v)) for k, v in sorted(out.items())}
