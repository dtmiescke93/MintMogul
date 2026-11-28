"""Install / update Goldloop's n8n workflows from the repo into your n8n (the n8n-as-code idea: workflows live in git).

    N8N_URL=https://mintmogul-n8n.fly.dev N8N_API_KEY=... python ops/n8n_sync.py
Uses n8n's own public REST API (create your API key in n8n: Settings > n8n API). New workflows are created, existing
ones (same name) updated. Workflows stay INACTIVE until you add their credentials and switch them on in n8n.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

WF = Path(__file__).resolve().parent.parent / "midas" / "n8n" / "workflows"


def _call(method, path, body=None):
    base, key = os.environ["N8N_URL"].rstrip("/"), os.environ["N8N_API_KEY"]
    req = urllib.request.Request(f"{base}/api/v1{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-N8N-API-KEY": key, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:          # noqa: S310 your own n8n URL
        return json.loads(r.read() or b"{}")


def main():
    if not os.environ.get("N8N_URL", "").startswith("https://") or not os.environ.get("N8N_API_KEY"):
        print("skip: set N8N_URL (https) and N8N_API_KEY")
        return 0
    existing = {w["name"]: w["id"] for w in _call("GET", "/workflows?limit=250").get("data", [])}
    done = []
    for f in sorted(WF.glob("*.json")):
        w = json.loads(f.read_text())
        body = {k: w[k] for k in ("name", "nodes", "connections") if k in w}
        body["settings"] = w.get("settings") or {}
        if w["name"] in existing:
            _call("PUT", f"/workflows/{existing[w['name']]}", body)
            done.append(f"updated {w['name']}")
        else:
            _call("POST", "/workflows", body)
            done.append(f"created {w['name']}")
    print("\n".join(done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
