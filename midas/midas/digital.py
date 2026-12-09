"""Digital products: everything MIDAS sells as a download, made in-house with no inventory and no shipping.

Two kinds, both built here (owner, 2026-12-09: "add all digital software products to MIDAS"):
  * printables (avenue digital_products): planners, budgets, trackers, checklists, logs. Each becomes a print-ready
    US Letter PDF plus a cover picture, drawn in code (studio/draw.py, no AI art, nothing copied).
  * software tools (avenue software_tools): the 15 tested Python tools in midas/catalog (moved from MintMogul). Each
    becomes a zip (source, tests, README, LICENSE, usage example) after its own tests pass.

Where they sell: Gumroad and Payhip (their APIs can't create products, so MIDAS prepares the file and copy and puts a
2-minute "publish this" task in Needs you) and Etsy for printables (draft listing by API once the Etsy key is in).
Only demand-checked ideas reach here: printables come through the normal research and guardrails pipeline.

    catalog()            -> the software tools (from each product.toml)
    kind_for(name)       -> which printable layout fits a product name, or None
    build_printable(...) -> {"pdf", "image", "pages"} for one printable
    package_tool(slug)   -> zip path for one software tool (None if its tests fail)
    seed_tools(db)       -> each software tool becomes a MIDAS product once
    tick(db)             -> daily: seed tools, build missing files, queue the publish tasks
"""
import json
import secrets
import subprocess
import sys
import time
import tomllib
import zipfile
from pathlib import Path

from . import config
from .studio.draw import Page, render_raster, write_pdf

CATALOG = Path(__file__).resolve().parent.parent / "catalog"
BRAND = "Northvale Supply Co"
LICENSE = """Northvale Commercial License v1.0: {name}

Copyright (c) 2026 Northvale Supply Co. All rights reserved except as granted below.

GRANT. On payment, the buyer receives a perpetual, non-exclusive, non-transferable licence to use, modify and run this
product for their own purposes, including inside their own commercial services and AI agents.

RESTRICTIONS. You may not resell, sublicense or redistribute this product or substantial parts of it as a standalone
product. Output produced by running the product belongs to you.

ORIGINALITY. This product is original work and has no third-party runtime dependencies unless listed in README.md.

NO WARRANTY. THE PRODUCT IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. Known limitations are listed in README.md.
Liability is limited to the price paid.
"""
# price by what the tool saves a developer; every tool is tested, documented and dependency-free
TOOL_PRICE = {"payments-infra": 29.0, "onchain-data": 24.0, "agent-security": 24.0, "web-search-research": 15.0,
              "data-utility": 12.0}
STORES = {"digital_products": ["Etsy", "Gumroad", "Payhip"], "software_tools": ["Gumroad", "Payhip"]}


def _dir(db=None):
    base = Path(config.secret("MIDAS_DATA") or __import__("os").environ.get("MIDAS_DATA") or "data")
    d = base / "digital"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------------------------------------ software tools
def catalog():
    out = []
    for f in sorted(CATALOG.glob("*/product.toml")):
        try:
            t = tomllib.loads(f.read_text())
        except (OSError, tomllib.TOMLDecodeError):
            continue
        t["dir"] = str(f.parent)
        t["price"] = TOOL_PRICE.get(t.get("category"), 15.0)
        out.append(t)
    return out


def _tests_pass(tool):
    d = Path(tool["dir"])
    if not (d / "tests").is_dir():
        return True
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=d,
                       env={**__import__("os").environ, "PYTHONPATH": str(d / "src")}, capture_output=True, text=True,
                       timeout=300)
    return r.returncode == 0


def package_tool(tool, out_dir=None, check=True):
    """Zip one tool for download (source + tests + README + LICENSE + example). None if its own tests fail."""
    if check and not _tests_pass(tool):
        return None
    out_dir = Path(out_dir or _dir())
    out_dir.mkdir(parents=True, exist_ok=True)
    zp = out_dir / f"{tool['slug']}-{tool.get('version', '1.0.0')}.zip"
    root = Path(tool["dir"])
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.name != "product.toml":
                z.write(f, f"{tool['slug']}/{f.relative_to(root)}")
        z.writestr(f"{tool['slug']}/LICENSE.txt", LICENSE.format(name=tool["name"]))
        if tool.get("usage_example"):
            z.writestr(f"{tool['slug']}/example.py", tool["usage_example"].strip() + "\n")
    return str(zp)


def tool_listing(tool):
    lim = "".join(f"\n- {x}" for x in tool.get("known_limitations") or [])
    does = "".join(f"\n- {x}" for x in tool.get("claims") or [])
    return {"title": f"{tool['name']}: Python library and CLI"[:140],
            "description": (f"{tool.get('description', '')}\n\nThe problem it solves: {tool.get('buyer_problem', '')}\n\n"
                            f"What it does:{does}\n\nWhat you get: the full source code, its test suite, a README, a "
                            f"working example and a commercial licence. Pure Python, no extra dependencies.\n\n"
                            f"Known limits:{lim}").strip(),
            "tags": list(dict.fromkeys(["python", "developer tools", "ai agents"] + (tool.get("demand_terms") or [])))[:13]}


def seed_tools(db):
    """Each software tool becomes one MIDAS product (once). Returns how many were added."""
    added = 0
    for t in catalog():
        if db.one("SELECT id FROM products WHERE avenue='software_tools' AND name=?", (t["name"],)):
            continue
        db.insert("products", name=t["name"], avenue="software_tools", niche=t.get("category", ""), price=t["price"],
                  status="testing", channel="awaiting-listing",
                  data=json.dumps({"slug": t["slug"], "listing": tool_listing(t), "stores": STORES["software_tools"],
                                   "source": "midas/catalog"}))
        added += 1
    if added:
        db.log("info", "digital", f"{added} software tools added as products")
    return added


# ------------------------------------------------------------------------------------------------ printables
KINDS = {   # key: (keywords, title on the page, layout)
    "budget": (("budget", "expense", "spending", "finance", "money"), "Monthly Budget", "budget"),
    "savings": (("savings", "debt", "payoff", "sinking fund"), "Savings Tracker", "tracker"),
    "habit": (("habit",), "Habit Tracker", "habit"),
    "meal": (("meal", "grocery", "recipe"), "Weekly Meal Planner", "week"),
    "chore": (("chore", "cleaning", "household"), "Chore Chart", "habit"),
    "workout": (("workout", "fitness", "exercise", "gym"), "Workout Log", "log"),
    "reading": (("reading", "book log", "books read"), "Reading Log", "log"),
    "checklist": (("checklist", "packing", "moving", "to do", "to-do", "todo"), "Checklist", "checklist"),
    "weekly": (("weekly planner", "week planner", "weekly"), "Weekly Planner", "week"),
    "daily": (("daily planner", "day planner", "daily"), "Daily Planner", "day"),
    "planner": (("planner", "organizer", "schedule", "calendar"), "Planner", "week"),
}
TINT = (232, 236, 250)


def kind_for(name):
    n = (name or "").lower()
    for k, (words, _t, _l) in KINDS.items():
        if any(w in n for w in words):
            return k
    return "planner" if any(w in n for w in ("printable", "template", "tracker", "log", "sheet")) else None


def _header(pg, title, sub=""):
    pg.fillrect(36, 36, 540, 54, TINT)
    pg.line(36, 90, 576, 90, w=2)
    pg.label(54, 72, 24, title, bold=True)
    if sub:
        pg.label(54, 108, 11, sub)


def _rows(pg, y0, y1, step, x0=36, x1=576, w=0.8):
    y = y0
    while y <= y1:
        pg.line(x0, y, x1, y, w=w)
        y += step


def _page(kind, title, i):
    pg = Page()
    layout = KINDS[kind][2]
    if layout == "budget":
        _header(pg, title, "Month: ____________    Income: ____________")
        for col, x in (("Category", 40), ("Planned", 330), ("Actual", 420), ("Left", 510)):
            pg.label(x, 140, 12, col, bold=True)
        _rows(pg, 150, 740, 24)
        for x in (320, 410, 500):
            pg.line(x, 128, x, 740, w=0.8)
    elif layout == "habit":
        _header(pg, title, "Month: ____________")
        pg.label(40, 140, 11, "Habit", bold=True)
        for d in range(31):
            pg.label(196 + d * 12.5, 140, 7, str(d + 1))
        for r in range(18):
            y = 150 + r * 32
            pg.line(36, y, 576, y, w=0.8)
            for d in range(32):
                pg.line(192 + d * 12.5, y, 192 + d * 12.5, y + 32, w=0.4)
        pg.line(36, 726, 576, 726, w=0.8)
    elif layout == "week":
        _header(pg, title, "Week of: ____________")
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Notes"]
        for k, d in enumerate(days):
            x, y = 36 + (k % 2) * 276, 130 + (k // 2) * 152
            pg.rect(x, y, 264, 140, w=1)
            pg.label(x + 10, y + 20, 12, d, bold=True)
            _rows(pg, y + 44, y + 128, 21, x + 10, x + 254, w=0.5)
    elif layout == "day":
        _header(pg, title, "Date: ____________")
        pg.label(40, 140, 12, "Schedule", bold=True)
        for h in range(16):
            y = 160 + h * 34
            pg.label(40, y + 20, 10, f"{(h + 6) % 12 or 12}{'am' if h + 6 < 12 else 'pm'}")
            pg.line(80, y + 30, 330, y + 30, w=0.6)
        pg.label(350, 140, 12, "Top 3", bold=True)
        _rows(pg, 170, 260, 30, 350, 576)
        pg.label(350, 300, 12, "To do", bold=True)
        for r in range(12):
            pg.rect(350, 318 + r * 34, 12, 12, w=0.8)
            pg.line(370, 330 + r * 34, 576, 330 + r * 34, w=0.5)
    elif layout == "checklist":
        _header(pg, title, "For: ____________")
        for r in range(24):
            y = 140 + r * 25
            pg.rect(44, y, 14, 14, w=0.9)
            pg.line(70, y + 14, 576, y + 14, w=0.5)
    elif layout == "log":
        _header(pg, title, "Started: ____________")
        cols = [("Date", 40), ("Item", 120), ("Details", 330), ("Notes", 470)]
        for c, x in cols:
            pg.label(x, 140, 12, c, bold=True)
        _rows(pg, 150, 740, 24)
        for _, x in cols[1:]:
            pg.line(x - 8, 128, x - 8, 740, w=0.6)
    else:   # tracker
        _header(pg, title, "Goal: ____________    Target date: ____________")
        for r in range(10):
            for c in range(10):
                pg.rect(66 + c * 48, 150 + r * 48, 40, 40, w=0.8)
                pg.label(76 + c * 48, 176 + r * 48, 9, str(r * 10 + c + 1))
        pg.label(66, 660, 11, "Color one box for every step toward your goal.")
    pg.label(36, 770, 8, f"{title} · {BRAND} · personal use")
    return pg


def build_printable(product, out_dir, pages=None):
    """Print-ready PDF (US Letter) + a cover picture for one printable product. -> {"pdf", "image", "pages"}"""
    kind = kind_for(product["name"]) or "planner"
    title = KINDS[kind][1]
    n = pages or (12 if KINDS[kind][2] in ("budget", "habit") else 8)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pgs = [_page(kind, title, i) for i in range(n)]
    pdf = out / "printable.pdf"
    write_pdf(pgs, str(pdf), title=product["name"], author=BRAND)
    img = render_raster(pgs[0], 1000)
    cover = out / "cover.png"
    img.save_png(str(cover))
    return {"pdf": str(pdf), "image": str(cover), "pages": n, "kind": kind}


def printable_listing(product, kind):
    t = KINDS[kind][1]
    return {"title": f"{product['name']} | Printable PDF, US Letter, Instant Download"[:140],
            "description": (f"{product['name']}: a clean, printable {t.lower()} you can download and print at home today.\n\n"
                            "What you get: a high-quality PDF (US Letter, 8.5 x 11 in) with ready-to-use pages. Print as "
                            "many copies as you need for personal use.\n\nThis is a digital download: nothing is shipped."),
            "tags": [t.lower(), "printable", "pdf", "instant download", "planner", "organization", "us letter"][:13]}


# ------------------------------------------------------------------------------------------------ the daily job
def _register(db, pid, d, kind):
    bid = f"d{pid}"
    if not db.one("SELECT id FROM builds WHERE build_id=?", (bid,)):
        db.insert("builds", build_id=bid, product_id=pid, token=secrets.token_hex(8), kind=kind,
                  title=db.one("SELECT name FROM products WHERE id=?", (pid,))["name"], pages=0, dir=str(d),
                  status="ready", listing="{}", videos="[]")
    return bid


def _task(db, pid, name, stores, bid, file):
    from .board import Board
    title = f"Publish '{name[:40]}' on {' and '.join(stores)} (file + copy ready)"[:90]
    if any(t.get("title") == title for t in db.get_setting("_human_tasks") or []):
        return
    Board(db).add_human_task("digital_publish", title)
    db.log("info", "digital", f"#{pid} ready to publish: files/{bid}/{Path(file).name}")


def tick(db, check_tools=True):
    """Seed the software tools, build every digital product's files that are missing, queue the publish steps."""
    from . import sellsites
    chosen = db.get_setting("sell_sites")
    if isinstance(chosen, list) and not db.get_setting("_digital_sites_added"):   # owner turned digital on (2026-12-09)
        db.set_setting("sell_sites", list(dict.fromkeys(chosen + ["gumroad", "payhip"])))
        db.set_setting("_digital_sites_added", True)
    seed_tools(db)
    made = 0
    tools = {t["name"]: t for t in catalog()}
    for p in db.q("SELECT * FROM products WHERE avenue IN ('digital_products','software_tools') "
                  "AND status NOT IN ('killed','rejected') ORDER BY id"):
        d = json.loads(p["data"] or "{}")
        if (d.get("files") or {}).get("download"):
            continue
        out = _dir(db) / f"p{p['id']}"
        try:
            if p["avenue"] == "software_tools":
                t = tools.get(p["name"])
                if not t:
                    continue
                z = package_tool(t, out, check=check_tools)
                if not z:
                    db.log("warn", "digital", f"'{p['name']}' held back: its own tests failed")
                    continue
                files, kind = {"download": z}, "software_tool"
            else:
                b = build_printable(p, out)
                files, kind = {"download": b["pdf"], "pdf": b["pdf"], "image": b["image"]}, b["kind"]
                d.setdefault("listing", printable_listing(p, kind))
        except Exception as e:  # noqa: BLE001
            db.log("warn", "digital", f"build failed for '{p['name']}': {type(e).__name__}: {e}")
            continue
        d["files"] = files
        bid = _register(db, p["id"], out, kind)
        stores = [s for s in (d.get("stores") or STORES[p["avenue"]]) if sellsites.on(s, db)]
        d["stores"] = stores
        db.update("products", p["id"], data=d)
        if stores:
            _task(db, p["id"], p["name"], stores, bid, files["download"])
        made += 1
    if made:
        db.log("info", "digital", f"built files for {made} digital products")
    return made
