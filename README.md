# MIDAS (Northvale Supply Co)

MIDAS is the owner's selling software. It researches what sells, finds US suppliers that dropship single units, and
sells genuine, popular products on Walmart, Amazon, eBay and Etsy, plus digital products on Gumroad, Payhip and Etsy.

- `midas/`: the app (engine, research teams, distributors, restock finder, digital products, dashboard).
  Run it with `python ops/run_all.py` (public address and dashboard on port 8787).
- `midas/catalog/`: the 15 software tools sold as downloads (each has its own tests).
- `hq/`: shared tools used by MIDAS (free AI brain, browser, robots.txt check, search pool, playbooks).
- `docs/STATE.md`: current state, keys, owner rules and open items. Read it first.
- `AGENTS.md`: project rules.

Tests: `cd midas && python -m pytest -q tests` and `python -m pytest -q tests` (shared tools).
Deploy: see docs/STATE.md ("Deploy").

The repository and the Fly app keep their old name (`mintmogul`); the MintMogul storefront itself was removed on
2026-12-09.
