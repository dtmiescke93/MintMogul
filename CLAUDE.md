Read docs/STATE.md and the end of docs/SESSION_LOG.md first (the SessionStart hook prints both): project memory. Before finishing, update STATE.md if keys/accounts/decisions/open items changed, and add a short dated entry to SESSION_LOG.md.

See AGENTS.md for the project rules (whole-project rule: anything added is wired for all of it).

Code map: docs/CODE_MAP.md (graphify report, rebuilt by .github/workflows/graphify.yml on every push, offline, free;
the full graph.json/graph.html live on the `code-map` branch). Before grepping for how parts connect, read
docs/CODE_MAP.md and query the graph: `python3 ops/graph_query.py <name> [hops]` (fetches the code-map branch).
The workflow pushes a "[graphify]" commit to the branch: `git pull --rebase` before pushing.
