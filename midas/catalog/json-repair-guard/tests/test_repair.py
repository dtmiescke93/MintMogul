import pytest

from json_repair_guard import RepairError, handle, parse_and_validate, repair, validate

CASES = [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ("Sure! Here you go: {\"a\": [1, 2,]}", {"a": [1, 2]}),
    ("{'a': 'it''s', 'b': \"x\"}", {"a": "it's", "b": "x"}),
    ("{a: 1, b_c: 'x', $d: true}", {"a": 1, "b_c": "x", "$d": True}),
    ("{\"ok\": True, \"v\": None, \"n\": NaN}", {"ok": True, "v": None, "n": None}),
    ('{"a": 1, // comment\n "b": 2 /* block */}', {"a": 1, "b": 2}),
    ('{"items": [{"x": 1}, {"x": 2', {"items": [{"x": 1}, {"x": 2}]}),
    ('{"a": "line1\nline2"}', {"a": "line1\nline2"}),
    ("[1, 2, 3,]", [1, 2, 3]),
    ('{"say": "he said \\"hi\\""}', {"say": 'he said "hi"'}),
    ("{'q': 'a \"quoted\" word'}", {"q": 'a "quoted" word'}),
    ('{"a": 1, "b":', {"a": 1}),  # truncated value: key dropped, not invented
    ('{"url": "http://x.y/z#frag"}', {"url": "http://x.y/z#frag"}),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_repair(text, expected):
    assert repair(text) == expected


def test_unrecoverable():
    with pytest.raises(RepairError):
        repair("not json at all")
    with pytest.raises(RepairError):
        repair(123)


SCHEMA = {"type": "object", "required": ["name", "age"], "additionalProperties": False,
          "properties": {"name": {"type": "string", "minLength": 1}, "age": {"type": "integer", "minimum": 0},
                         "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
                         "kind": {"enum": ["a", "b"]}}}


def test_validate_errors_have_paths():
    errs = validate({"name": "", "age": -1, "tags": ["x", 2, "z"], "kind": "c", "extra": 1}, SCHEMA)
    joined = "\n".join(errs)
    for frag in ["$.name: shorter", "$.age: -1 < minimum", "$.tags[1]: expected string", "more than 2",
                 "$.kind: must be one of", "unexpected property 'extra'"]:
        assert frag in joined


def test_bool_is_not_integer():
    assert validate(True, {"type": "integer"})


def test_parse_and_validate_retry_hint():
    r = parse_and_validate("{name: 'a'}", SCHEMA)
    assert not r["ok"] and "missing required property 'age'" in r["retry_hint"]
    assert parse_and_validate("{name: 'a', age: 3}", SCHEMA)["ok"]


def test_handle():
    assert handle({})["ok"] is False
    assert handle({"text": "{a:1}", "schema": "bad"})["ok"] is False
    assert handle({"text": "{a:1}"})["value"] == {"a": 1}
