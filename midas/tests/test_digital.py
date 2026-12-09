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
    tasks = [t["title"] for t in db.get_setting("_human_tasks")]
    assert len(tasks) == 15 and all("Gumroad and Payhip" in t for t in tasks)
    assert digital.tick(db, check_tools=False) == 0 and len(db.get_setting("_human_tasks")) == 15   # nothing twice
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
