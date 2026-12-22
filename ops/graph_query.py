"""Query the graphify code map without installing graphify: python3 ops/graph_query.py <name> [hops]
Prints the matching nodes (file, kind) and everything within N hops (default 1)."""
import json
import sys
from pathlib import Path

import subprocess

root = Path(__file__).resolve().parent.parent
local = root / "graphify-out" / "graph.json"
if local.exists():
    g = json.loads(local.read_text())
else:      # the workflow publishes the full graph to the code-map branch
    subprocess.run(["git", "-C", str(root), "fetch", "-q", "origin", "+code-map:refs/remotes/origin/code-map"], check=False)
    g = json.loads(subprocess.run(["git", "-C", str(root), "show", "origin/code-map:graph.json"], capture_output=True,
                                  text=True, check=True).stdout)
nodes = {n.get("id"): n for n in g.get("nodes", [])}
edges = g.get("links") or g.get("edges") or []
q, hops = (sys.argv[1] if len(sys.argv) > 1 else "").lower(), int(sys.argv[2]) if len(sys.argv) > 2 else 1
adj = {}
for e in edges:
    a, b = e.get("source"), e.get("target")
    adj.setdefault(a, []).append((b, e.get("relation") or e.get("type") or ""))
    adj.setdefault(b, []).append((a, e.get("relation") or e.get("type") or ""))
label = lambda n: f"{n.get('label') or n.get('name') or n.get('id')}  [{n.get('file_type') or n.get('type') or ''}] {n.get('source_file') or n.get('file') or ''}"  # noqa: E731
hits = [i for i, n in nodes.items() if q in str(n.get("label") or n.get("name") or i).lower()][:12]
for h in hits:
    print("*", label(nodes[h]))
    seen, frontier = {h}, [h]
    for d in range(hops):
        nxt = []
        for f in frontier:
            for t, rel in adj.get(f, [])[:40]:
                if t not in seen and t in nodes:
                    seen.add(t)
                    nxt.append(t)
                    print("  " * (d + 1) + f"- {rel}: {label(nodes[t])}")
        frontier = nxt
if not hits:
    print("no node matches", q)
