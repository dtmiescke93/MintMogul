"""Exact Math: arithmetic agents can trust. LLMs drift on money and unit maths; this evaluates expressions
exactly (fractions/decimals, never floats) through a whitelisted AST, and converts units."""
from __future__ import annotations

import ast
import operator
from decimal import ROUND_HALF_EVEN, Decimal, getcontext
from fractions import Fraction

getcontext().prec = 50
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {"abs": abs, "min": min, "max": max, "round": None, "sqrt": None, "pct": None}
MAX_NODES, MAX_EXP, MAX_DIGITS = 200, 1000, 400


def _num(v) -> Fraction:
    if isinstance(v, bool):
        raise ValueError("booleans are not numbers")
    if isinstance(v, (int, float)):
        return Fraction(str(v))
    raise ValueError("only numbers are allowed")


def _eval(node, names):
    if isinstance(node, ast.Expression):
        return _eval(node.body, names)
    if isinstance(node, ast.Constant):
        return _num(node.value)
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise ValueError(f"unknown name '{node.id}'")
        return Fraction(str(names[node.id]))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_eval(node.operand, names))
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, names), _eval(node.right, names)
        if isinstance(node.op, ast.Pow):
            if b.denominator != 1 or abs(b) > MAX_EXP:
                raise ValueError("exponent must be an integer with |n| <= 1000")
            r = a ** int(b)
        elif type(node.op) in OPS:
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
                raise ValueError("division by zero")
            r = OPS[type(node.op)](a, b)
        else:
            raise ValueError("operator not allowed")
        if len(str(r.numerator)) > MAX_DIGITS or len(str(r.denominator)) > MAX_DIGITS:
            raise ValueError("result too large")
        return Fraction(r)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
        args = [_eval(a, names) for a in node.args]
        fn = node.func.id
        if fn == "round":
            places = int(args[1]) if len(args) > 1 else 0
            q = Decimal(1).scaleb(-places)
            return Fraction(str((Decimal(args[0].numerator) / Decimal(args[0].denominator)).quantize(q, ROUND_HALF_EVEN)))
        if fn == "sqrt":
            if args[0] < 0:
                raise ValueError("sqrt of a negative number")
            d = (Decimal(args[0].numerator) / Decimal(args[0].denominator)).sqrt()
            return Fraction(str(d))
        if fn == "pct":  # pct(part, whole) -> percent
            return args[0] / args[1] * 100
        if not args:
            raise ValueError(f"{fn}() needs arguments")
        return Fraction(FUNCS[fn](*args) if fn != "abs" else abs(args[0]))
    raise ValueError(f"not allowed: {type(node).__name__}")


def evaluate(expr: str, variables: dict | None = None, places: int = 18) -> dict:
    if not isinstance(expr, str) or not expr.strip() or len(expr) > 2000:
        raise ValueError("expression (string, max 2000 chars) required")
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise ValueError("expression too complex")
    names = {"pi": "3.14159265358979323846264338327950288", "e": "2.71828182845904523536028747135266250"}
    for k, v in (variables or {}).items():
        names[str(k)] = str(_num(v) if not isinstance(v, str) else Fraction(v))
    r = _eval(tree, names)
    if r.denominator == 1:
        text = str(r.numerator)
    else:
        dec = (Decimal(r.numerator) / Decimal(r.denominator)).quantize(Decimal(1).scaleb(-places))
        text = format(dec, "f").rstrip("0").rstrip(".") or "0"
    return {"result": text, "fraction": f"{r.numerator}/{r.denominator}" if r.denominator != 1 else str(r.numerator),
            "exact": all(p in (2, 5) for p in _small_primes(r.denominator))}


def _small_primes(n: int):
    p, out = 2, []
    while p * p <= n and p < 10_000:
        while n % p == 0:
            out.append(p)
            n //= p
        p += 1
    if n > 1:
        out.append(n)
    return out


# unit -> (dimension, factor to SI base)
UNITS = {
    "m": ("length", "1"), "km": ("length", "1000"), "cm": ("length", "0.01"), "mm": ("length", "0.001"),
    "mi": ("length", "1609.344"), "yd": ("length", "0.9144"), "ft": ("length", "0.3048"), "in": ("length", "0.0254"),
    "kg": ("mass", "1"), "g": ("mass", "0.001"), "mg": ("mass", "0.000001"), "lb": ("mass", "0.45359237"),
    "oz": ("mass", "0.028349523125"), "t": ("mass", "1000"),
    "s": ("time", "1"), "ms": ("time", "0.001"), "min": ("time", "60"), "h": ("time", "3600"), "d": ("time", "86400"),
    "wk": ("time", "604800"),
    "l": ("volume", "0.001"), "ml": ("volume", "0.000001"), "gal": ("volume", "0.003785411784"), "m3": ("volume", "1"),
    "b": ("data", "1"), "kb": ("data", "1000"), "mb": ("data", "1000000"), "gb": ("data", "1000000000"),
    "kib": ("data", "1024"), "mib": ("data", "1048576"), "gib": ("data", "1073741824"), "bit": ("data", "0.125"),
    "kmh": ("speed", "0.27777777777777777778"), "mph": ("speed", "0.44704"), "mps": ("speed", "1"),
}


def convert(value, frm: str, to: str) -> str:
    frm, to, v = frm.lower(), to.lower(), Decimal(str(value))
    temps = {"c", "f", "k"}
    if frm in temps and to in temps:
        k = v + Decimal("273.15") if frm == "c" else (v - 32) * 5 / 9 + Decimal("273.15") if frm == "f" else v
        out = k - Decimal("273.15") if to == "c" else (k - Decimal("273.15")) * 9 / 5 + 32 if to == "f" else k
    else:
        if frm not in UNITS or to not in UNITS:
            raise ValueError(f"unknown unit; supported: {sorted(UNITS) + sorted(temps)}")
        if UNITS[frm][0] != UNITS[to][0]:
            raise ValueError(f"cannot convert {UNITS[frm][0]} to {UNITS[to][0]}")
        out = v * Decimal(UNITS[frm][1]) / Decimal(UNITS[to][1])
    s = format(out.quantize(Decimal("1e-12")).normalize(), "f")
    return s if "." not in s else s.rstrip("0").rstrip(".")


def handle(request: dict) -> dict:
    """{"expr": "1.1 + 2.2", "variables"?: {...}, "places"?: 18} or {"op": "convert", "value", "from", "to"}."""
    try:
        if request.get("op") == "convert":
            return {"ok": True, "value": convert(request.get("value", 0), str(request.get("from", "")),
                                                 str(request.get("to", "")))}
        places = int(request.get("places", 18))
        if not 0 <= places <= 40:
            raise ValueError("places must be 0-40")
        return {"ok": True, **evaluate(request.get("expr"), request.get("variables"), places)}
    except (ValueError, TypeError, SyntaxError, ArithmeticError) as e:
        return {"ok": False, "error": str(e)[:200]}
