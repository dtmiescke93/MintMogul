from json_diff_schema import apply, diff, handle, infer

A = {"name": "x", "price": 1, "tags": ["a", "b"], "meta": {"v": 1, "a/b": 2}}
B = {"name": "x", "price": 1.5, "tags": ["a"], "meta": {"v": 2, "a/b": 2}, "new": True}


def test_diff_roundtrip():
    p = diff(A, B)
    assert {"op": "replace", "path": "/meta/v", "value": 2} in p and {"op": "remove", "path": "/tags/1"} in p
    assert apply(A, p) == B and diff(A, A) == []
    assert diff(1, True) == [{"op": "replace", "path": "", "value": True}]


def test_pointer_escaping():
    p = diff({"a/b": 1}, {"a/b": 2})
    assert p[0]["path"] == "/a~1b" and apply({"a/b": 1}, p) == {"a/b": 2}


def test_infer():
    s = infer([{"id": 1, "n": "a", "x": [1]}, {"id": 2, "n": "b"}])
    assert s["required"] == ["id", "n"] and s["properties"]["id"]["type"] == "integer"
    assert s["properties"]["x"]["items"]["type"] == "integer"
    assert infer([1, 2.5])["type"] == "number"


def test_api():
    assert handle({"op": "diff", "a": A, "b": B})["changes"] >= 4
    assert handle({"op": "infer", "examples": []})["ok"] is False
    assert handle({"op": "apply", "doc": {}, "patch": [{"op": "replace", "path": "/zz", "value": 1}]})["ok"] is False
