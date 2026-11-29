"""Goldloop's own knowledge vault on the server (not GitHub).

The repo's knowledge/ folder is only the starting copy. On start, ensure() copies anything new from it into
/data/vault (never overwriting what the server learned), and every module reads and writes the vault through
GOLDLOOP_KNOWLEDGE. The daily internet scan (scout, 36 product hunters, video lessons, weekly tool hunt) runs on
the server itself from hq/loop.py, and its results stay in the vault: no GitHub Actions, no pushes.
"""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "knowledge"


def path(data_dir=None):
    return Path(os.environ.get("GOLDLOOP_KNOWLEDGE") or Path(data_dir or os.environ.get("MINTMOGUL_DATA", "/data")) / "vault")


def ensure(data_dir=None):
    """Create/refresh the vault from the repo seed: copy files that are missing; keep everything the server wrote.
    lessons.jsonl is merged by id (server copy wins)."""
    import json
    v = path(data_dir)
    v.mkdir(parents=True, exist_ok=True)
    if SEED.exists() and SEED.resolve() != v.resolve():
        for f in SEED.rglob("*"):
            if f.is_file() and ".git" not in f.parts:
                dst = v / f.relative_to(SEED)
                if f.name == "lessons.jsonl" and dst.exists():
                    rows = {}
                    for src in (f, dst):                         # seed first, server second (server wins)
                        for line in src.read_text().splitlines():
                            try:
                                r = json.loads(line)
                                rows[r.get("id")] = r
                            except Exception:
                                pass
                    dst.write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
                elif not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
    os.environ["GOLDLOOP_KNOWLEDGE"] = str(v)
    return v
