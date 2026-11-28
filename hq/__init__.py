"""Goldloop: the owner's own software, one closed loop over every engine it runs (MintMogul + MIDAS today, more later).
Products keep their own names (Wigglebee Books coloring books, MintMogul's tools); Goldloop is never shown to customers.

  money      treasury.py  one consolidated REAL P&L; profit from any engine funds the growth of the others
  events     bus.py       one stream of real sales, tasks and alerts -> phone (ntfy) + n8n, tagged by engine
  ops        loop.py      the Goldloop cycle the supervisor runs every 5 minutes; writes status.json for the dashboard
  name       brand.py     the software's own name (GOLDLOOP_NAME; private, owner-facing only)
"""
