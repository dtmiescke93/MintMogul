# Session log (project memory, newest last)

One short entry per working session: date, what changed (commit ids), decisions the owner made, what is waiting.
Loaded automatically at session start (.claude/settings.json SessionStart hook) together with docs/STATE.md.
Same idea as claude-mem (thedotmack/claude-mem), kept in the repo so cloud sessions from a phone keep it too.

## 2026-12-08
- Focus: sell only on Walmart, Amazon, eBay, Etsy; everything else on hold (sellsites.py, a234b44).
- Walmart restock finder built (d391012), then: no daily cap, 90-min checks, $5 min profit ($2.50 scarce + 100 units),
  in-stock top sellers $3 under, market following, weekly self-tuning, anti-churn, pet whole-catalog (up to 248a2fc).
- Walmart rejects sole proprietors: owner will form LLC + new EIN + S-Corp election. Distributor list in STATE.md.

## 2026-12-09
- Research teams (6df38bf, ec280bf): one site per slot at midnight/6/noon/6 Central; official APIs + any informative
  page via Tavily (own key or Composio); never Amazon/Walmart shopping pages. Research ranks restock picks.
- Owner: all API keys (incl. OPENROUTER_API_KEY) are already GitHub secrets; don't ask again.
- Long memory: docs/STATE.md + this log, auto-loaded by the SessionStart hook. claude-mem itself can't run here
  (needs a local machine; this sandbox has no package installs); revisit when the owner has a PC.
- Waiting: research deploy + audit (AI keys, first research run).
- Audit 2026-12-09: 30 keys connected, brain OK via router; eBay API 401, Printify create 403; research deploy pending.
- Deployed 4dc98f5 at 2026-12-09 13:10 UTC (research teams live; first run right after deploy, then midnight/6/noon/6 Central).
- First research run (Walmart, 13:07 UTC): 16 sources (mostly Walmart seller pages), 8 winners, 8 edges. Fixed: www.walmart.com best-sellers page slipped through; now only Amazon/Walmart seller+corporate hosts are read.
- Owner: all four research teams run every 6 h (midnight/6/noon/6 Central), not one site per slot.
- Owner: research may read any page, no site rules (Amazon/Walmart store pages, Google etc. allowed via search API).
- Research v2 (owner: 'a million times more advanced'): deep reads, niche drill-downs, council edges, evidence, trends, seller tracking, cross-store winners + self-growing focus, $1/day budget.
- Owner: only popular high-demand products (research demand score + restock demand gate, pet too). Research made free-first on Fly (DuckDuckGo/Mojeek search, Obscura/Jina reads); paid search off ($0 budget).
- Owner: use the top search pages -> research searches Google + Bing first pages (merged, from Fly, free); fallback DDG/Mojeek.
- Owner: keep all sources, add more -> demand_feeds.py (Amazon 4 lists, Walmart best sellers + out-of-stock leads, eBay sold, Etsy bestsellers, Google Trends, Slickdeals).
- Owner: every category is an option (30 departments, all on by default, 8 per run rotating; dashboard chips); blocked sites are skipped and retried later, working ones keep running.
- 2026-12-09: Owner: do not scan sites that block bots. Added hq/robots.py (robots.txt checked before every page read, honest agent name, sites that show a block page never read again, `blocked_hosts`). Google/Bing result pages are disallowed for bots, so search falls back to the free APIs.
- 2026-12-09: Owner: scan before the scan, scan every site possible. Each slot now pre-checks every source (store lists, search pages, 8 RSS trend/deal feeds incl. dealnews, bensbargains, Reddit deals/BuyItForLife/AmazonTopRated) and scans all that allow bots; dashboard shows the map.
- 2026-12-09: Owner: scan all sites that benefit it and allow bots. Research now remembers any page that backed a popular product (research_sources), reads the best ones again every run and includes them in the pre-scan; dashboard lists them.
- 2026-12-09: Owner: use all search options, skip none. Every research query now goes to Google/Bing result pages (where robots allow), every keyed API in hq.searchpool (Google, Tavily, Brave, Serper, Exa, Jina, each within its free monthly cap, `search_every`), DuckDuckGo and Mojeek, merged in rank order. Also fixed CI timeout (idle 1 s sleeps per skipped engine).
- 2026-12-09: Owner: a team of bots to figure out the next winning product or company. Added midas/next_winners.py (trend scout, early signals, demand checker, council judge), runs after every research slot; Research page shows Next winners + fast-growing companies.
- 2026-12-09: Owner: find 50+ research resource sites. Added 81 (65 RSS feeds + 16 resource pages) across trend discovery, seller communities, retail/marketplace news, trade press, seller-tool blogs and store newsrooms; all pre-scanned for bots.
- 2026-12-09 16:20Z: Deployed 3553128 (all search options, robots, discovery). Server pre-scan: 9/18 sources allow bots (Amazon lists, Walmart best sellers, Etsy search, DuckDuckGo, Google Trends, Slickdeals, dealnews, RetailMeNot); robots say no to Walmart search, eBay search, Google, Bing, Mojeek, Ben's Bargains, Reddit. Store lists read 0 items from Amazon/Walmart/Etsy (block pages, so left alone); trends+deals 83 items. Next: next-winners team + 81 resources (1b159d6) in CI.
- 2026-12-09: Owner: most notable sources. Added demand_feeds.NOTABLE (10: Marketplace Pulse, SmartScout, Exploding Topics, Jungle Scout, Helium 10, Similarweb, EcommerceBytes, Modern Retail, Walmart Marketplace news, Google Trends): read every run, count double as evidence; robots.txt checked allows bots for the first four.
- 2026-12-09: Owner: find as many distributors as possible that dropship for Walmart/Amazon/eBay. Added midas/known_distributors.py: 41 entries (7 platforms, 31 distributors across general, pet, home/furniture, electronics, jewelry/fashion, auto/powersports, fragrance, toys, POD; 3 connector tools); seeded into distributor scouts as leads each run (triple check before anything counts). Excluded retailers, non-US firms, case-pack-only wholesalers.
- 2026-12-09: Owner: top 10 distributors that do exactly our model: known_distributors.TOP10 (TopDawg, Doba, D&H, Kole, HomeRoots, Essential Pet, Turn 14, Keystone, TeleDynamics, BryBelly), scored first. Big IT distributors (Ingram, TD SYNNEX) and Orgill/Essendant left out: they serve IT resellers / their own stores, not marketplace dropship. Apply after the LLC + new EIN so legal name and EIN match; need WI seller's permit + resale certificate under the LLC.
- 2026-12-09: Owner: it must do exactly our model. Added distributor_fit.py (daily with scouts, top 10 first): checks US / single units / blind / marketplaces allowed / feed / orders+tracking from their own pages with real quotes, fees + limits + documents to apply; Distributors page shows verdicts, paperwork ticks and Ready to apply. Known list now seeded from scout_teams.run (the engine's daily path).
- 2026-12-09 17:35Z: Deployed 97d04e3 (next-winners team, 81 resources, notable sources, known distributors). Server pre-scan: 70 of 101 sources allow bots; skipped: Reddit (all), Google/Bing pages, Walmart/eBay search, Mojeek, TrendHunter, Ben's Bargains, Practical Ecommerce, RetailWire, Petfood Industry, eBay Inc; 2 unreachable (Pet Product News, HomeWorld). Next: 3fa9fc1 (fit check) in CI.
- 2026-12-09: Owner: futuristic, smooth UI. New "Orbit" console: indigo/gold/cyan theme + Daylight mode, MIDAS core orbit in the header (engine state), live status, command palette (Ctrl/Cmd+K, / , gold button on phone) with pages + actions, skeleton loading, page transitions, count-up numbers, chart area fill + hover tooltip, floating glass tab bar on phone. Screenshot-checked desktop, phone, palette, light mode.
- 2026-12-09: Owner: 3D hologram, AI chat with plugins + connectors, store and product drop-downs. Added holo.js (store globe), assistant.js (chat panel with Plugins/Connectors tabs, + menu, tool-use chips, suggestions, markdown, copy), Stores page drop-downs with per-store charts + products, product drop-downs with pictures, 5 new read-only agent tools, GET /api/hub/assistant. Screenshot-checked desktop + phone.
- 2026-12-09: Owner: only Walmart, eBay, Amazon and Etsy show as stores (hologram, Stores page, Overview table, chart lines; Amazon merges every Amazon source). Totals still count all money; the full per-source record moved to overview['sources'].
- 2026-12-09: Owner: UI way better, any free repo. Added three.js 3D hologram (bloom, shader globe, store crystals, labels that never overlap), ECharts charts, GSAP arrivals, tilt cards, living borders, aurora, voice input in the assistant. Verified with the real libraries in headless Chrome (desktop, phone, light mode).
- 2026-12-09: Owner: use graphify or similar (free). Brain page: 3D knowledge graph of the business (hub.brain + brain3d.js). graphify code map: workflow builds graphify-out/ offline on each push; SessionStart shows GRAPH_REPORT; ops/graph_query.py queries it. Pull --rebase before pushing (the workflow commits).
- 2026-12-09: Owner: Brain looked sloppy next to graphify. New default Map view (brain2d.js) in graphify's style: crisp force-directed 2D graph, Tableau colours, dots sized by connections, thin curved links, non-overlapping labels, hover tips, tap to focus neighbours, pinch/wheel zoom, drag. 3D stays as a toggle.
- 2026-12-09: Brain Map v2: neighbourhoods per store + What's next + Suppliers with soft dashed hulls and names (graphify communities), halo text labels, floating details card, full-width map, chips scroll on phone.
- 2026-12-09: Owner: Brain too clustered, different style. New default Tree view (braintree.js): radial mind map, MIDAS centre, a branch per store + What's next + Suppliers, items fanned with radial labels, big branches folded (tap to open, +N more), tap for details; Map and 3D remain.
