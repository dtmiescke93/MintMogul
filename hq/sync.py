"""Keep the live app's lessons fresh: every 30 minutes the Goldloop cycle pulls knowledge/lessons.jsonl from GitHub
(where the learner saves new lessons), so new lessons reach the agents without a redeploy.
GOLDLOOP_REPO (default dtmiescke93/MintMogul) and, for a private repo, a read-only GITHUB_TOKEN."""
import json
import os
import time
import urllib.request
from pathlib import Path


def pull(data_dir, every=1800, force=False):
    dest = Path(data_dir) / "knowledge" / "lessons.jsonl"
    if not force and dest.exists() and time.time() - dest.stat().st_mtime < every:
        return None
    repo = os.environ.get("GOLDLOOP_REPO", "dtmiescke93/MintMogul")
    tok = os.environ.get("GOLDLOOP_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/contents/knowledge/lessons.jsonl?ref=main",
                                 headers={"Accept": "application/vnd.github.raw", "User-Agent": "goldloop",
                                          **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:        # noqa: S310 fixed https GitHub API
            raw = r.read().decode()
        rows = [json.loads(x) for x in raw.splitlines() if x.strip()]
    except Exception:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.touch(exist_ok=True)                                  # try again next window, not every cycle
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
    tmp.replace(dest)
    return len(rows)
