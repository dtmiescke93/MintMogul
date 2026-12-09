import json

from midas import next_winners as nw
from midas.db import DB


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(nw.rt, "LESSONS", tmp_path / "research.jsonl")
    return DB(str(tmp_path / "m.db"))


def test_next_winners_team_finds_rising_products_and_companies(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    db.set_setting("research_history", {"amazon": {"fryer mini": [0, 0, 0, 2], "chair shower": [5, 5, 5, 5]},
                                        "walmart": {"fryer mini": [0, 1, 1, 3]}})
    db.set_setting("research_names", {"fryer mini": "mini air fryer", "chair shower": "shower chair"})
    db.x("CREATE TABLE IF NOT EXISTS research(id INTEGER PRIMARY KEY, ts REAL, channel TEXT, data TEXT)")
    db.x("INSERT INTO research(ts,channel,data) VALUES(1,'amazon',?)",
         (json.dumps({"lists": {"mover": ["Weighted Walking Vest"]}}),))
    pages = [{"title": "Trending now", "url": "https://t.example/a",
              "content": "Weighted walking vest and mini air fryer sales are taking off. Acme Fitness is growing fast."}]

    def ask(prompt):
        return {"products": ["weighted walking vest", "flying car"],
                "companies": [{"name": "Acme Fitness", "why": "growing fast"}, {"name": "Made Up Inc", "why": "x"}]}
    res = nw.tick(db, search=lambda q: pages, read=lambda urls, q, d=None: {}, ask=ask,
                  council_ask=None)
    names = [p["product"].lower() for p in res["products"]]
    assert "mini air fryer" in names[:2] and "weighted walking vest" in names[:2]       # rising + early list + web
    assert "flying car" not in names                                                   # not in any page: dropped
    assert [c["name"] for c in res["companies"]] == ["Acme Fitness"]                   # invented company dropped
    assert db.get_setting("next_winners")["products"] and "mini air fryer" in db.get_setting("research_focus_auto")


def test_judge_only_picks_what_the_team_found(tmp_path, monkeypatch):
    db = _db(tmp_path, monkeypatch)
    ranked = [{"product": "mini air fryer", "score": 9, "stores": ["amazon"], "signals": ["rising on amazon"]}]

    def council_ask(p, system, prompt, temp):
        return {"picks": [{"product": "mini air fryer", "why_now": "rising", "first_step": "find supplier"},
                          {"product": "hoverboard x", "why_now": "?", "first_step": "?"}]}
    picks = nw.judge(db, ranked, [], ask=council_ask)
    assert [p["product"] for p in picks] == ["mini air fryer"]
