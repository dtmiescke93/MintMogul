from mintmogul.discovery import store_signals
from mintmogul.trend_sources import SOURCES, TREND_ADAPTERS, _rss_titles, make_adapter, trend_radar
from mintmogul.trends import hot_motifs, motif_of


class Http:
    def __init__(self, payload, raw=None):
        self.payload, self.raw = payload, raw

    def get_json(self, url, source, **kw):
        return self.payload

    def request(self, method, url, source, **kw):
        return 200, {}, self.raw.encode()


def _adapter(name):
    spec = next(s for s in SOURCES if s[0] == name)
    return make_adapter(*spec)


def test_every_source_is_an_independent_adapter():
    names = [a.name for a in TREND_ADAPTERS]
    assert len(names) == len(set(names)) >= 18
    assert {"sketchfab_staffpicks", "google_trends_us", "huggingface_models", "bluesky_topics", "dexscreener_boosts"} <= set(names)


def test_json_and_rss_extractors(co):
    sk = _adapter("sketchfab_staffpicks")(Http({"results": [
        {"uid": "u1", "name": "Robot Samurai", "tags": [{"name": "robot"}, {"name": "lowpoly"}], "likeCount": 9}]}), co.settings)
    sigs = sk.fetch()
    assert sigs[0].signal_type == "trend" and sigs[0].metrics["kind"] == "3d_art" and "robot" in sigs[0].body
    rss = "<rss><channel><title>Daily Search Trends</title><item><title>dragon festival</title></item>" \
          "<item><title><![CDATA[robot olympics]]></title></item></channel></rss>"
    assert _rss_titles(rss) == ["dragon festival", "robot olympics"]
    gt = _adapter("google_trends_us")(Http(None, rss), co.settings).fetch()
    assert [s.title for s in gt] == ["dragon festival", "robot olympics"]


def test_cross_source_radar_and_motifs(co):
    rss = "<rss><title>x</title><item><title>giant robot parade downtown</title></item></rss>"
    store_signals(co.db, _adapter("google_trends_us")(Http(None, rss), co.settings).fetch())
    store_signals(co.db, _adapter("sketchfab_staffpicks")(Http({"results": [
        {"uid": "u1", "name": "Robot parade float", "tags": [], "likeCount": 1}]}), co.settings).fetch())
    store_signals(co.db, _adapter("mastodon_tags")(Http([{"name": "robotparade", "history": []}]), co.settings).fetch())
    radar = {t["term"]: t for t in trend_radar(co.db)}
    assert radar["robot"]["n_sources"] == 2 and radar["parade"]["n_sources"] == 2
    hm = {m["motif"]: m for m in hot_motifs(co.db, min_score=0.5)}
    assert hm["robot"]["sources"] == ["google_trends_us", "sketchfab_staffpicks"]


def test_motifs_match_whole_words_only():
    assert motif_of("application education") is None and motif_of("shape paper") is None
    assert motif_of("cats and dogs") == "cat" and motif_of("Pudgy Penguins") == "penguin"


def test_one_source_failing_does_not_stop_others(co):
    from mintmogul.agents import DiscoveryAgent
    out = DiscoveryAgent(co).run()  # offline FakeHttp: trend sources fail individually, core sources still work
    assert out["x402_bazaar"]["status"] == "ok"
    assert all(out[a.name]["status"] in ("ok", "error") for a in TREND_ADAPTERS)
