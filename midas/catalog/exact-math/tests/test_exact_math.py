from exact_math import convert, evaluate, handle


def test_exact_arithmetic():
    assert evaluate("0.1 + 0.2")["result"] == "0.3"
    assert evaluate("1/3")["fraction"] == "1/3" and not evaluate("1/3")["exact"]
    assert evaluate("2^10")["result"] == "1024"
    assert evaluate("round(2.675, 2)")["result"] == "2.68"
    assert evaluate("price * qty * (1 - fee)", {"price": "19.99", "qty": 3, "fee": "0.029"})["result"] == "58.23087"
    assert evaluate("pct(25, 200)")["result"] == "12.5"
    assert evaluate("sqrt(2)")["result"].startswith("1.414213562")


def test_rejects_unsafe_and_huge():
    for bad in ("__import__('os')", "open('x')", "(1).__class__", "2**100000", "1/0", "a+1", "[1,2]", "x if 1 else 2"):
        assert handle({"expr": bad})["ok"] is False, bad


def test_units():
    assert convert(1, "mi", "km") == "1.609344"
    assert convert(100, "c", "f") == "212"
    assert convert(1, "gib", "mb") == "1073.741824"
    assert handle({"op": "convert", "value": 1, "from": "kg", "to": "m"})["ok"] is False
