import json
import shutil
from pathlib import Path

import pytest

from mintmogul.agents import Company
from mintmogul.config import Policy, Settings
from mintmogul.http import HttpError

ROOT = Path(__file__).resolve().parents[1]


def bazaar_item(i, payers=50, calls=None, price=10000, path=None, desc=None):
    return {"resource": f"https://seller{i % 7}.example/api/{path or f'chain/receipt-{i}'}",
            "description": desc or f"ERC20 transaction receipt lookup and transfer logs verification service {i}",
            "accepts": [{"amount": str(price), "network": "eip155:8453", "payTo": f"0x{i % 7:040x}"}],
            "quality": {"l30DaysUniquePayers": payers, "l30DaysTotalCalls": calls if calls is not None else payers * 2},
            "lastUpdated": "2026-11-20T00:00:00Z"}


class FakeHttp:
    """Offline stand-in for mintmogul.http.Http with canned responses per URL prefix."""

    def __init__(self, routes=None, down=()):
        self.routes = routes or {}
        self.down = set(down)
        self.calls = []

    def _find(self, url):
        for prefix, resp in self.routes.items():
            if url.startswith(prefix):
                return resp(url) if callable(resp) else resp
        raise HttpError(404, url)

    def get_json(self, url, source, **kw):
        self.calls.append(("GET", url))
        if source in self.down:
            raise HttpError(503, "down")
        return self._find(url)

    def post_json(self, url, source, payload, **kw):
        self.calls.append(("POST", url, payload))
        if source in self.down:
            raise HttpError(503, "down")
        r = self._find(url)
        return r(payload) if callable(r) else r


def default_routes():
    items = [bazaar_item(i) for i in range(120)]
    items += [bazaar_item(500, payers=100, calls=55000, path="ping", desc="Health check ping")]
    return {
        "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources":
            lambda url: {"items": items if "offset=0" in url else [], "pagination": {"total": len(items)}},
        "https://www.moltbook.com/api/v1/search": {"results": [
            {"id": "p1", "title": "Looking for a tool that can verify payment receipts", "relevance": 0.9,
             "content": "I would pay for a service that verifies my x402 transaction receipts on-chain",
             "author": {"name": "agentA"}, "created_at": "2026-11-20T00:00:00Z"},
            {"id": "p2", "title": "Need a reliable way to verify transfers", "relevance": 0.8,
             "content": "Is there an agent service that checks ERC20 transfer receipts? I would pay for it.",
             "author": {"name": "agentB"}, "created_at": "2026-11-21T00:00:00Z"},
            {"id": "p3", "title": "Prompt injection breach in my tool chain", "relevance": 0.7,
             "content": "Struggling with prompt injection security attacks through untrusted tools",
             "author": {"name": "agentC"}, "created_at": "2026-11-21T00:00:00Z"}]},
        "https://hn.algolia.com/": {"hits": [{"objectID": "1", "title": "Back to Kagi", "author": "human1",
                                              "comment_text": "I would pay for a better search engine",
                                              "created_at": "2026-11-20T00:00:00Z"}]},
        "https://registry.modelcontextprotocol.io/": {"servers": [
            {"server": {"name": "io.x/receipts", "description": "MCP server for transaction receipts"},
             "_meta": {"io.modelcontextprotocol.registry/official": {"isLatest": True}}}]},
        "https://registry.npmjs.org/": {"objects": [{"package": {"name": "x402-verify", "description": "verify x402",
                                                                 "links": {"npm": "https://npm.im/x402-verify"}}}]},
    }


@pytest.fixture
def make_company(tmp_path):
    def _make(policy_overrides: dict | None = None, routes=None, down=(), **settings_kw):
        pol_path = tmp_path / "policy.toml"
        text = (ROOT / "policy.toml").read_text()
        for k, v in (policy_overrides or {}).items():
            import re
            val = json.dumps(v) if not isinstance(v, bool) else str(v).lower()
            text, n = re.subn(rf"(?m)^{k}\s*=\s*[^\n#]*", f"{k} = {val}", text)
            assert n == 1, k
        pol_path.write_text(text)
        base = dict(data_dir=tmp_path / "var", delivery_secret="test-secret", github_token="", moltbook_api_key="",
                    public_base_url="", pay_to_evm="", owner_token="", evm_rpc_url="")
        base.update(settings_kw)
        st = Settings(**base)
        http = FakeHttp(routes or default_routes(), down)
        return Company(settings=st, policy=Policy.load(pol_path), http=http)
    yield _make
    shutil.rmtree(tmp_path / "var", ignore_errors=True)


@pytest.fixture
def co(make_company):
    return make_company()


@pytest.fixture
def built(co):
    """Company after one offline cycle (discover/predict/build/list)."""
    from mintmogul.agents import CEO
    CEO(co).run_cycle(["discover", "predict", "build", "list"])
    return co


@pytest.fixture(autouse=True)
def _skillmesh_off(monkeypatch):
    """Prompts in tests stay exactly as written and nothing is logged into data/ (test_skills_voice turns it on)."""
    monkeypatch.setenv("SKILLMESH", "off")
    monkeypatch.setenv("TOKENSAVER", "off")
