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
