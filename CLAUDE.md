Read docs/STATE.md and the end of docs/SESSION_LOG.md first (the SessionStart hook prints both): project memory. Before finishing, update STATE.md if keys/accounts/decisions/open items changed, and add a short dated entry to SESSION_LOG.md.

See AGENTS.md for the project rules (whole-project rule: anything added is wired for all of it).

Code map: the `code-map` branch (graphify GRAPH_REPORT.md + graph.json + graph.html, rebuilt by
.github/workflows/graphify.yml on every push, offline, free; the SessionStart hook prints the report). Before grepping
for how parts connect, query it: `python3 ops/graph_query.py <name> [hops]`.
