from text_similarity import dedupe, handle, jaccard, keywords

A = "Northvale Supply Co sells pay per call tools for AI agents over x402 with free daily trials"
B = "Northvale Supply Co sells pay per call tools for AI agents over x402 with free daily trials!"
C = "The weather in Lisbon is sunny and warm this weekend"


def test_compare():
    r = handle({"a": A, "b": B})
    assert r["near_duplicate"] and r["jaccard"] == 1.0
    r2 = handle({"a": A, "b": C})
    assert not r2["near_duplicate"] and r2["cosine"] < 0.2
    assert jaccard("", "") == 1.0


def test_dedupe_and_keywords():
    d = dedupe([A, C, B, A.upper()])
    assert d["unique_indices"] == [0, 1] and d["removed"] == 2
    k = [x["term"] for x in keywords("agent payments agent payments x402 agent tools payments", 3)]
    assert "agent payments" in k or "payments" in k
    assert handle({"op": "dedupe", "texts": []})["ok"] is False
