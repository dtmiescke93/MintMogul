# MintMogul / Goldloop: project rules for anyone (person or AI) changing this repo

## Whole-project rule
Anything added to the project is added for ALL of it. A new skill, tool, data source or learning loop must reach
every brain and worker, not one module:

- Skills: put the repo/files under vendor/ and register the pack in hq/playbooks.py (ROOT or EXTRA) and the jobs
  in JOBS / GUESS. hq/skillmesh.py then gives them to every AI call: hq.freebrain (HQ agents), midas.llm (MIDAS)
  and Sellbird's free brain.
- Learning: report results with midas.toolsense.record (MIDAS) or hq.skillmesh.observe (anywhere else). toolsense
  learns from them daily and its brief reaches every brain through skillmesh.
- Public text goes through midas/voice.py (humanizer). Public pages are checked by midas/design_check.py (Hallmark).
- CI and deploy check out submodules, so linked skill repos ship with the code.

## Coding: Ponytail
Anyone (person or AI) writing code here follows Ponytail's lazy-senior-dev rules: vendor/skills-ponytail/AGENTS.md.
The smallest complete change; reuse before adding; never cut validation, safety or anything asked for. Every AI call
in the project runs in Ponytail lean mode through hq/skillmesh.py (PONYTAIL=full; lite / ultra / off).

## Token savers (all on, hq/tokensaver.py)
Ponytail lean answers; Caveman terse voice on internal calls only; Headroom-style input compression (real Headroom
when `pip install headroom-ai` is present); a 12-hour answer cache for low-temperature calls. Switches: PONYTAIL,
CAVEMAN, TOKENSAVER_COMPRESS, TOKENSAVER_CACHE_HOURS, TOKENSAVER=off for all. People coding on this repo can also use
RTK (rtk-ai/rtk) to shrink shell output in their own agent.

## Standing rules
Keys only in GitHub secrets. No ad spend before real sales. US suppliers by default. No stealth scraping, robots.txt
always obeyed. Nothing public or paid without the owner's yes.

## Disk (Fly volume)
midas/midas/janitor.py runs daily, keep-first: expired caches, temp files, old log rows and the files of dead products with no sales or orders are deleted; money, products, learning, subscribers, backups (7 newest) and every file of a live or sold product are kept. It measures every kind of data daily, learns how fast each grows (MB/day), forecasts days until full, and cleans only as hard as that forecast needs, squeezing the fastest-growing deletable kind first. Switches: JANITOR, JANITOR_DRY_RUN, DATA_BUDGET_MB (800), DEAD_DAYS (90). Agent tool: storage (usage|forecast|last|preview|clean).
