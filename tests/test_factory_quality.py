import json
import shutil
import zipfile
from pathlib import Path

from mintmogul.factory import CATALOG, ProductSpec
from mintmogul.quality import security_scan


def _clone_spec(tmp_path, slug="x402-receipt-verifier"):
    dst = tmp_path / "cat" / slug
    shutil.copytree(CATALOG / slug, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return dst, ProductSpec.from_toml(dst / "product.toml")


def test_catalog_products_build_and_validate(built):
    rows = {r["slug"]: dict(r) for r in built.db.q("SELECT * FROM products")}
    for slug in ("x402-receipt-verifier", "agent-injection-shield", "json-repair-guard", "agent-commerce-demand-report",
                 "mintmogul-genesis-glyphs"):
        assert rows[slug]["status"] == "validated", (slug, rows[slug]["validation"])
        assert rows[slug]["quality_score"] >= 0.8
    # third-party data product held for owner licensing review instead of auto-publishing
    assert rows["x402-market-snapshot"]["status"] == "needs_owner_review"


def test_package_complete_and_manifest(built):
    p = built.db.one("SELECT * FROM products WHERE slug='x402-receipt-verifier'")
    m = json.loads(p["manifest"])
    for k in ("name", "description", "buyer_problem", "category", "version", "license", "price_usd",
              "delivery_formats", "usage", "known_limitations", "validation"):
        assert m.get(k) not in (None, "", []), k
    with zipfile.ZipFile(p["package_path"]) as z:
        names = set(z.namelist())
    assert {"README.md", "LICENSE", "manifest.json", "pyproject.toml"} <= names
    assert any(n.startswith("src/x402_receipt_verifier/") for n in names)


def test_deterministic_and_versioned(built, tmp_path):
    p1 = built.db.one("SELECT sha256, version FROM products WHERE slug='json-repair-guard'")
    spec = next(s for s in built.registry.catalog_specs if s.slug == "json-repair-guard")
    r = built.factory.build(spec, {"db": built.db})
    assert r["sha256"] == p1["sha256"] and r["version"] == p1["version"]  # rebuild is identical
    dst, spec2 = _clone_spec(tmp_path, "json-repair-guard")
    (dst / "README.md").write_text((dst / "README.md").read_text() + "\nExtra usage note for json_repair_guard.\n")
    r2 = built.factory.build(spec2, {"db": built.db})
    assert r2["version"] == "1.0.1"  # content changed, same declared version -> patch bump


def test_rejects_insecure_product(co, tmp_path):
    dst, spec = _clone_spec(tmp_path)
    init = dst / "src" / "x402_receipt_verifier" / "__init__.py"
    init.write_text(init.read_text() + "\n\ndef danger(x):\n    return eval(x)\nAPI = 'sk-" + "a" * 40 + "'\n")
    r = co.factory.build(spec, {"db": co.db})
    assert r["status"] == "rejected"
    failed = {g.gate for g in r["gates"] if not g.passed}
    assert "security_scan" in failed


def test_rejects_broken_product(co, tmp_path):
    dst, spec = _clone_spec(tmp_path)
    t = dst / "tests" / "test_verifier.py"
    t.write_text(t.read_text() + "\n\ndef test_broken():\n    assert False\n")
    r = co.factory.build(spec, {"db": co.db})
    assert r["status"] == "rejected" and "functional_tests" in {g.gate for g in r["gates"] if not g.passed}


def test_rejects_overclaims_and_undeclared_deps(co, tmp_path):
    dst, spec = _clone_spec(tmp_path)
    (dst / "README.md").write_text((dst / "README.md").read_text() + "\nThis is 100% secure.\n")
    init = dst / "src" / "x402_receipt_verifier" / "__init__.py"
    init.write_text("import requests  # undeclared\n" + init.read_text())
    r = co.factory.build(spec, {"db": co.db})
    failed = {g.gate for g in r["gates"] if not g.passed}
    assert r["status"] == "rejected" and {"claims_supported", "dependencies_declared"} <= failed


def test_invalid_package_missing_readme(co, tmp_path):
    dst, spec = _clone_spec(tmp_path)
    (dst / "README.md").write_text("tiny")
    r = co.factory.build(spec, {"db": co.db})
    assert "docs_accurate" in {g.gate for g in r["gates"] if not g.passed}


def test_security_scan_detects_patterns(tmp_path):
    (tmp_path / "a.py").write_text("import os, subprocess, pickle\nos.system('x')\nsubprocess.run('x', shell=True)\n"
                                   "pickle.loads(b'')\nURL='http://example.com'\n")
    issues = "\n".join(security_scan(tmp_path))
    for frag in ("os.system", "shell=True", "pickle", "plaintext http"):
        assert frag in issues


def test_report_cites_sources_and_labels_estimates(built):
    p = built.db.one("SELECT * FROM products WHERE slug='agent-commerce-demand-report'")
    with zipfile.ZipFile(p["package_path"]) as z:
        text = z.read("report.md").decode()
    assert "## Verified findings" in text and "## Estimates" in text and "[S1]" in text
    assert "Human developer 'human1'" not in text or "hackernews" in text


def test_nft_not_minted_and_rights(built):
    p = built.db.one("SELECT * FROM products WHERE slug='mintmogul-genesis-glyphs'")
    with zipfile.ZipFile(p["package_path"]) as z:
        col = json.loads(z.read("collection.json"))
    assert col["minting_status"] == "not_minted" and col["contract"] is None
    assert p["experimental"] == 1


def test_new_product_type_is_pluggable(co):
    from mintmogul.factory import Builder, GateResult

    class Prompts(Builder):
        product_type = "prompt_kit"

        def build(self, spec, out, ctx):
            (out / "README.md").write_text("# Kit\n" + "Useful prompts for agents. " * 30 + "\n## Known limitations\n- x\n")
            (out / "prompts.json").write_text("[]")

        def validate(self, spec, out, ctx):
            return [GateResult("prompts_present", (out / "prompts.json").exists(), True)]
    co.registry.register(Prompts())
    spec = ProductSpec(name="Kit", slug="kit", version="0.1.0", product_type="prompt_kit", category="emerging:prompts",
                       buyer_problem="b", description="d", known_limitations=["x"])
    assert co.factory.build(spec, {"db": co.db})["status"] == "rejected"  # no usage instructions -> rejected
    spec.usage_example = "Load prompts.json"
    assert co.factory.build(spec, {"db": co.db})["status"] == "validated"
    assert Path(co.db.one("SELECT package_path FROM products WHERE slug='kit' AND status='validated'")[0]).exists()


def test_security_scan_detects_trojan_source(tmp_path):
    (tmp_path / "b.py").write_text("x = 1  # ‮ hidden\n")
    assert any("Trojan Source" in i for i in security_scan(tmp_path))
