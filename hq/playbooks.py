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
  ponytail          DietrichGebert/ponytail (MIT, linked repo): lazy senior dev rules - the least code and the fewest
                    tokens that fully do the job; review / audit / debt skills. Every code-writing agent reads it
  caveman           JuliusBrussee/caveman (Apache-2.0, linked repo): terse internal voice, compress skills
                    (hq.tokensaver uses its rules for internal calls only, never customer text)
  nvidia            NVIDIA/skills (Apache-2.0 / CC-BY-4.0), selected: ethos (agent purpose + boundaries),
                    nemotron-policy-generator (content-safety policies), nemotron-speech (TTS / ASR / translation),
                    data-designer (synthetic test data), nemo-retriever + retrieval recipes (embed / rerank search)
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
         "hallmark": VENDOR / "skills-hallmark" / "skills",
         "mattpocock": VENDOR / "skills-for-claude-code" / "mattpocock",   # planning, research, review, handoffs
         "obsidian": VENDOR / "obsidian-skills" / "plugins" / "obsidian" / "skills",   # notes, canvas, clean pages
         "video-watch": VENDOR / "claude-video" / "skills",
         "ponytail": VENDOR / "skills-ponytail" / "skills",
         "caveman": VENDOR / "skills-caveman" / "skills"}            # terse internal voice (hq.tokensaver)          # lazy-senior-dev: least code, fewest tokens                 # learn from a video
WEIGHTS = {}     # skill name -> learned weight from real sales (midas.toolsense.learn fills it)
LAST = {}        # job -> skill names put into the last prompt for that job (stored on products at launch)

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
    "design": ["hallmark", "apple-design", "impeccable", "website-kit"],
    "website": ["website-kit", "hallmark", "apple-design", "seo-audit", "schema", "cro"],
    "design_audit": ["gates", "hallmark", "audit"],
    "plan": ["chief-of-staff", "to-spec", "to-tickets", "wayfinder"],
    "research": ["research", "customer-research", "competitors", "grill-me"],
    "review": ["retro", "grilling", "wait-what", "code-review"],
    "handoff": ["handoff", "writing-for-agents", "writing-shape"],
    "notes": ["obsidian-markdown", "json-canvas", "defuddle", "obsidian-bases"],
    "learn_video": ["watch", "teach"],
    "agent_charter": ["ethos-write", "ethos-explore", "ethos-orchestrate"],
    "safety": ["nemotron-policy-generator"],
    "voice": ["nemotron-speech"],
    "test_data": ["data-designer"],
    "search_index": ["nemo-retriever", "nemotron-retrieval-recipes"],
    "build": ["ponytail", "implement", "diagnosing-bugs"],
    "code_review": ["ponytail-review", "code-review"],
    "code_audit": ["ponytail-audit", "ponytail-debt"],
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


PACK_BONUS = {"marketingskills": 1.5, "impeccable": 1.0, "last30days": 1.0, "remotion": 1.0, "apple-design": 1.0, "hallmark": 1.2, "mattpocock": 0.5, "obsidian": 0.3, "video-watch": 0.5, "ponytail": 1.0, "caveman": 0.3, "nvidia": 0.6, "northvale": 1.5,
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


GUESS = [   # (job, words) first match wins; covers every job so any text gets its skills
    ("cold_email", ("cold email", "outreach", "prospect", "follow-up email")),
    ("email", ("email", "newsletter", "subscriber", "sms")),
    ("ad", ("ad copy", " ads", "ad creative", "campaign", "headline")),
    ("video", ("video", "reel", "shorts", "remotion", "storyboard")),
    ("social", ("caption", "social post", "tiktok", "instagram", "pinterest", "tweet")),
    ("listing", ("listing", "product description", "product title", "etsy", "amazon listing")),
    ("seo_page", ("seo", "keyword", "search volume", "serp", "blog post", "schema")),
    ("design_audit", ("design audit", "audit this page", "slop")),
    ("website", ("website", "web page", "webpage", "homepage", "storefront", "store page", "landing page")),
    ("design", ("design", "landing page", "storefront", "dashboard", "ui ", "layout", "cover", "thumbnail")),
    ("landing", ("conversion", "cro", "checkout", "signup")),
    ("pricing", ("price", "pricing", "discount", "offer", "bundle")),
    ("launch", ("launch", "press", "product hunt")),
    ("referral", ("referral", "affiliate program", "lead magnet")),
    ("retention", ("churn", "repeat customer", "onboarding", "retention")),
    ("research", ("research", "competitor", "trend", "winning product", "supplier", "distributor", "niche",
                  "best seller", "bestseller", "demand")),
    ("measure", ("analytics", "metric", "a/b", "attribution", "roas")),
    ("plan", ("plan", "roadmap", "strategy", "prioritize", "tickets")),
    ("code_review", ("review this code", "review the diff", "code review", "pull request")),
    ("code_audit", ("audit the code", "audit the repo", "tech debt", "shortcut:")),
    ("review", ("review", "retro", "postmortem", "what went wrong")),
    ("handoff", ("handoff", "hand off", "brief the", "instructions for agent")),
    ("notes", ("note", "obsidian", "knowledge base", "canvas")),
    ("learn_video", ("watch this video", "youtube.com", "transcript")),
    ("voice", ("voiceover", "voice over", "text to speech", "tts", "speech to text", "narrat")),
    ("safety", ("content safety", "policy violation", "safe to post", "moderat")),
    ("agent_charter", ("agent purpose", "agent boundaries", "ethos", "charter")),
    ("build", ("code", "bug", "python", "function", "test", "script", "traceback", "skill file", "def ")),
    ("growth", ("growth", "marketing", "grow sales", "more sales")),
]


def guess_job(text):
    t = f" {(text or '').lower()} "
    for job, words in GUESS:
        if any(w in t for w in words):
            return job
    return None


def by_name(name):
    for p in index():
        if p["name"] == name or Path(p["file"]).stem == name or Path(p["file"]).parent.name == name:
            return p
    return None


def for_job(job, task="", chars=2400):
    """Advice for a MIDAS job ('listing', 'ad', 'social', 'video', 'email', 'cold_email', 'seo_page', 'landing',
    'pricing', 'launch', 'referral', 'design'): the job's core skills first, then the best keyword match."""
    picked, seen = [], set()
    core = JOBS.get(job, [])                      # learned order: skills whose products sold best go first
    core = sorted(core, key=lambda n: -WEIGHTS.get(n, 1.0)) if WEIGHTS else core
    for n in core:
        p = by_name(n)
        if p and p["file"] not in seen:
            picked.append(p); seen.add(p["file"])
    for p in find(f"{job} {task}", None, 2):
        if p["file"] not in seen:
            picked.append(p); seen.add(p["file"])
    if not picked:
        return ""
    LAST[job] = [p["name"] for p in picked[:3]]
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
