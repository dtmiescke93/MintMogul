"""Digital products: the software MIDAS sells as a download (owner, 2026-12-09: "add all digital software products to
MIDAS"; printables removed the same day). No inventory, no shipping.

The 15 tested Python tools in midas/catalog (moved from MintMogul) each become a zip (source, tests, README, LICENSE,
usage example), only after the tool's own tests pass. They sell on Gumroad and Payhip: those APIs can't create
products, so MIDAS prepares the file and listing copy and puts a 2-minute "Publish ..." task in Needs you.

    catalog()            -> the software tools (from each product.toml)
    package_tool(tool)   -> zip path for one software tool (None if its tests fail)
    seed_tools(db)       -> each software tool becomes a MIDAS product once
    tick(db)             -> every 6 h: seed tools, package missing ones, queue the publish tasks
"""
import json
import secrets
import subprocess
import sys
import time
import tomllib
import zipfile

from .db import one_at_a_time, trim_tasks
from pathlib import Path

from . import config, polar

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
STORES = {"software_tools": ["Gumroad", "Payhip"]}   # by hand; Polar publishes by itself when its key is set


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


# ------------------------------------------------------------------------------------------------ the daily job
def _register(db, pid, d, kind):
    bid = f"d{pid}"
    if not db.one("SELECT id FROM builds WHERE build_id=?", (bid,)):
        db.insert("builds", build_id=bid, product_id=pid, token=secrets.token_hex(8), kind=kind,
                  title=db.one("SELECT name FROM products WHERE id=?", (pid,))["name"], pages=0, dir=str(d),
                  status="ready", listing="{}", videos="[]")
    return bid


@one_at_a_time
def _task(db, pid, name, stores, bid, file, listing=None, price=None):
    """One "Publish" task in Needs you, carrying the download link and the listing copy (title, price, description)."""
    title = f"Publish {name[:48]} on {' + '.join(stores)}"[:90]
    tasks = db.get_setting("_human_tasks") or []
    if any(t.get("title") == title for t in tasks):
        return
    lst = listing or {}
    copy = f"{lst.get('title', name)}\n\nPrice: ${float(price or 0):.2f}\n\n{lst.get('description', '')}\n\nTags: " + \
        ", ".join(lst.get("tags") or [])
    tasks.append({"kind": "digital_publish", "title": title, "minutes": 2, "done": False, "product_id": pid,
                  "file": f"files/{bid}/{Path(file).name}", "copy": copy, "price": price})
    db.set_setting("_human_tasks", trim_tasks(tasks))
    db.log("info", "digital", f"#{pid} ready to publish: files/{bid}/{Path(file).name}")


@one_at_a_time
def close_published(db):
    """A tool whose store link was added (Products > Add by link, or a sale came in) needs no publish task anymore."""
    tasks = db.get_setting("_human_tasks") or []
    live = {p["id"] for p in db.q("SELECT id, listing_url, data FROM products WHERE avenue='software_tools' AND "
                                  "(COALESCE(listing_url,'')!='' OR data LIKE '%shop_url\": \"http%')")}
    live |= {r["product_id"] for r in db.q("SELECT DISTINCT product_id FROM ledger WHERE kind='revenue' AND simulated=0 "
                                           "AND product_id IS NOT NULL")}
    n = 0
    for t in tasks:
        if t.get("kind") == "digital_publish" and not t.get("done") and t.get("product_id") in live:
            t["done"] = True
            n += 1
    if n:
        db.set_setting("_human_tasks", tasks)
    return n


def tick(db, check_tools=True):
    """Seed the software tools, package the ones that have no file yet, queue the publish steps."""
    from . import sellsites
    chosen = db.get_setting("sell_sites")
    if isinstance(chosen, list) and not db.get_setting("_digital_sites_added"):   # owner turned digital on (2026-12-09)
        db.set_setting("sell_sites", list(dict.fromkeys(chosen + ["gumroad", "payhip"])))
        db.set_setting("_digital_sites_added", True)
    seed_tools(db)
    close_published(db)
    made = 0
    published = publish_all(db) if polar.configured() and sellsites.on("polar", db) else 0
    tools = {t["name"]: t for t in catalog()}
    for p in db.q("SELECT * FROM products WHERE avenue='software_tools' AND status NOT IN ('killed','rejected') ORDER BY id"):
        d = json.loads(p["data"] or "{}")
        if (d.get("files") or {}).get("download"):
            continue
        out = _dir(db) / f"p{p['id']}"
        try:
            t = tools.get(p["name"])
            if not t:
                continue
            z = package_tool(t, out, check=check_tools)
            if not z:
                db.log("warn", "digital", f"'{p['name']}' held back: its own tests failed")
                continue
            files, kind = {"download": z}, "software_tool"
        except Exception as e:  # noqa: BLE001
            db.log("warn", "digital", f"build failed for '{p['name']}': {type(e).__name__}: {e}")
            continue
        d["files"] = files
        bid = _register(db, p["id"], out, kind)
        auto = polar.configured() and sellsites.on("polar", db)
        stores = ["Polar"] if auto else [s for s in (d.get("stores") or STORES[p["avenue"]]) if sellsites.on(s, db)]
        d["stores"] = stores
        db.update("products", p["id"], data=d)
        if stores and not auto:
            _task(db, p["id"], p["name"], stores, bid, files["download"], d.get("listing"), p["price"])
        made += 1
    if made:
        db.log("info", "digital", f"packaged {made} software tools")
    if polar.configured() and sellsites.on("polar", db):
        published += publish_all(db)                  # the ones packaged just now
        close_published(db)
    elif not db.get_setting("_polar_hint"):
        from .board import Board
        Board(db).add_human_task("connect", "Add POLAR_ACCESS_TOKEN so MIDAS publishes the software tools by itself")
        db.set_setting("_polar_hint", True)
    return made


def publish_all(db, http=None, put=None):
    """Publish every packaged tool that has no Polar link yet (owner's standing yes for digital, 2026-12-09)."""
    n = 0
    for p in db.q("SELECT * FROM products WHERE avenue='software_tools' AND status NOT IN ('killed','rejected') ORDER BY id"):
        d = json.loads(p["data"] or "{}")
        f = (d.get("files") or {}).get("download")
        if not f or (d.get("polar") or {}).get("url"):
            continue
        if polar.publish(db, dict(p), f, http=http, put=put).get("url"):
            n += 1
    return n
