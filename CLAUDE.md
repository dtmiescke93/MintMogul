Read docs/STATE.md and the end of docs/SESSION_LOG.md first (the SessionStart hook prints both): project memory. Before finishing, update STATE.md if keys/accounts/decisions/open items changed, and add a short dated entry to SESSION_LOG.md.

See AGENTS.md for the project rules (whole-project rule: anything added is wired for all of it).

Code map: graphify-out/ (rebuilt by .github/workflows/graphify.yml on every push, offline, free). Before grepping for
how parts connect, read graphify-out/GRAPH_REPORT.md and query the graph: `python3 ops/graph_query.py <name> [hops]`.
The workflow pushes a "[graphify]" commit to the branch: `git pull --rebase` before pushing.
