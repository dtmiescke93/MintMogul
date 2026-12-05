"""Skillmesh: every AI call anywhere in the project gets the right skills and the learned "what works" brief.

One rule for the whole project: whatever skill or learning is added, every brain, agent and worker uses it. This is
the place that makes that true. It sits in the three brain doors every part of the project goes through:

  hq.freebrain.chat      Goldloop HQ agents: specialists, hunters, overseers, freelance desk, seodata, searchpool...
  midas.llm.chat / ask   MIDAS: engine, scouts, council, creative, program brain, agent chat...
  sellbird free brain    Sellbird cold email (tools/sellbird/sellbird/free_brain.py)

enrich(messages) adds, once per call (skipped when the system prompt already has a playbook):
  - the expert skills for the job the text is about (hq.playbooks.guess_job -> for_job: all 11 skill repos)
  - the toolsense brief: which tools, feeds, scout teams, skills and models work best right now (learned by
    midas.toolsense from real results, shared through data/toolsense_brief.txt)

observe(kind, name, ok, ms) logs any call's result to data/toolsense_hq.jsonl; midas.toolsense.learn folds it in, so
models and HQ agents are learned the same way as MIDAS tools. SKILLMESH=off turns enrichment off.
"""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MIDAS_DATA") or os.environ.get("MINTMOGUL_DATA") or ROOT / "data")
BRIEF = DATA / "toolsense_brief.txt"
LOG = DATA / "toolsense_hq.jsonl"
MARK = "Expert playbook"
MAX_ADD = int(os.environ.get("SKILLMESH_CHARS", "2600"))


def _on():
    return os.environ.get("SKILLMESH", "on").strip().lower() not in ("0", "off", "false", "no")


def brief(max_age=2 * 86400):
    try:
        if BRIEF.exists() and time.time() - BRIEF.stat().st_mtime < max_age:
            return BRIEF.read_text(errors="replace")[:1400]
    except Exception:
        pass
    return ""


def save_brief(text):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        BRIEF.write_text(text or "")
    except Exception:
        pass


def addition(text, job=None):
    """The text to add to a call about `text` ('' when nothing fits)."""
    from hq import playbooks
    j = job or playbooks.guess_job(text)
    parts = []
    if j:
        pb = playbooks.for_job(j, text[:300], chars=MAX_ADD - 400)
        if pb:
            parts.append(pb)
    b = brief()
    if b and (j in (None, "research", "plan", "growth", "pricing", "launch", "measure") or "product" in text.lower()):
        parts.append(b)
    return "\n\n".join(parts)[:MAX_ADD]


def enrich(messages, job=None):
    """Messages with the skills + brief added to the system message. Never raises; returns the input on any error."""
    try:
        if not _on() or not isinstance(messages, list) or not messages:
            return messages
        texts = [m.get("content") for m in messages if isinstance(m.get("content"), str)]
        whole = "\n".join(texts)
        if MARK in whole or len(whole) < 60:
            return messages
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"
                     and isinstance(m.get("content"), str)), whole)
        add = addition(user, job)
        if not add:
            return messages
        out = [dict(m) for m in messages]
        if out[0].get("role") == "system" and isinstance(out[0].get("content"), str):
            out[0]["content"] = out[0]["content"] + "\n\n" + add
        else:
            out.insert(0, {"role": "system", "content": add})
        return out
    except Exception:
        return messages


def observe(kind, name, ok=True, ms=0.0, yield_=0.0, variant="", note=""):
    """Log one result for toolsense to learn from. Never raises."""
    if not _on():
        return
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps({"ts": time.time(), "kind": kind, "name": str(name)[:80], "variant": str(variant)[:80],
                                "ok": bool(ok), "ms": float(ms or 0), "yield": float(yield_ or 0),
                                "note": str(note)[:200]}) + "\n")
    except Exception:
        pass


def drain():
    """Read and clear the HQ log (midas.toolsense.learn calls this)."""
    try:
        if not LOG.exists():
            return []
        tmp = LOG.with_suffix(".reading")
        LOG.replace(tmp)
        rows = [json.loads(x) for x in tmp.read_text().splitlines() if x.strip()]
        tmp.unlink()
        return rows
    except Exception:
        return []
