"""Solver for Moltbook's anti-spam verification challenges.

Challenges are obfuscated lobster/physics word problems with two numbers and one operation,
e.g. "A] lO^bSt-Er S[wImS aT/ tW]eNn-Tyy mE^tE[rS aNd] SlO/wS bY^ fI[vE" -> 20 - 5 = 15.00.

Moltbook auto-suspends an account whose last 10 challenge attempts all failed (wrong OR expired),
so this solver is deliberately conservative: it returns (answer, confident). Callers must not
submit a non-confident answer and must stop creating content after repeated failures
(see client.CircuitBreaker)."""
from __future__ import annotations

import re

UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
         "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000}

# operation cue phrases (matched on cleaned, collapsed text)
OPS = {
    "-": ["slows by", "slow by", "loses", "lose", "minus", "decreases by", "decrease by", "drops by", "drop by",
          "subtract", "less than", "reduced by", "reduces by", "falls by", "fewer", "gives away", "takes away",
          "sheds", "loses speed", "remaining", "left after"],
    "+": ["speeds up by", "speed up by", "gains", "gain", "adds", "add", "plus", "increases by", "increase by",
          "more than", "accelerates by", "grows by", "total of", "combined", "together", "sum", "and then gets",
          "picks up", "rises by", "faster by"],
    "*": ["times", "multiplied by", "multiply", "product of", "doubles" , "triples"],
    "/": ["divided by", "divide", "split into", "split among", "shared among", "per each", "halves", "ratio of"],
}


def collapse(s: str) -> str:
    """Remove repeated consecutive letters: 'twenntyy' -> 'tweny'. Applied to BOTH sides of comparisons."""
    return re.sub(r"(.)\1+", r"\1", s)


_UNITS_C = {collapse(k): v for k, v in UNITS.items()}
_TENS_C = {collapse(k): v for k, v in TENS.items()}
_SCALES_C = {collapse(k): v for k, v in SCALES.items()}
_ALL_C = {**_UNITS_C, **_TENS_C, **_SCALES_C}


def clean(text: str) -> str:
    t = re.sub(r"[^A-Za-z0-9.\s]", "", text or "")   # drop scattered symbols, keep digits/decimal points
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


def _merge_shattered(tokens: list[str]) -> list[str]:
    """Join adjacent fragments when the join forms a number word ('twen ty' -> 'twenty')."""
    out, i = [], 0
    while i < len(tokens):
        joined = None
        for span in (3, 2):
            if i + span <= len(tokens):
                cand = "".join(tokens[i:i + span])
                if collapse(cand) in _ALL_C and not all(collapse(t) in _ALL_C for t in tokens[i:i + span]):
                    joined = (cand, span)
                    break
        if joined:
            out.append(joined[0])
            i += joined[1]
        else:
            out.append(tokens[i])
            i += 1
    return out


def extract_numbers(text: str) -> list[float]:
    tokens = _merge_shattered(clean(text).split())
    nums: list[float] = []
    cur, active = 0, False
    for tok in tokens + ["<end>"]:
        if re.fullmatch(r"\d+(\.\d+)?", tok):
            if active:
                nums.append(cur)
                cur, active = 0, False
            nums.append(float(tok))
            continue
        c = collapse(re.sub(r"[^a-z]", "", tok))
        if c in _UNITS_C:
            cur += _UNITS_C[c]
            active = True
        elif c in _TENS_C:
            if active and cur % 100 != 0 and cur % 10 == 0 and cur > 0:  # 'twenty thirty' -> two numbers
                nums.append(cur)
                cur = 0
            cur += _TENS_C[c]
            active = True
        elif c in _SCALES_C and active:
            cur = (cur or 1) * _SCALES_C[c]
        elif c in ("and",) and active:
            continue  # 'one hundred and five'
        else:
            if active:
                nums.append(float(cur))
                cur, active = 0, False
    return nums


def detect_ops(text: str) -> set[str]:
    t = collapse(" ".join(_merge_shattered(clean(text).split())))
    found = set()
    for op, cues in OPS.items():
        for cue in cues:
            if re.search(r"\b" + re.escape(collapse(cue)) + r"\b", t):
                found.add(op)
                break
    return found


def solve(challenge_text: str) -> tuple[str | None, bool, str]:
    """Return (answer 'N.NN' or None, confident, explanation)."""
    nums = extract_numbers(challenge_text)
    ops = detect_ops(challenge_text)
    if len(nums) != 2:
        return None, False, f"expected 2 numbers, found {nums}"
    if len(ops) != 1:
        return None, False, f"expected exactly 1 operation, found {sorted(ops) or 'none'}"
    a, b = nums
    op = ops.pop()
    if op == "/" and b == 0:
        return None, False, "division by zero"
    val = {"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else 0}[op]
    return f"{val:.2f}", True, f"{a:g} {op} {b:g}"
