"""Digital products: the software tools from the catalog and printable PDFs are built, packaged and queued for publishing."""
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


def test_printable_pdf_and_cover(tmp_path):
    assert digital.kind_for("Monthly Budget Planner Printable") == "budget"
    assert digital.kind_for("Kids Chore Chart") == "chore" and digital.kind_for("Garden hose") is None
    b = digital.build_printable({"name": "Habit Tracker Printable"}, tmp_path)
    pdf = open(b["pdf"], "rb").read()
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page") >= b["pages"] == 12
    assert open(b["image"], "rb").read()[:8] == b"\x89PNG\r\n\x1a\n"


def test_tick_seeds_tools_builds_files_and_asks_owner_to_publish(tmp_path, monkeypatch):
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    db = DB(str(tmp_path / "d.db"), quiet=True)
    db.set_setting("sell_sites", ["walmart", "amazon", "ebay", "etsy"])
    pid = db.insert("products", name="Weekly Meal Planner Printable", avenue="digital_products", price=4.99, status="testing")
    made = digital.tick(db, check_tools=False)
    assert made == 16 and sellsites.on("Gumroad", db)                      # 15 tools + 1 printable
    assert db.one("SELECT COUNT(*) c FROM products WHERE avenue='software_tools'")["c"] == 15
    d = json.loads(db.one("SELECT data FROM products WHERE id=?", (pid,))["data"])
    assert d["files"]["pdf"].endswith(".pdf") and d["stores"] == ["Etsy", "Gumroad", "Payhip"]
    tasks = [t["title"] for t in db.get_setting("_human_tasks")]
    assert any("Weekly Meal Planner" in t for t in tasks) and len(tasks) == 16
    assert digital.tick(db, check_tools=False) == 0 and len(db.get_setting("_human_tasks")) == 16   # nothing twice
    assert db.one("SELECT dir FROM builds WHERE build_id=?", (f"d{pid}",))["dir"]                    # owner download link
