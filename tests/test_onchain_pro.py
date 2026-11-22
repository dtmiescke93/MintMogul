import base64
import importlib
import json
import sys

import pytest

from mintmogul.factory import CATALOG

from .test_security_sales_server import call
from .test_social_growth import live_company

sys.path.insert(0, str(CATALOG / "chain-lens-pro" / "src"))
sys.path.insert(0, str(CATALOG / "chain-lens-pro" / "tests"))
fake = importlib.import_module("test_chain_lens_pro")


@pytest.fixture
def pro(make_company, monkeypatch):
    co = live_company(make_company, free_trial_calls_per_agent_per_day=5)
    from mintmogul.server import App
    app = App(co)
    import chain_lens_pro as m
    rpc = fake.fake_rpc({m.TOKENS["base"]["USDC"]: 5_000_000})
    monkeypatch.setattr(m, "Chain", lambda c, rpcs=None: fake.Chain(c, rpcs=[rpc]))
    monkeypatch.setattr(m, "prices", lambda keys: {k.lower(): 1.0 for k in keys})
    return co, app


def test_pro_is_listed_and_zero_input_portfolio(pro):
    co, app = pro
    row = co.db.one("SELECT status FROM products WHERE slug='chain-lens-pro' ORDER BY id DESC LIMIT 1")
    assert row and row["status"] == "validated"
    r = call(app, "POST", "/api/chain-lens-pro", {}, headers={"X-Agent-Id": "pro-bot"})
    assert r["status"].startswith("200") and r["json"]["op"] == "portfolio" and r["json"]["chains"][0]["block"] == 100


def test_batch_billed_per_read_with_volume_discount(pro):
    co, app = pro
    items = [{"op": "native_balance", "address": "0x" + "11" * 20}] * 40
    one = call(app, "POST", "/api/chain-lens-pro", {"op": "batch", "items": items[:1]})
    many = call(app, "POST", "/api/chain-lens-pro", {"op": "batch", "items": items},
                headers={"X-Agent-Id": "big-bot"})  # 40 reads: too big for a free trial, so it is quoted
    a1, a40 = int(one["json"]["accepts"][0]["amount"]), int(many["json"]["accepts"][0]["amount"])
    assert many["status"].startswith("402") and a40 == pytest.approx(a1 * 40 * 0.8, rel=0.01)


def test_pack_credits_debited_per_read(pro):
    co, app = pro

    class Fac:
        def post_json(self, url, source, body, headers=None):
            return {"isValid": True} if url.endswith("/verify") else {"success": True, "transaction": "0x" + "fa" * 32}
    co.x402.http, co.x402.evm = Fac(), None
    hdr = base64.b64encode(json.dumps({"x402Version": 2, "nonce": "propack"}).encode()).decode()
    key = call(app, "GET", "/packs/chain-lens-pro", qs="size=100", headers={"PAYMENT-SIGNATURE": hdr})["json"]["api_key"]
    items = [{"op": "native_balance", "address": "0x" + "11" * 20}] * 30
    r = call(app, "POST", "/api/chain-lens-pro", {"op": "batch", "items": items}, headers={"X-MintMogul-Key": key})
    assert r["status"].startswith("200") and r["headers"]["X-Credits-Remaining"] == "70"
    big = call(app, "POST", "/api/chain-lens-pro", {"op": "batch", "items": items * 3},
               headers={"X-MintMogul-Key": key})
    assert big["status"].startswith("402")  # 90 reads > 70 credits left: never overdrawn
