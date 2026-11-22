"""Text Similarity & Dedupe: near-duplicate detection, similarity scores and keyword extraction without
embeddings or a GPU. Agents use it to drop duplicate results, spot spam and repeated posts, and cluster text."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

STOP = set("""a an the and or but if then of to in on for with at by from as is are was were be been being it its this
that these those i you he she we they them our your their not no yes do does did so than too very can will just
about into over after before more most such only own same other some any each few""".split())


def words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", t.lower())


def shingles(t: str, k: int = 3) -> set[str]:
    w = words(t)
    return {" ".join(w[i:i + k]) for i in range(max(len(w) - k + 1, 1))} if w else set()


def jaccard(a: str, b: str, k: int = 3) -> float:
    sa, sb = shingles(a, k), shingles(b, k)
    return len(sa & sb) / len(sa | sb) if sa | sb else 1.0


def cosine(a: str, b: str) -> float:
    ca, cb = Counter(w for w in words(a) if w not in STOP), Counter(w for w in words(b) if w not in STOP)
    dot = sum(ca[w] * cb[w] for w in ca)
    na, nb = math.sqrt(sum(v * v for v in ca.values())), math.sqrt(sum(v * v for v in cb.values()))
    return dot / (na * nb) if na and nb else 0.0


def simhash(t: str, bits: int = 64) -> int:
    v = [0] * bits
    for w, c in Counter(words(t)).items():
        h = int.from_bytes(hashlib.blake2b(w.encode(), digest_size=8).digest(), "big")
        for i in range(bits):
            v[i] += c if h >> i & 1 else -c
    return sum(1 << i for i in range(bits) if v[i] > 0)


def dedupe(texts: list[str], threshold: float = 0.8) -> dict:
    keep, groups = [], {}
    sh = [shingles(t) for t in texts]
    for i in range(len(texts)):
        for j in keep:
            u = sh[i] | sh[j]
            if u and len(sh[i] & sh[j]) / len(u) >= threshold:
                groups.setdefault(j, []).append(i)
                break
        else:
            keep.append(i)
    return {"unique_indices": keep, "duplicates": {str(k): v for k, v in groups.items()},
            "removed": len(texts) - len(keep)}


def keywords(t: str, n: int = 10) -> list[dict]:
    w = [x for x in words(t) if x not in STOP and len(x) > 2 and not x.isdigit()]
    c = Counter(w)
    bigrams = Counter(f"{a} {b}" for a, b in zip(w, w[1:], strict=False))
    scored = [(k, v * (1 + math.log(len(k)))) for k, v in c.items()] + \
             [(k, v * 2.5) for k, v in bigrams.items() if v >= 2]
    return [{"term": k, "score": round(s, 2)} for k, s in sorted(scored, key=lambda x: -x[1])[:n]]


def handle(request: dict) -> dict:
    """{"op": "compare", "a", "b"} | {"op": "dedupe", "texts", "threshold"?} | {"op": "keywords", "text", "n"?}"""
    op = request.get("op", "compare")
    try:
        if op == "compare":
            a, b = request.get("a"), request.get("b")
            if not (isinstance(a, str) and isinstance(b, str)):
                raise ValueError("'a' and 'b' (strings) required")
            j, c = jaccard(a, b), cosine(a, b)
            ham = bin(simhash(a) ^ simhash(b)).count("1")
            return {"ok": True, "jaccard": round(j, 4), "cosine": round(c, 4), "simhash_distance": ham,
                    "near_duplicate": j >= 0.8 or ham <= 3}
        if op == "dedupe":
            t = request.get("texts")
            if not (isinstance(t, list) and all(isinstance(x, str) for x in t)) or not 1 <= len(t) <= 2000:
                raise ValueError("'texts' (1-2000 strings) required")
            th = float(request.get("threshold", 0.8))
            if not 0 < th <= 1:
                raise ValueError("threshold must be in (0, 1]")
            return {"ok": True, **dedupe(t, th)}
        if op == "keywords":
            if not isinstance(request.get("text"), str):
                raise ValueError("'text' (string) required")
            return {"ok": True, "keywords": keywords(request["text"], min(int(request.get("n", 10)), 50))}
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)[:200]}
    return {"ok": False, "error": "op must be compare, dedupe or keywords"}
