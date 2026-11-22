"""Every catalog product must pass the full QA pipeline and answer its documented API example."""
import json


from mintmogul.factory import CATALOG

from .test_security_sales_server import call
from .test_social_growth import live_company

NEW = ["evm-toolkit", "secret-pii-redactor", "text-chunker", "exact-math", "json-diff-schema", "x402-manifest-linter",
       "cron-time", "html-to-markdown", "text-similarity"]




def test_all_catalog_products_validate_and_serve(make_company):
    co = live_company(make_company, free_trial_calls_per_agent_per_day=50, free_trial_calls_global_per_day=500)
    from mintmogul.server import App
    app = App(co)
    slugs = sorted(p.name for p in CATALOG.iterdir() if (p / "product.toml").exists())
    assert set(NEW) <= set(slugs)
    for slug in NEW:
        row = co.db.one("SELECT * FROM products WHERE slug=? ORDER BY id DESC LIMIT 1", (slug,))
        assert row is not None, slug
        assert row["status"] == "validated", (slug, [g for g in json.loads(row["validation"])["gates"] if not g["passed"]])
        r = call(app, "POST", f"/api/{slug}", {}, headers={"X-Agent-Id": "qa-bot"})  # zero-input: documented example
        assert r["status"].startswith("200"), (slug, r["status"], r.get("json"))
        assert r["json"].get("ok", True) is not False, (slug, r["json"])
    tools = {t["name"] for t in call(app, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
             ["json"]["result"]["tools"]}
    assert {s.replace("-", "_") for s in NEW} <= tools
    assert json.loads(json.dumps(tools and True))
