"""Secret & PII Redactor: strips credentials, wallet secrets and personal data from text before an agent logs,
posts, stores or sends it to another model. Deterministic regex + checksum validation, no network."""
from __future__ import annotations

import re

# (kind, pattern, validator)
def _luhn(s: str) -> bool:
    d = [int(c) for c in re.sub(r"\D", "", s)]
    if not 13 <= len(d) <= 19:
        return False
    tot = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            n -= 9 if n > 9 else 0
        tot += n
    return tot % 10 == 0


def _iban(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if not 15 <= len(s) <= 34:
        return False
    r = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in r)) % 97 == 1


RULES = [
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"), None),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9\-_]{20,}"), None),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9\-_]{20,}"), None),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"), None),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), None),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), None),
    ("stripe_key", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"), None),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"), None),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), None),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]{20,}=*"), None),
    ("evm_private_key", re.compile(r"(?<![0-9a-fA-Fx])(?:0x)?[0-9a-fA-F]{64}(?![0-9a-fA-F])"), None),
    ("seed_phrase", re.compile(r"\b(?:[a-z]{3,8}\s+){11}[a-z]{3,8}(?:\s+[a-z]{3,8}){0,12}\b"), None),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), None),
    ("credit_card", re.compile(r"\b(?:\d[ -]?){13,19}\b"), _luhn),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"), _iban),
    ("phone", re.compile(r"(?<!\w)\+?\d{1,3}[ .-]?\(?\d{2,4}\)?[ .-]?\d{3,4}[ .-]?\d{3,4}(?!\w)"), None),
    ("ipv4", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"), None),
]
SECRET_KINDS = {"private_key_block", "anthropic_key", "openai_key", "github_token", "aws_access_key", "slack_token",
                "stripe_key", "google_api_key", "jwt", "bearer_token", "evm_private_key", "seed_phrase"}


def scan(text: str, kinds=None) -> list[dict]:
    found, taken = [], []
    for kind, pat, check in RULES:
        if kinds and kind not in kinds:
            continue
        for m in pat.finditer(text):
            if check and not check(m.group(0)):
                continue
            if kind == "seed_phrase" and len(m.group(0).split()) not in (12, 15, 18, 21, 24):
                continue
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append({"kind": kind, "start": m.start(), "end": m.end(), "secret": kind in SECRET_KINDS})
    return sorted(found, key=lambda f: f["start"])


def redact(text: str, kinds=None, mask: str = "[REDACTED:{kind}]") -> dict:
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    hits = scan(text, kinds)
    out, last = [], 0
    for h in hits:
        out.append(text[last:h["start"]])
        out.append(mask.format(kind=h["kind"]))
        last = h["end"]
    out.append(text[last:])
    counts = {}
    for h in hits:
        counts[h["kind"]] = counts.get(h["kind"], 0) + 1
    return {"text": "".join(out), "findings": counts, "contains_secrets": any(h["secret"] for h in hits),
            "safe_to_share": not hits}


def handle(request: dict) -> dict:
    """{"text": str, "kinds"?: [str]}. Never echoes the secrets it finds."""
    t = request.get("text")
    if not isinstance(t, str):
        return {"ok": False, "error": "field 'text' (string) is required"}
    if len(t) > 200_000:
        return {"ok": False, "error": "text too long (max 200,000 chars)"}
    kinds = request.get("kinds")
    if kinds is not None and not (isinstance(kinds, list) and all(isinstance(k, str) for k in kinds)):
        return {"ok": False, "error": "'kinds' must be a list of strings"}
    return {"ok": True, **redact(t, set(kinds) if kinds else None)}
