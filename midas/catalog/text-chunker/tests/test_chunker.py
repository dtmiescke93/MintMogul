from text_chunker import chunk, estimate_tokens, handle

DOC = "# Intro\n\nAgents pay per call. They like fast tools.\n\n## Pricing\n\n" + "Prices vary by demand. " * 120 + \
      "\n\n```python\nprint('code stays whole')\n```\n\n# Other\n\nA second section."


def test_structure_limits_and_paths():
    cs = chunk(DOC, max_tokens=120, overlap_tokens=10)
    assert len(cs) >= 4 and all(c["tokens"] <= 140 for c in cs)
    assert cs[0]["heading_path"] == ["Intro"] and any(c["heading_path"] == ["Intro", "Pricing"] for c in cs)
    assert any("print('code stays whole')" in c["text"] and "```" in c["text"] for c in cs)
    assert cs[-1]["heading_path"] == ["Other"]
    assert len({c["id"] for c in cs}) == len(cs)


def test_token_estimate_reasonable():
    s = "The quick brown fox jumps over the lazy dog. " * 10
    assert 80 <= estimate_tokens(s) <= 140 and estimate_tokens("") == 0


def test_api():
    assert handle({"text": DOC})["n"] >= 1
    assert handle({"op": "count", "text": "hello world"})["tokens"] >= 2
    assert handle({"text": "x", "max_tokens": 5})["ok"] is False and handle({"text": "a b", "max_tokens": 50})["ok"]
    assert handle({})["ok"] is False
