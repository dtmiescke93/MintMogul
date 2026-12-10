import gzip
import json

from midas import server


def test_hub_answers_are_kept_zipped_and_refreshed_behind_the_scenes():
    server._HUB_CACHE.clear()
    t, body, gz = server._hub_store("/api/hub/x", {"n": list(range(500))})
    assert json.loads(body)["n"][-1] == 499 and gzip.decompress(gz) == body
    server._HUB_BUSY.add("/api/hub/x")
    server._hub_refresh("/api/hub/x", lambda: {"n": [1]})
    assert json.loads(server._HUB_CACHE["/api/hub/x"][1]) == {"n": [1]}
    assert "/api/hub/x" not in server._HUB_BUSY            # free to refresh again
    server._HUB_BUSY.add("/api/hub/y")
    server._hub_refresh("/api/hub/y", lambda: 1 / 0)       # a failed refresh keeps the old answer and frees the key
    assert "/api/hub/y" not in server._HUB_BUSY


def test_the_assistant_can_describe_every_tool():
    from midas import agent
    doc = agent._tool_doc()
    assert "- digital:" in doc and "- earnings:" in doc and doc.count("\n") + 1 == len(agent.TOOLS)
    assert "%s" not in agent.SYSTEM.replace("%s", agent._tool_doc(), 1)   # percent signs in the rules are plain text


def test_activity_log_filters_and_last_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    from midas import db as dbm, hub
    db = dbm.DB(str(tmp_path / "t.db")) if hasattr(dbm, "DB") else dbm.get_db()
    for mod, lvl, msg in (("research", "info", "found 3 winners"), ("digital", "warn", "zip failed once"), ("cycle", "info", "tick")):
        db.x("INSERT INTO events(ts, module, level, message) VALUES (strftime('%s','now'), ?, ?, ?)", (mod, lvl, msg))
    a = hub.activity(db)
    assert {x["job"] for x in a["items"]} >= {"research", "digital"} and "cycle" not in {x["job"] for x in a["items"]}
    assert [x["what"] for x in hub.activity(db, problems=True)["items"]] == ["zip failed once"]
    assert [x["job"] for x in hub.activity(db, who="research")["items"]] == ["research"]
    assert hub.activity(db, q="winners")["items"][0]["job"] == "research"
    assert "cycle" in {x["job"] for x in hub.activity(db, everything=True)["items"]}
    runs = {r["job"]: r["last"] for r in hub._next_runs(db=db)}
    assert runs["Research teams"] and runs["Digital packaging"] and runs["Web leads"] is None


def test_common_questions_are_answered_instantly_without_the_ai(tmp_path, monkeypatch):
    from midas import agent, db as dbm
    db = dbm.DB(str(tmp_path / "q.db"))
    assert "Nothing needs you" in agent.quick_answer(db, "What needs me today?")
    assert agent.quick_answer(db, "How much did we make this week, by store?").startswith("Real sales in the last 7 days: $0")
    assert "stores are live" in agent.quick_answer(db, "which stores are live?") or "No store is live" in agent.quick_answer(db, "which stores are live?")
    assert agent.quick_answer(db, "Write a listing for a ceramic mug") is None          # real work still goes to the AI
    assert agent.quick_answer(db, "how do I set up eBay") is None


def test_owner_can_set_any_price_and_limit_and_have_midas_post_for_him(monkeypatch, tmp_path):
    from midas import agent, board, config, db as dbm, gmail_composio
    db = dbm.DB(str(tmp_path / "o.db"))
    monkeypatch.setattr(agent, "get_db", lambda: db)
    pid = db.insert("products", name="Mug", price=20.0, avenue="dropshipping", status="testing")
    r = agent.t_owner("price", id=pid, price=1.5)                       # below any floor: the owner decided
    assert r["ok"] and db.one("SELECT price FROM products WHERE id=?", (pid,))["price"] == 1.5
    assert agent.t_owner("set", key="max_discount", value=0.5)["max_discount"] == 0.5
    monkeypatch.setattr(board, "_owner_limits", lambda: (0.5, False))
    assert board.check_price({"price": 20, "avenue": "dropshipping"}, 10)[0] == 10   # his new limits are honoured
    calls = []
    monkeypatch.setattr(gmail_composio, "execute", lambda slug, a: (calls.append((slug, a)) or (True, {"id": "1"})))
    assert agent.t_act("post", platform="x", text="New mugs are in", link="https://x.y")["ok"]
    assert calls[-1][0] == "TWITTER_CREATION_OF_A_POST" and "New mugs" in calls[-1][1]["text"]
    assert agent.t_act("run", slug="FACEBOOK_LIKE_POST", args={"post_id": "9"})["ok"] and calls[-1][0] == "FACEBOOK_LIKE_POST"
    assert any("asked by owner" in e["message"] for e in db.q("SELECT message FROM events"))
