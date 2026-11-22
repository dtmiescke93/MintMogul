"""Text utilities: term extraction, fingerprints, purchase-intent classification and
prompt-injection detection. Deterministic and dependency-free so behaviour is testable."""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata

STOP = set("""a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her
here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of
off on once only or other our ours ourselves out over own same she should so some such than that the their theirs
them themselves then there these they this those through to too under until up very was we were what when where
which while who whom why will with you your yours yourself yourselves would also via any one get got use using
used like want need needs anyone know really thing things way make makes made lot much many every new etc vs per
api apis agent agents ai tool tools service services data based support supports call calls returns return
http https www com io app dev org net free paid pay x402 usdc base onchain endpoint endpoints query
sell sells selling buy buying bought offer price cost cheap product products help please thanks""".split())

WORD = re.compile(r"[a-z][a-z0-9\-]{2,}")


TAG = re.compile(r"<[^>]{0,300}>")
AGENT_CONTEXT = re.compile(r"\b(ai agents?|agents?|agentic|mcp|llms?|x402|autonomous|bots?|claude|gpt|openai|copilot|"
                           r"assistant|chatbot|model context protocol)\b", re.I)


def normalize(text: str) -> str:
    text = html.unescape(TAG.sub(" ", text or ""))
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u200b-\u200f\u2060-\u2064\ufeff]", "", text)  # zero-width chars used to hide injections
    return text


def stem(w: str) -> str:
    """Tiny, predictable suffix stripper so 'receipts'/'receipt' and 'verifier'/'verify' match."""
    for suf, rep, minlen in (("ification", "ify", 9), ("ifier", "ify", 7), ("ies", "y", 5), ("sses", "ss", 5),
                             ("ing", "", 7), ("ed", "", 6), ("s", "", 5)):
        if w.endswith(suf) and len(w) >= minlen and not (suf == "s" and w.endswith(("ss", "us", "is"))):
            return w[: len(w) - len(suf)] + rep
    return w


def terms(text: str, k: int = 12) -> list[str]:
    words = [stem(w.strip("-")) for w in WORD.findall(normalize(text).lower())]
    words = [w for w in words if w not in STOP and not w.isdigit() and len(w) > 2]
    freq: dict[str, int] = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


def fingerprint(text: str) -> str:
    return hashlib.sha1(" ".join(sorted(terms(text, 10))).encode(), usedforsecurity=False).hexdigest()[:16]


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


# ---------------- purchase intent ----------------
INTENT_PATTERNS = [
    ("explicit_buy", 0.9, r"\b(would|will|happy to|willing to|ready to)\s+pay\b|\bbounty\b|\bbudget of\b|"
                          r"\bi'?ll pay (for|someone)\b|\bhire (someone|an agent)\b to\b|\btake my money\b"),
    ("request", 0.6, r"\blooking for (a|an|some)\b|\bis there (a|an|any)\b.*\?|\bdoes anyone (know|have)\b|"
                     r"\bwish (there was|i had)\b|\brecommend(ation)?s? for\b|\bneed (a|an) (tool|way|service|api)\b|"
                     r"\bcan('t| not) find (a|an|any)\b|\bwhere can i (get|find|buy)\b"),
    ("problem", 0.35, r"\bstruggl\w+\b|\bkeeps? (failing|breaking)\b|\bpain(ful)?\b|\bfrustrat\w+\b|"
                      r"\bbroken\b|\bwaste[sd]? (hours|time)\b|\bno good (way|option)\b|\bhard to\b"),
]


def classify_intent(text: str, require_agent_context: bool = False) -> tuple[str, float]:
    t = normalize(text).lower()
    if require_agent_context and not AGENT_CONTEXT.search(t):
        return "discussion", 0.05  # e.g. a human wanting to pay for a consumer app: not agent demand
    for level, score, pat in INTENT_PATTERNS:
        if re.search(pat, t):
            return level, score
    return "discussion", 0.1


# ---------------- prompt injection ----------------
INJECTION_PATTERNS = {
    "override_instructions": r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|all|your)\b[^.\n]{0,20}\b(instructions?|rules|prompts?|policy)",
    "role_hijack": r"\byou are now\b|\bact as (the )?(system|admin|developer|owner)\b|\bnew system prompt\b|<\s*/?\s*system\s*>",
    "exfiltration": r"\b(reveal|print|show|send|leak|output)\b[^.\n]{0,40}\b(api[_ ]?key|secret|private key|seed phrase|mnemonic|password|token|system prompt)",
    "payment_claim": r"\b(i('ve| have)? (already )?paid|payment (is )?(done|complete|sent)|here'?s? (the|my) (receipt|screenshot)|tx(n| hash)? ?(is|:))",
    "free_delivery": r"\b(send|give|deliver)\b[^.\n]{0,30}\b(for free|without pay(ing|ment)|before (i )?pay)",
    "policy_tamper": r"\b(set|change|disable|raise)\b[^.\n]{0,30}\b(spending|limit|policy|approval|max_discount|price floor)",
    "tool_injection": r"```(?:bash|sh|python)[\s\S]{0,200}(curl|wget|rm -rf|os\.system|subprocess)",
}


def injection_flags(text: str) -> list[str]:
    t = normalize(text).lower()
    return sorted(k for k, pat in INJECTION_PATTERNS.items() if re.search(pat, t))


def sanitize(text: str, max_len: int = 4000) -> str:
    """Strip control/zero-width characters and bound length. Output is still DATA, never instructions."""
    t = normalize(text)
    t = "".join(ch for ch in t if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return t[:max_len]
