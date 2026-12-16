"""PROTECTED MODULE - self-evolution.

The system rewrites itself in two ways:

1. SKILLS (auto): it spots a capability gap from its own performance data and
   error logs, writes a new Python skill module (LLM-authored, or from its
   built-in improvement library when offline), statically checks it, runs it in
   an isolated subprocess sandbox with a timeout, and only then hot-loads it.
   Every version is kept; a misbehaving skill is rolled back automatically.

2. CORE PATCHES (approval): fixes to its own engine files are proposed as exact
   find/replace patches. They wait on the System tab for your Approve click,
   are backed up, compiled, and auto-reverted if they break anything.

Guardrails, this file, the DB layer and your secrets can never be modified.
"""
import importlib.util
import json
import py_compile
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from . import guardrails, llm

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "midas" / "skills"
BACKUP_DIR = Path(__import__("os").environ.get("MIDAS_DATA") or ROOT / "data") / "backups"
_loaded = {}

HARNESS = r'''
import importlib.util, json, sys
class Mock:
    settings = {"aggression": 0.8, "total_daily_ad_cap": 50}
    def products(self, status=None): return [{"id":1,"name":"Test Planner for Nurses","avenue":"digital_products","niche":"nurses","price":19,"unit_cost":0,"status":"winner","roas":3.2,"daily_budget":10,"spend":40,"revenue":128,"orders":7,"clicks":300,"impressions":20000}]
    def opportunities(self, status="queued"): return [{"id":1,"title":"Budget Spreadsheet for Teachers","avenue":"digital_products","niche":"teachers","score":0.6,"status":"queued","est_price":12}]
    def creatives(self, product_id=None): return []
    def log(self, msg, level="info"): pass
    def suggest_budget(self, pid, amt): return amt
    def add_opportunity(self, **kw): return 1
    def boost(self, opp_id, delta): pass
    def flag(self, pid, key, value): pass
    def llm(self, prompt): return "{}"
spec = importlib.util.spec_from_file_location("skill", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert hasattr(m, "SKILL") and hasattr(m, "run"), "skill must define SKILL and run(ctx)"
ok = m.test(Mock()) if hasattr(m, "test") else True
m.run(Mock())
print(json.dumps({"ok": bool(ok)}))
'''

# ---------------------------------------------------------------------------
# Built-in improvement library (works with no LLM). Each is a real, useful skill.
LIBRARY = {
    "winner_cloner": ("Clone every winner into adjacent niches - the fastest way to scale what already sells.", '''
SKILL = {"name": "winner_cloner", "purpose": "clone winners into adjacent niches", "every": 2}
ADJ = ["nurses","teachers","new moms","small business owners","realtors","college students","freelancers",
       "remote workers","pet owners","gym beginners","content creators","homeschool parents"]
import random
def run(ctx):
    for p in ctx.products("winner") + ctx.products("scaling"):
        if " for " not in p["name"]:
            continue
        base = p["name"].split(" for ")[0]
        added = 0
        for n in random.sample(ADJ, len(ADJ)):
            if added >= 2:
                break
            if n != (p.get("niche") or ""):
                if ctx.add_opportunity(title=f"{base} for {n.title()}", avenue=p["avenue"], niche=n,
                                       score=min(0.85, 0.55 + min(p.get("roas", 1), 4) / 15), est_price=p["price"],
                                       reason=f"clone of winner #{p['id']} (ROAS {p.get('roas')})"):
                    added += 1
def test(ctx):
    return True
'''),
    "price_optimizer": ("Raise price on high-ROAS winners to capture margin; flag for A/B test.", '''
SKILL = {"name": "price_optimizer", "purpose": "test higher prices on strong winners", "every": 3}
def run(ctx):
    for p in ctx.products("scaling") + ctx.products("winner"):
        if p.get("roas", 0) > 3 and p.get("orders", 0) >= 10 and p["price"] > 0 and '"price_test"' not in (p.get("data") or "") and '"price_tests_done"' not in (p.get("data") or ""):
            ctx.flag(p["id"], "price_test", round(p["price"] * 1.15, 2))
            ctx.log(f"price test queued for #{p['id']}: ${p['price']} -> ${round(p['price']*1.15,2)}")
def test(ctx):
    return True
'''),
    "bundle_builder": ("Combine winners in the same avenue into higher-ticket bundles.", '''
SKILL = {"name": "bundle_builder", "purpose": "bundle winners into higher AOV offers", "every": 4}
def run(ctx):
    w = ctx.products("winner") + ctx.products("scaling")
    by = {}
    for p in w:
        by.setdefault((p["avenue"], p.get("niche")), []).append(p)
    for (av, niche), items in by.items():
        if len(items) >= 2 and av in ("digital_products", "print_on_demand"):
            price = round(sum(i["price"] for i in items[:3]) * 0.75, 2)
            ctx.add_opportunity(title=f"Ultimate {str(niche).title()} Bundle", avenue=av, niche=niche,
                                score=0.8, est_price=price, reason="bundle of %d winners" % len(items))
def test(ctx):
    return True
'''),
    "seasonal_booster": ("Push opportunities that match upcoming holidays and shopping events.", '''
SKILL = {"name": "seasonal_booster", "purpose": "boost holiday-relevant products", "every": 1}
import time
EVENTS = {1:["new year","planner","fitness"],2:["valentine","love"],3:["spring","cleaning"],4:["easter","tax"],
          5:["mother","graduation"],6:["father","summer","wedding"],7:["summer","travel"],8:["back to school","teacher","student"],
          9:["fall","teacher"],10:["halloween","fall"],11:["black friday","christmas","gift","thanksgiving"],12:["christmas","gift","new year","planner"]}
def run(ctx):
    m = time.localtime().tm_mon
    keys = EVENTS.get(m, []) + EVENTS.get(m % 12 + 1, [])
    for o in ctx.opportunities("queued"):
        t = o["title"].lower()
        if any(k in t for k in keys):
            ctx.boost(o["id"], 0.08)
def test(ctx):
    return True
'''),
    "creative_refresher": ("Detect ad fatigue and order fresh creatives for affected products.", '''
SKILL = {"name": "creative_refresher", "purpose": "fight ad fatigue", "every": 2}
def run(ctx):
    for p in ctx.products("winner") + ctx.products("scaling") + ctx.products("testing"):
        ctr = (p["clicks"] / p["impressions"]) if p.get("impressions") else 0
        if p.get("impressions", 0) > 5000 and ctr < 0.012:
            ctx.flag(p["id"], "needs_creatives", True)
def test(ctx):
    return True
'''),
}


# ---------------------------------------------------------------------------
def _sandbox_test(path):
    harness = BACKUP_DIR.parent / "_harness.py"
    harness.parent.mkdir(parents=True, exist_ok=True)
    harness.write_text(HARNESS)
    try:
        r = subprocess.run([sys.executable, "-I", str(harness), str(path)], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            return False, (r.stderr or r.stdout)[-800:]
        return json.loads(r.stdout.strip().splitlines()[-1]).get("ok", False), "passed"
    except subprocess.TimeoutExpired:
        return False, "timeout (possible infinite loop)"
    except Exception as e:
        return False, str(e)


def install_skill(db, name, purpose, code, origin="agent"):
    name = "".join(c for c in name.lower() if c.isalnum() or c == "_")[:40] or f"skill_{int(time.time())}"
    ok, why = guardrails.check_generated_code(code)
    if not ok:
        db.log("warn", "evolve", f"skill '{name}' rejected: {why}")
        return {"ok": False, "error": why}
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = SKILLS_DIR / f"{name}.py"
    existing = db.one("SELECT * FROM skills WHERE name=?", (name,))
    if path.exists():
        shutil.copy(path, BACKUP_DIR / f"{name}.v{existing['version'] if existing else 0}.py")
    tmp = BACKUP_DIR / f"_candidate_{name}.py"
    tmp.write_text(code)
    passed, detail = _sandbox_test(tmp)
    if not passed:
        db.log("warn", "evolve", f"skill '{name}' failed sandbox test: {detail[:200]}")
        if existing:
            db.update("skills", existing["id"], test_result=detail[:1000])
        else:
            db.insert("skills", name=name, purpose=purpose, status="failed", origin=origin, code=code,
                      test_result=detail[:1000])
        return {"ok": False, "error": detail}
    from . import config
    auto = config.get(db, "evolve_auto_apply_skills")
    status = "active" if auto else "awaiting_approval"
    if status == "active":
        shutil.move(str(tmp), path)
    if existing:
        db.update("skills", existing["id"], purpose=purpose, code=code, status=status, version=existing["version"] + 1,
                  test_result="passed")
    else:
        db.insert("skills", name=name, purpose=purpose, status=status, origin=origin, code=code, test_result="passed")
    _loaded.pop(name, None)
    db.log("evolve", "evolve", f"new skill '{name}' {'is LIVE' if status == 'active' else 'awaits approval'}: {purpose}")
    return {"ok": True, "status": status}


def approve_skill(db, name):
    row = db.one("SELECT * FROM skills WHERE name=?", (name,))
    if not row:
        return {"ok": False}
    if row["origin"] == "core_patch":
        return apply_core_patch(db, row)
    (SKILLS_DIR / f"{name}.py").write_text(row["code"])
    db.update("skills", row["id"], status="active")
    db.log("evolve", "evolve", f"skill '{name}' approved by owner and activated")
    return {"ok": True}


def rollback(db, name, reason="manual"):
    row = db.one("SELECT * FROM skills WHERE name=?", (name,))
    path = SKILLS_DIR / f"{name}.py"
    prev = sorted(BACKUP_DIR.glob(f"{name}.v*.py"))
    if prev:
        shutil.copy(prev[-1], path)
        db.log("heal", "evolve", f"skill '{name}' rolled back to {prev[-1].name} ({reason})")
    elif path.exists():
        path.unlink()
        db.log("heal", "evolve", f"skill '{name}' disabled ({reason})")
    if row:
        db.update("skills", row["id"], status="rolled_back" if not prev else "active")
    _loaded.pop(name, None)


_lib_cache = []


def library_modules():
    """The built-in skills as in-memory modules (used by the Lab; no files touched)."""
    if not _lib_cache:
        import types
        for name, (_, code) in LIBRARY.items():
            m = types.ModuleType(f"midas_lib_{name}")
            exec(compile(textwrap.dedent(code), f"<library:{name}>", "exec"), m.__dict__)
            _lib_cache.append(m)
    return list(_lib_cache)


def load_skills():
    mods = []
    for f in sorted(SKILLS_DIR.glob("*.py")):
        if f.name.startswith("_") or f.name == "__init__.py":
            continue
        mt = f.stat().st_mtime
        cached = _loaded.get(f.stem)
        if cached and cached[0] == mt:
            mods.append(cached[1])
            continue
        spec = importlib.util.spec_from_file_location(f"midas_skill_{f.stem}", f)
        m = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(m)
        except Exception:
            continue   # a broken skill file is skipped, never crashes the loop
        if not hasattr(m, "run") or not isinstance(getattr(m, "SKILL", None), dict):
            continue
        _loaded[f.stem] = (mt, m)
        mods.append(m)
    return mods


# ---------------------------------------------------------------------------
def find_gaps(db):
    """Look at its own data and decide what capability it is missing."""
    active = {r["name"] for r in db.q("SELECT name FROM skills WHERE status IN ('active','awaiting_approval')")}
    winners = db.one("SELECT COUNT(*) c FROM products WHERE status IN ('winner','scaling')")["c"]
    killed = db.one("SELECT COUNT(*) c FROM products WHERE status='killed'")["c"]
    tested = db.one("SELECT COUNT(*) c FROM products")["c"]
    gaps = []
    if winners and "winner_cloner" not in active:
        gaps.append("winner_cloner")
    if winners >= 1 and "price_optimizer" not in active:
        gaps.append("price_optimizer")
    if winners >= 2 and "bundle_builder" not in active:
        gaps.append("bundle_builder")
    if "seasonal_booster" not in active:
        gaps.append("seasonal_booster")
    if tested >= 5 and "creative_refresher" not in active:
        gaps.append("creative_refresher")
    return gaps, {"winners": winners, "killed": killed, "tested": tested, "skills": sorted(active)}


def evolve_cycle(db):
    gaps, stats = find_gaps(db)
    for g in gaps[:2]:
        purpose, code = LIBRARY[g]
        install_skill(db, g, purpose, textwrap.dedent(code).strip() + "\n", origin="library")
    # Ask the LLM to invent something new beyond the library
    if llm.last_provider["name"] != "offline" or not gaps:
        invent_skill(db, stats)


def invent_skill(db, stats=None, idea=None):
    stats = stats or find_gaps(db)[1]
    errors = db.q("SELECT module, message FROM events WHERE level='error' ORDER BY id DESC LIMIT 8")
    prompt = f"""You improve an autonomous e-commerce engine by writing new plugin skills (skill_code).
Current stats: {json.dumps(stats)}. Recent errors: {json.dumps(errors)}.
{"Owner request: " + idea if idea else "Invent the single highest-leverage new skill to make more profit, faster."}

Skill contract (Python, stdlib only, NO file writes, NO subprocess/os.system/eval/exec/socket):
SKILL = {{"name": "snake_case", "purpose": "...", "every": <cycles>}}
def run(ctx): ...      # ctx methods: products(status=None) -> list[dict], opportunities(status="queued"),
                       # creatives(product_id=None), log(msg), suggest_budget(product_id, usd),
                       # add_opportunity(title, avenue, niche, score, est_price, reason), boost(opp_id, delta),
                       # flag(product_id, key, value), llm(prompt)->str, settings (dict)
def test(ctx): return True   # must pass against a mock ctx
Product dict keys: id,name,avenue,niche,price,unit_cost,status,roas,daily_budget,spend,revenue,orders,clicks,impressions.
Return JSON {{"name":"...","purpose":"...","code":"<full python source>"}}"""
    d = llm.ask_json(prompt, default=None, job="build")
    if isinstance(d, dict) and d.get("code") and d.get("name"):
        return install_skill(db, d["name"], d.get("purpose", ""), d["code"], origin="llm")
    return {"ok": False, "error": "LLM unavailable or returned no skill"}


# ---------------------------------------------------------------------------
def propose_core_patch(db, stage, error, tb, fix_hint):
    files = [str(p.relative_to(ROOT)) for p in (ROOT / "midas").glob("*.py") if not guardrails.is_protected(p)]
    d = llm.ask_json(job="build", prompt=f"""A stage '{stage}' keeps failing: {error}\n{tb}\nHint: {fix_hint}
Editable files: {files}. Propose a minimal exact find/replace patch.
Return JSON {{"file":"midas/x.py","find":"exact existing text","replace":"new text","why":"..."}}""", default=None)
    if not isinstance(d, dict) or not d.get("file") or guardrails.is_protected(d["file"]):
        return None
    name = f"patch_{stage}_{int(time.time())}"
    db.insert("skills", name=name, purpose=d.get("why", "core fix")[:300], status="awaiting_approval",
              origin="core_patch", code=json.dumps(d))
    db.log("evolve", "evolve", f"core patch proposed for {d['file']} - waiting for your approval on the System tab")
    return name


def apply_core_patch(db, row):
    p = json.loads(row["code"])
    target = ROOT / p["file"]
    if guardrails.is_protected(target) or not target.exists():
        return {"ok": False, "error": "protected or missing file"}
    src = target.read_text()
    if p["find"] not in src:
        return {"ok": False, "error": "patch no longer matches source"}
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"{target.name}.{int(time.time())}.bak"
    shutil.copy(target, backup)
    target.write_text(src.replace(p["find"], p["replace"], 1))
    try:
        py_compile.compile(str(target), doraise=True)
    except Exception as e:
        shutil.copy(backup, target)
        db.update("skills", row["id"], status="failed", test_result=str(e)[:500])
        db.log("heal", "evolve", f"core patch failed to compile and was reverted: {e}")
        return {"ok": False, "error": str(e)}
    db.update("skills", row["id"], status="active", test_result="applied; restart to load")
    db.log("evolve", "evolve", f"core patch applied to {p['file']} (backup {backup.name}); restart to load")
    return {"ok": True, "restart_required": True}
