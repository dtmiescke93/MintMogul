"""Text Chunker: splits documents into retrieval-ready chunks that respect structure (Markdown headings,
paragraphs, sentences, code fences), with overlap, offsets, heading paths and token estimates."""
from __future__ import annotations

import hashlib
import re

HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


def estimate_tokens(text: str) -> int:
    """~4 chars/token for English prose, adjusted for words and symbols (within ~15% of common BPE tokenizers)."""
    if not text:
        return 0
    words = len(re.findall(r"\w+", text))
    symbols = len(re.findall(r"[^\w\s]", text))
    return max(1, round(0.75 * words + 0.5 * symbols + 0.1 * len(text) / 4 + len(re.findall(r"[^\x00-\x7f]", text)) * 0.5))


def _blocks(text: str):
    """Yield (heading_path, block_text, start_offset) keeping code fences intact."""
    path, buf, start, pos, in_code = [], [], 0, 0, False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        m = HEADING.match(line.rstrip("\n")) if not in_code else None
        if m:
            if "".join(buf).strip():
                yield list(path), "".join(buf), start
            level = len(m.group(1))
            path = path[:level - 1] + [m.group(2).strip()]
            buf, start = [line], pos
        elif not in_code and not line.strip() and "".join(buf).strip():
            buf.append(line)
            yield list(path), "".join(buf), start
            buf, start = [], pos + len(line)
        else:
            if not buf:
                start = pos
            buf.append(line)
        pos += len(line)
    if "".join(buf).strip():
        yield list(path), "".join(buf), start


def _split_big(block: str, max_tokens: int):
    if estimate_tokens(block) <= max_tokens or block.lstrip().startswith("```"):
        return [block]
    parts, cur = [], ""
    for s in SENT.split(block):
        if cur and estimate_tokens(cur + " " + s) > max_tokens:
            parts.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}" if cur else s
        while estimate_tokens(cur) > max_tokens:  # one huge sentence: hard split on words
            words = cur.split(" ")
            half = max(1, len(words) // 2)
            parts.append(" ".join(words[:half]))
            cur = " ".join(words[half:])
    if cur:
        parts.append(cur)
    return parts


def chunk(text: str, max_tokens: int = 400, overlap_tokens: int = 40) -> list[dict]:
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    if not 20 <= max_tokens <= 8000 or overlap_tokens < 0:
        raise ValueError("max_tokens must be 20-8000 and overlap_tokens >= 0")
    overlap_tokens = min(overlap_tokens, max_tokens // 2 - 1)  # overlap can never exceed half a chunk
    pieces = []
    for path, block, start in _blocks(text):
        for part in _split_big(block, max_tokens):
            pieces.append((path, part.strip(), start))
    chunks, cur, cur_path, cur_start = [], "", [], 0
    for path, part, start in pieces:
        if cur and (estimate_tokens(cur + "\n\n" + part) > max_tokens or path != cur_path):
            chunks.append((cur_path, cur, cur_start))
            same = path[:1] == cur_path[:1]  # overlap only within the same top-level section
            tail = " ".join(cur.split(" ")[-max(1, overlap_tokens * 3 // 4):]) if overlap_tokens and same else ""
            cur, cur_start, cur_path = (tail + "\n\n" + part if tail else part), start, path
        elif not cur:
            cur, cur_start, cur_path = part, start, path
        else:
            cur = f"{cur}\n\n{part}"
    if cur:
        chunks.append((cur_path, cur, cur_start))
    return [{"index": i, "text": t, "tokens": estimate_tokens(t), "heading_path": p, "start": s,
             "id": hashlib.sha256(f"{i}:{s}:{t}".encode()).hexdigest()[:16]} for i, (p, t, s) in enumerate(chunks)]


def handle(request: dict) -> dict:
    """{"text": str, "max_tokens"?: int, "overlap_tokens"?: int} or {"op": "count", "text": str}."""
    t = request.get("text")
    if not isinstance(t, str):
        return {"ok": False, "error": "field 'text' (string) is required"}
    if len(t) > 2_000_000:
        return {"ok": False, "error": "text too long (max 2,000,000 chars)"}
    if request.get("op") == "count":
        return {"ok": True, "tokens": estimate_tokens(t), "chars": len(t)}
    try:
        cs = chunk(t, int(request.get("max_tokens", 400)), int(request.get("overlap_tokens", 40)))
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "chunks": cs, "n": len(cs), "total_tokens": estimate_tokens(t)}
