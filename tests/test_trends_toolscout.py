import json

from mintmogul.discovery import store_signals
from mintmogul.strategist import Strategist
from mintmogul.toolmap import ToolScout, parse_public_apis
from mintmogul.trends import CoinGeckoTrends, hot_motifs, ip_violation, motif_of, original_prompts

from .test_model3d import FakeGen

TRENDING = {"nfts": [
    {"id": "pp", "name": "Pudgy Penguins", "symbol": "PPG", "floor_price_24h_percentage_change": 25.0, "data": {"h24_volume": "9 ETH"}},
    {"id": "lp", "name": "Lil Penguins", "symbol": "LPG", "floor_price_24h_percentage_change": 5.0, "data": {}},
    {"id": "bayc", "name": "Bored Ape Yacht Club", "symbol": "BAYC", "floor_price_24h_percentage_change": -2.0, "data": {}}],
    "categories": [{"id": "ai", "name": "AI Applications"}]}


class Http:
    def get_json(self, url, source, **kw):
        return TRENDING


def _with_trends(co):
    store_signals(co.db, CoinGeckoTrends(Http(), co.settings).fetch())


def test_trend_signals_are_not_demand(co):
    _with_trends(co)
    rows = co.db.q("SELECT signal_type, intent_level FROM signals WHERE source='coingecko_trends'")
    assert len(rows) == 4 and all(r["signal_type"] == "trend" and r["intent_level"] == "trend" for r in rows)


def test_motifs_and_ip_filter(co):
    assert motif_of("Pudgy Penguins") == "penguin" and motif_of("Bitcoin Shrooms") == "mushroom"
    assert motif_of("Yuga Labs") is None
    _with_trends(co)
    hm = {m["motif"]: m for m in hot_motifs(co.db)}
    assert "penguin" in hm and "ape" not in hm  # ape: one falling collection is not a trend
    blocked = hm["penguin"]["blocked_terms"]
    assert "pudgy" in blocked and "ppg" in blocked and "penguin" not in blocked
    prompts = original_prompts("penguin", blocked)
    assert prompts and not any(ip_violation(p, blocked) for p in prompts)
    assert ip_violation("a pudgy penguin", blocked)


def test_trend_drives_2d_without_generator_and_3d_with_it(make_company, monkeypatch):
    co = make_company()
    _with_trends(co)
    s = Strategist(co)
    p2d = [p for p in s.propose_from_data() if p["action"] == "build_nft_collection"]
    assert p2d and s.validate(p2d[0])[0]
    started = s.start(p2d[0])
    assert started["note"] == "build validated"
    bad = dict(p2d[0], params=dict(p2d[0]["params"], slug="pudgy-copy"))
    assert not s.validate(bad)[0]  # IP filter blocks brand names in parameters
    monkeypatch.setenv("MEDIA3D_URL", "http://media3d:8000")
    from mintmogul.factory.builders.model3d import Model3DCollectionBuilder
    co.registry.register(Model3DCollectionBuilder(generator=FakeGen()))
    p3d = [p for p in s.propose_from_data() if p["action"] == "build_3d_collection"]
    assert p3d and all("pudgy" not in json.dumps(p["params"]["prompts"]) for p in p3d)
    assert s.start(p3d[0])["note"] == "build validated"


SAMPLE = """### Blockchain
API | Description | Auth | HTTPS | CORS
|:---|:---|:---|:---|:---|
| [Chain Data](https://chain.example) | ERC20 token balance and wallet transaction data | No | Yes | Yes |
| [Keyed](https://keyed.example) | Token prices | `apiKey` | Yes | No |
### Animals
| [Cats](https://cats.example) | Cat pictures | No | Yes | No |
"""


def test_parse_public_apis():
    rows = parse_public_apis(SAMPLE)
    assert [r["name"] for r in rows] == ["Chain Data", "Keyed", "Cats"]
    assert rows[0]["free_no_key"] and not rows[1]["free_no_key"] and rows[2]["category"] == "Animals"


def test_toolscout_ranks_by_demand(built, monkeypatch):
    class H:
        def request(self, method, url, source, **kw):
            return 200, {}, SAMPLE.encode()
    built.http.request = H().request
    import mintmogul.toolmap as tm
    calls = []
    built.http.request = lambda *a, **k: calls.append(a) or (200, {}, SAMPLE.encode())
    ToolScout(built).run(force=True)
    assert calls == []  # owner rule: the GitHub-hosted catalog is never fetched
    monkeypatch.setattr(tm, "PUBLIC_APIS_ENABLED", True)  # ranking logic still verified with sample data
    built.http.request = H().request
    out = ToolScout(built).run(force=True)
    assert out["total_tools"] >= 3 and out["free_no_key"] >= 2
    top = [t["name"] for t in out["top_candidates"]]
    assert top and top[0] == "Chain Data" and "Cats" not in top  # matches paid on-chain demand
    assert "not verified" in out["note"]
