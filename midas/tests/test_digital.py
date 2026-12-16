"""Digital products: the software tools from the catalog are packaged and queued for publishing (no printables)."""
import json
import zipfile

from midas import digital, sellsites
from midas.db import DB


def test_catalog_has_every_software_tool_with_a_price_and_listing():
    cat = digital.catalog()
    assert len(cat) == 15 and all(t["price"] >= 12 for t in cat)
    lst = digital.tool_listing(cat[0])
    assert lst["title"] and "source code" in lst["description"] and len(lst["tags"]) <= 13
    assert all("mintmogul" not in json.dumps({k: v for k, v in t.items() if k != "dir"}).lower() for t in cat)


def test_tool_zip_has_source_tests_and_licence(tmp_path):
    t = next(t for t in digital.catalog() if t["slug"] == "json-repair-guard")
    z = digital.package_tool(t, tmp_path, check=False)
    names = zipfile.ZipFile(z).namelist()
    assert "json-repair-guard/LICENSE.txt" in names and any(n.startswith("json-repair-guard/src/") for n in names)
    assert any("/tests/" in n for n in names) and not any("product.toml" in n for n in names)
    assert "Northvale" in zipfile.ZipFile(z).read("json-repair-guard/LICENSE.txt").decode()



def test_tick_seeds_tools_builds_files_and_asks_owner_to_publish(tmp_path, monkeypatch):
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    db = DB(str(tmp_path / "d.db"), quiet=True)
    db.set_setting("sell_sites", ["walmart", "amazon", "ebay", "etsy"])
    planner = db.insert("products", name="Weekly Meal Planner Printable", avenue="digital_products", price=4.99, status="testing")
    made = digital.tick(db, check_tools=False)
    assert made == 15 and sellsites.on("Gumroad", db)                      # the 15 tools; printables are gone
    pid = db.one("SELECT id FROM products WHERE avenue='software_tools' ORDER BY id LIMIT 1")["id"]
    d = json.loads(db.one("SELECT data FROM products WHERE id=?", (pid,))["data"])
    assert d["files"]["download"].endswith(".zip") and d["stores"] == ["Gumroad", "Payhip"]
    assert "files" not in json.loads(db.one("SELECT data FROM products WHERE id=?", (planner,))["data"] or "{}")
    tasks = [t["title"] for t in db.get_setting("_human_tasks") if t["kind"] == "digital_publish"]
    assert len(tasks) == 15 and all("Gumroad + Payhip" in t for t in tasks)
    assert any("POLAR_ACCESS_TOKEN" in t["title"] for t in db.get_setting("_human_tasks"))     # how to make it automatic
    assert digital.tick(db, check_tools=False) == 0 and len(db.get_setting("_human_tasks")) == 16   # nothing twice
    assert db.one("SELECT dir FROM builds WHERE build_id=?", (f"d{pid}",))["dir"]                    # owner download link


def test_heavy_jobs_run_once_in_their_own_central_time_slots(tmp_path):
    """Owner 2026-12-09: minimize CPU. Each heavy job has its own hours, once per slot, never every cycle."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from midas import engine as E
    db = DB(str(tmp_path / "e.db"), quiet=True)
    eng = E.Engine(db=db, seed=1)
    at = lambda d, h: datetime(2026, 12, d, h, 5, tzinfo=ZoneInfo("America/Chicago")).timestamp()  # noqa: E731
    assert not eng._slot("restock_scan", (3, 9, 15, 21), now=at(9, 2))          # before the first slot
    assert eng._slot("restock_scan", (3, 9, 15, 21), now=at(9, 3))
    assert not eng._slot("restock_scan", (3, 9, 15, 21), now=at(9, 4))          # once per slot
    assert eng._slot("restock_scan", (3, 9, 15, 21), now=at(9, 10))             # a missed slot runs at the next check
    assert not eng._slot("distributor_scouts", (2,), weekday=6, now=at(9, 3))   # Wednesday: not its day
    assert eng._slot("distributor_scouts", (2,), weekday=6, now=at(13, 3))      # Sunday


def test_publish_loop_task_link_closes_it_and_sales_land_on_the_tool(tmp_path, monkeypatch):
    """Packaged tool -> Needs you task with file + copy -> owner pastes the Gumroad link -> task closes ->
    the product shows as listed on Gumroad (console + Brain) -> a Gumroad sale lands on that tool."""
    from midas import config, hub, linkdrop, sales_sync
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    monkeypatch.delenv("GUMROAD_TOKEN", raising=False)
    db = DB(str(tmp_path / "l.db"), quiet=True)
    digital.tick(db, check_tools=False)
    tool = db.one("SELECT id, name, data FROM products WHERE avenue='software_tools' AND name='JSON Repair Guard'")
    task = next(t for t in hub._needs(db) if "JSON Repair Guard" in t["title"])
    assert task["file"].startswith(f"files/d{tool['id']}/") and task["file"].endswith(".zip")
    assert "Price: $12.00" in task["copy"] and "source code" in task["copy"]
    item = next(i for i in hub.products(db)["items"] if i["name"] == "JSON Repair Guard")
    assert item["status"] == "Ready to publish" and {l["store"] for l in item["listed"]} == {"Gumroad", "Payhip"}
    st = {s["store"]: s for s in hub.stores(db)}
    assert "Gumroad" in st and "Payhip" in st and "ready to publish" in st["Gumroad"]["status"]
    r = linkdrop.add(db, "https://northvale.gumroad.com/l/jsonrepair", kind="mine", title="JSON Repair Guard", ask=lambda p: {})
    assert r["ok"] and r["product_id"] == tool["id"]
    assert not any("JSON Repair Guard" in t["title"] for t in hub._needs(db))          # task closed by the link
    sales_sync.sync_gumroad(db, [{"id": "g1", "product_name": "Renamed on Gumroad", "product_permalink": "jsonrepair",
                                  "price": 1200}])
    assert db.one("SELECT product_id FROM ledger WHERE simulated=0")["product_id"] == tool["id"]
    b = hub.brain(db)
    assert any(l["source"] in ("s:gumroad", f"p:p:{tool['id']}") and l["target"] in ("s:gumroad", f"p:p:{tool['id']}")
               for l in b["links"])


def test_midas_publishes_tools_on_polar_by_itself_and_books_polar_sales(tmp_path, monkeypatch):
    """Owner 2026-12-09: post digital products itself. With POLAR_ACCESS_TOKEN each tool becomes a Polar product
    (file -> benefit -> product -> benefits -> checkout link), resumes after a failure, never twice; orders book once."""
    from midas import config, hub, polar
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    monkeypatch.setenv("POLAR_ACCESS_TOKEN", "polar_oat_test")
    db = DB(str(tmp_path / "p.db"), quiet=True)
    calls, fail = [], {"n": 1}

    def http(method, path, body):
        calls.append((method, path))
        if path == "/products/" and fail["n"]:
            fail["n"] -= 1
            raise RuntimeError("Polar POST /products/: 503")
        if path == "/files/":
            return {"id": f"f{len(calls)}", "upload": {"id": "u1", "path": "p/1", "parts": [{"url": "https://s3/x", "headers": {}}]}}
        if path == "/benefits/":
            return {"id": f"b{len(calls)}"}
        if path == "/products/":
            return {"id": f"P-{body['name'][:12]}"}
        if path == "/checkout-links/":
            return {"url": f"https://buy.polar.sh/{body['products'][0]}"}
        if path.startswith("/orders/"):
            return {"items": [{"id": "o1", "status": "paid", "net_amount": 1200, "product_id": "P-JSON Repair",
                               "product": {"name": "JSON Repair Guard"}}]}
        return {}
    monkeypatch.setattr(polar, "_call", lambda m, p, b=None, h=None: http(m, p, b))
    monkeypatch.setattr(polar, "_put_part", lambda url, headers, data, put=None: "etag1")
    digital.tick(db, check_tools=False)
    live = db.q("SELECT name, listing_url FROM products WHERE avenue='software_tools' AND listing_url LIKE 'https://buy.polar.sh/%'")
    assert len(live) == 14                                              # one hit a Polar hiccup...
    assert not any(t.get("kind") == "digital_publish" for t in db.get_setting("_human_tasks") or [])  # no hand work
    digital.tick(db, check_tools=False)                                  # ...and resumes next run, without a new file
    assert db.one("SELECT COUNT(*) c FROM products WHERE listing_url LIKE 'https://buy.polar.sh/%'")["c"] == 15
    assert sum(1 for m, p in calls if p == "/files/") == 15 and sum(1 for m, p in calls if p == "/checkout-links/") == 15
    assert polar.sync_sales(db) == 1 and polar.sync_sales(db) == 0      # booked once
    jr = db.one("SELECT id FROM products WHERE name='JSON Repair Guard'")["id"]
    assert db.one("SELECT product_id FROM ledger WHERE simulated=0")["product_id"] == jr
    assert next(s for s in hub.stores(db) if s["store"] == "Polar")["status"] == "Live"
