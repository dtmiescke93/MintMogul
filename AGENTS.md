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

## Websites
Every public page uses midas/midas/webkit.py (shadcn/ui look as plain CSS: tokens, light + dark, themes "northvale"
and "wigglebee", labelled forms, skip link, 44px targets). Skill: vendor/playbooks/northvale/website-kit (job
"website"). Checks: tools/site-quality/render.py (offline lint) and the site-quality workflow (Lighthouse,
axe, phone/desktop screenshots in light and dark). The shadcn MCP is in .mcp.json for React work.

## Free GPU for ad pictures and clips
midas/midas/studio/gpu_kaggle.py sends batches to the owner's ONE Kaggle account (free weekly GPU; budget
GPU_HOURS_WEEK=25) running tools/gpu-kaggle/runner.py: FLUX.1-schnell pictures, Wan2.1-1.3B b-roll, and real-product
composites (the product photo is cut out with rembg and never redrawn, so labels stay true). Ad videos use a finished
free clip before any paid one. Never rotate or create extra free accounts (against Kaggle/Colab rules). Agent tool:
gpu_media. Secrets: KAGGLE_USERNAME + KAGGLE_API_TOKEN (or the older KAGGLE_KEY).

## Owner dashboard
https://<app>/midas/ (forwarded by the public server; MIDAS serves it at its own root). Sign-in page + 30-day signed
cookie (no key in links). Pages: Overview, Products, Stores, Traffic, Sales, Needs you, Settings. Data: midas/midas/hub.py
(real and practice money never mixed; every store listed, set up or not). Traffic: midas/midas/traffic.py (daily counts of
visits by source and Buy-button clicks via /out/<token>/<store>; no cookies, no IPs, bots skipped; only saved store links
are redirect targets). The old screens live at classic.html ("Advanced engine screens" in Settings).

## Sales routing and add-by-link
Real sales are read in every mode (sales_sync every 10 min; practice mode never blocks real bookkeeping). Every sale is
booked once (by sale id), on its product (listing title, saved store link, or name), under its store; refunds and
chargebacks are booked back out once. KDP/Associates reports come in on Sales → Add sales (re-exports book only the
change). The storefront's own checkout (MintMogul ledger) shows as "Northvale storefront (direct)"; the live server never
takes payment on a test network. Add a product by link (Products page, chat tool `add_link`, POST /api/hub/link,
midas/midas/linkdrop.py): own listings become a book's Buy link or their own product (status owner_listed); someone
else's product goes to the commission lane and its quality bar. Amazon pages are never fetched; Gumroad and Printify
are read through their APIs only. Background work runs at low CPU priority and the public server answers "busy" at once
while MIDAS is stuck, so the site stays up.


## Selling sites: the owner's focus (midas/sellsites.py)
Walmart, Amazon, eBay and Etsy are ON. Every other selling site (Gumroad, Payhip, Lulu, Shopify, TikTok Shop, the
Printify Pop-Up store, the direct storefront, the YouTube channel studio, the book/video factory) is ON HOLD: code,
connections and data stay as a backup, but nothing is built, listed or published for them. `sellsites.on(site, db)`
is the one check; the owner setting `sell_sites` (a list) overrides ON. Anything new that sells somewhere must ask it.


## Restock finder (midas/restock.py)
Out-of-stock Walmart pages x US distributor stock, matched by UPC (check digit verified). Official data only:
supplier feeds (owner setting `suppliers`), walmart.io affiliate lookup (WALMART_IO_* secrets) for stock status,
Walmart seller APIs for offer-by-match and inventory. A target needs supplier stock >= 10, Walmart allowed, supplier
returns, an ungated brand (or `brand_approved`), priced at Walmart's reference / MSRP (never above, no undercut: the page is out of stock), and >= $5 profit
after the 15% referral fee and shipping (>= $2.50 when demand is high, the supplier has 100+ units and Walmart is out or
nearly out); listing order: Walmart's own high-demand picks, then the
$15-$50 sweet spot, then highest profit (`rank`). In-stock pages are also joined when demand
is high (Walmart's Assortment Growth recommendations, or >= 200 reviews at 4.0+ stars), priced $3 under the current price (owner setting `undercut`; a `list_all` supplier, default for a "pet" supplier,
skips the demand check and lists its whole catalog; flea/tick pesticides and pet meds are skipped; less if $3 leaves no profit). Scan + list every 90 minutes, every target that passes (no cap; `restock_batch` > 0 caps a run, `restock_scan_limit` lookups a run, default 300, stops on HTTP 429); every 90 min the
listed offers follow the supplier's stock and drop to 0 before it runs out and re-read the page's price (`market`):
when another seller's price shows, ours stays `undercut` under it, climbing when they raise and following them down
(never under our minimum, never above their price or the MSRP). Anti-churn (`_apply_price`, the only place prices
change): one change per listing per day, moves under $1 ignored, at most 15% per change, at most 300 changes a day
store-wide (`reprice_daily_max`). Once a week per listing the bot reprices itself
from real orders (`autotune`): +$1 at 3+ sales a week (never above Walmart's price / MSRP), -$1 for an unsold in-stock
top seller (never below its minimum-profit floor or $3 under its start price). Never scrape Walmart.

## Research teams (midas/research_teams.py)
All four teams (Walmart, Amazon, eBay, Etsy) run at midnight, 6 am, noon and 6 pm Central (`due`), then a cross-store
synthesis. Per site: MARKET (official APIs per focus niche: eBay Browse with seller names, walmart.io Search, Etsy /
Keepa via bestsellers); WEB (Tavily via own key or the owner's Composio; any page, no site rules, owner 2026-12-09;
seller pages first, then TRUSTED data/news; 4 general + 8 niche drill-down searches) and a DEEP READ of the best 6
pages (Tavily extract, full text); STUDY (free brain) then the COUNCIL (up to 3 models + judge + critic; BANNED_MOVE
drops fake reviews, counterfeits, hijacking) for edge moves; PROVE (evidence count per winner -> high/medium/low);
TREND (new/rising/steady/fading vs the last 12 runs); sellers tracked over time (`research_sellers`). CROSS:
products winning on 2+ stores -> `research_cross`, a cross-store lesson, restock keywords, and up to 6 auto focus
niches (`research_focus_auto`; `research_focus_grow=off` stops it). Cost: free by default: searches use the TOP search pages
(`google()` + `bing()` first pages merged in rank order; block/CAPTCHA pages return [] and are never worked around;
fallback hq.browser.search: free-tier keys, DuckDuckGo/Mojeek) and page reads (hq.browser.scan: Obscura/Chrome/Jina/direct) run on our own Fly server;
paid Composio Tavily only if `research_budget_usd` > 0. POPULAR ONLY (owner): a demand score (backing pages + best-seller
pages + site API demand) must reach `research_min_demand` (4); only popular products reach `research_popular`, the
restock demand gate (`popular()`), cross-store, focus growth and lessons. Keeps: `research` table, market-intel signals, lessons in
DATA/knowledge/research.jsonl (hq.learn adds them to every agent's prompts), `research_keywords` (restock rank right
after Walmart's own picks). Store lists (midas/demand_feeds.py, free, from our server): Amazon Best Sellers / Movers & Shakers / Most Wished
For / Hot New Releases (8 categories), Walmart best sellers + search per niche with reviews, seller and STOCK STATUS
(`restock_leads` = out of stock with 200+ reviews at 4.0+, also demand proof for restock), eBay "N sold" counts, Etsy
Bestseller badges, Google Trends + Slickdeals. They count in the demand score (`on_lists`, +2 each, max +4) and fill
Walmart's market rows when walmart.io keys are missing. Every department is an option (`demand_feeds.CATEGORIES`; owner setting `research_categories`,
default all; 8 per run, rotating via `research_cat_cursor`, so all are read daily; dashboard chips). Owner rule: never scan sites
that block bots. Every page read goes through `hq/robots.py`: robots.txt is checked for our honest agent name
(`MintMogulResearch`, no browser disguise) and disallowed pages are never fetched; unreachable robots.txt = skip
this run; a site that answers with a block/CAPTCHA page is added to `blocked_hosts` and never read again. Google's
and Bing's /search disallow bots, so the free search APIs answer instead. Keyed APIs (`_fetch(api=True)`) aren't
scraping and skip the robots check.
Scan before the scan: each research slot starts with `research_teams.scan_check` -> `demand_feeds.preflight`, which
checks every source in `demand_feeds.SOURCES` (store lists, search pages, RSS feeds in `RSS`) against robots.txt and
the blocked list, saves `scan_map`, and the run scans every source that allows bots and skips the rest. Add new
sources to SOURCES/RSS; the dashboard shows which are scanned and why others are skipped.
Open discovery: the web search reads any page that allows bots; a page that backs a popular product is credited in
`research_sources` (`credit_sources`), the most useful are read again every run (`discovered`) and added to the
pre-scan. Pages that never help are never kept.
All search options, none skipped: `research_teams._search` asks Google's and Bing's pages (robots permitting) plus
`hq.browser.search_all` = every configured keyed API (`hq.searchpool.search_every`, each within its free cap) plus
DuckDuckGo and Mojeek; results are interleaved by rank. Per-engine totals: setting `search_engine_counts`.
Next-winners team (`midas/next_winners.py`, runs at the end of every research slot): TREND SCOUT (research history
momentum + early lists: movers, new releases, most wished, trends), EARLY SIGNALS (8 searches on what's next, every
search option, names only if in page text), DEMAND CHECKER (stores x momentum x early lists x web, bonus for rising
but not crowded), JUDGE (council, may only pick found candidates). Saves `next_winners` (products + companies),
adds top 3 to the research focus, writes a lesson. Advice only.
Research resources (owner: 50+): `demand_feeds.RSS` (65 feeds: trend/product discovery, seller communities, marketplace
and retail news, category trade press, seller-tool blogs, store newsrooms, legacy best-seller feeds) read every slot,
and `demand_feeds.RESOURCE_PAGES` (16 guides/trend pages, 4 read in full per run, rotating). All go through the
pre-scan and robots.txt; feeds that fail or say no bots are skipped.
Advisory only: never changes prices, buys, lists or posts. Dashboard: Research page.


## Distributor fit check (owner, 2026-12-09: "it needs to do exactly what we set this up to do")
`midas/known_distributors.py` (41 known US dropship distributors/platforms, owner TOP10 first) is seeded into the
distributor scouts every daily round (`scout_teams.run`). `midas/distributor_fit.py` then checks each one for
EXACTLY our model: US, single-unit dropship, blind ship, Walmart/Amazon/eBay/Etsy allowed, stock+price feed (UPC),
orders+tracking flow; plus fees, brand limits and the documents needed to apply. Every search option + pages that
allow bots; the free brain answers only with quotes really in the pages (else "unknown"). Verdict fits / partly /
no, re-checked every 30 days. Owner ticks paperwork (LLC, EIN, seller's permit, resale cert, bank) on the
Distributors page; each fitting distributor shows "Ready to apply" or what's missing. It never applies or contacts
anyone: applying is the owner's (accounts + agreements).


## Owner console UI ("Orbit", 2026-12-09)
`midas/web/index.html` + `hub.css` (theme tokens: indigo night, gold = money, cyan = machines; Unbounded + Manrope;
Daylight theme via `data-theme="day"`) + `hub.js` (pages) + `nova.js` (page swaps, skeletons, count-up numbers,
chart hover, live status, MIDAS core orbit = engine state, command palette Ctrl/Cmd+K or `/`, gold search button on
phones). New pages keep using hub.js classes (.card .panel .kpi .chip .btn); add palette commands in nova.js
`commands()`. Reduced motion respected; 44px touch targets on phones.
Hologram (`holo.js`, Overview: stores orbit a point globe, drag to turn, tap opens the store), store drop-downs
(Stores page: per-store numbers, revenue chart, products there), product drop-downs (picture from `image`, about,
supplier, listings), and the assistant (`assistant.js`: chat on /api/chat session "console", Plugins = agent.TOOLS via
GET /api/hub/assistant, Connectors = hub.CONNECTORS key presence only, never values; Ctrl/Cmd+J, Ask tab, palette).
New agent read-only tools for it: store_stats, store_research, next_winners, distributor_fit, restock.
Console v3 (owner: "way better, use any free repos"): real 3D hologram `holo3d.js` (three.js r170 via jsDelivr
importmap: fresnel shader globe, wire shell, point cloud, bloom, orbiting store crystals with data beams and CSS2D
labels, OrbitControls; falls back to `holo.js` 2D on any error), Apache ECharts 5.5.1 charts (lazy-loaded, SVG
fallback), GSAP 3.12.5 page arrival, tilt cards, living conic borders, aurora background, assistant voice input
(browser speech recognition). All libraries are free/open source and load only when a page needs them.

## Brain + code map (owner: "use graphify or something similar, free")
- Dashboard Brain page (`brain3d.js`, three.js): MIDAS's business knowledge as a 3D graph from GET /api/hub/brain
  (`hub.brain`: stores, research winners, top sellers, cross-store winners, next winners, companies, products,
  distributors with fit verdicts, categories). Search, type filters, tap to fly + connections panel.
- graphify (free, open source) maps the code: `.github/workflows/graphify.yml` runs `graphify extract . --code-only`
  offline on every push -> `code-map` branch (report + graph.json + graph.html, force-replaced, no history growth;
  never commits to the working branch, so deploy's green-CI gate holds). Report shown at session start; query with
  `ops/graph_query.py`.
