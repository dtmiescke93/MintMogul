# Project state: read this first (updated 2026-12-09)

Every Claude session working on MIDAS reads this before acting, and updates it before finishing when
something here changes (keys, accounts, decisions, open items). It is the project's long-term memory: chat sessions
get summarized and forget details; this file doesn't.

## Owner
Dylan Miescke (Wisconsin), works from his phone. Brand: Northvale Supply Co. Software: MIDAS (the repo and Fly app keep the old name mintmogul).

## Keys and accounts (owner confirmed; server audit 2026-12-09)
- Owner: all his API keys are GitHub secrets (2026-12-09). Don't ask again; check with the read-only audit (branch
  claude/connection-check, ops/sales_audit.py, section "Every key the code uses").
- On the server: OPENROUTER_API_KEY, GEMINI_API_KEY, GROQ_API_KEY (brain test answers), COMPOSIO_CONNECT_KEY,
  EBAY_CLIENT_ID/SECRET/CAMPAIGN_ID/VERIFICATION_TOKEN, PRINTIFY_TOKEN/SHOP_ID, AMAZON_ASSOC_TAG, GUMROAD_TOKEN,
  CLOUDFLARE_ACCOUNT_ID, NTFY_TOPIC, MINTMOGUL_* settings.
- Problems seen: eBay Browse API returns 401 (production keyset not active: eBay Marketplace Account Deletion
  page needs Save); Printify product create returns 403 (token scopes).
- Not set (needed later): POLAR_ACCESS_TOKEN (owner: free Polar.sh account -> Settings -> Organization Access Token),
  WALMART_CLIENT_ID/SECRET + WALMART_IO_* (after LLC), AMAZON_CREATORS_* (after 3 sales),
  ETSY_API_KEY, EBAY_REFRESH_TOKEN; optional research: KEEPA_KEY, YOUTUBE_API_KEY, GOOGLE_SEARCH_API_KEY,
  BESTBUY_API_KEY, TAVILY_API_KEY (Composio covers search).
- Composio (COMPOSIO_CONNECT_KEY on the server): Facebook Page, Instagram, Pinterest, Gmail, YouTube (unused),
  Printful, Tavily (instant account, ~$0.004/search; research web search uses it when TAVILY_API_KEY is absent).
- Amazon Associates northvalesupp-20 (product API opens after 3 sales). eBay dev keys + Partner Network; eBay seller
  account not yet activated (Seller Hub registration incomplete).
- Printify stores: Etsy "Northvale Suppy Co." (PRINTIFY_SHOP_ID), eBay "Northvale Supply Co" 30047078, eBay "Midas"
  29953818 (not used for sales).

## Walmart status
- Sole-proprietor EIN made 2026-12-08; Walmart rejected it. Walmart US does NOT accept sole proprietors (C-Corp,
  S-Corp, Partnership, LLC-C-Corp, LLC-S-Corp only; entity type can't change after onboarding).
- Plan: Wisconsin LLC -> new EIN -> S-Corp election (Form 2553) -> wait ~2 weeks for IRS records -> apply.
  Then WALMART_CLIENT_ID / WALMART_CLIENT_SECRET, walmart.io keys (WALMART_IO_*), distributor feeds.
- Distributor fit check (distributor_fit.py) runs daily with the scouts: fits/partly/no per distributor + documents
  needed; owner ticks paperwork on the Distributors page. Apply under the LLC's name + new EIN; get the WI seller's
  permit + resale certificate (S-211) under the LLC first.
- Known dropship distributors list (41, midas/known_distributors.py, seeded into the distributor scouts as leads,
  triple-checked like any lead). Start with: TopDawg + Doba (Walmart-approved integrations), Kole, BryBelly, HomeRoots,
  D&H, Essential Pet Products, Pet Stores USA.
- Distributors to apply to: Kole Imports, BryBelly, Essential Pet Products, Pet Stores USA, PetDropshipper; later
  TopDawg (Walmart integration). Ask each: Walmart allowed? blind ship? feed/API with UPC + stock? order/tracking flow?

## What runs (see AGENTS.md for detail)
- Selling sites ON: Walmart, Amazon, eBay, Etsy + Gumroad and Payhip for digital products (owner 2026-12-09).
  Everything else ON HOLD (kept, re-addable): midas/sellsites.py.
- REMOVED from the code (owner 2026-12-09; git history keeps it): Goldloop cycle (hq/loop + 12 modules), brand line
  (coffee/candles), white label, books (KDP line, book factory/studio, Wigglebee store pages, Lulu, faith books, book
  ad team), MintMogul (package, x402 storefront, Moltbook team, freelance desk), the YouTube channel studio
  (videos, uploads, subscriber tracking). MIDAS now serves the public address
  (fly.toml http_service -> 8787; old /midas/ links redirect).
- Digital products (midas/midas/digital.py, daily 5 am): the 15 tested software tools in midas/catalog (moved from
  MintMogul, Northvale Commercial License), zipped after their own tests pass. Loop: Needs you task (File + Copy
  listing) -> owner creates it on Gumroad/Payhip -> pastes the link in Products > Add by link -> task closes, product
  shows listed (Stores, Products, Brain branches Gumroad/Payhip) -> Gumroad sales sync onto that tool; Payhip sales
  added on Sales. Agent tool: digital. Printables removed (owner 2026-12-09).
  Self-publishing (owner: post digital products itself): midas/midas/polar.py. With POLAR_ACCESS_TOKEN (GitHub secret;
  POLAR_SANDBOX=1 for test) each tool -> file -> downloads benefit -> one-time product -> checkout link (listing_url),
  resumable, never twice; Polar orders sync every 10 min. Gumroad/Payhip have no create API (hand tasks only without Polar).
- Restock finder (midas/restock.py): every 90 min; $5 min profit ($2.50 for scarce high-demand + 100+ units);
  every listing $2 under the competition, or $2 under the store's own price when there is none (owner 2026-12-10); market-following + weekly sales tuning;
  anti-churn (1 change/listing/day, 15% max step, 300/day); pet distributor = whole catalog; rank: Walmart picks,
  research picks, $15-$50, profit. Every listing must be a popular, high-demand product (Walmart reviews 200+ at
  4.0+, Walmart high-demand list, or research-proven popular) — pet catalog included (owner 2026-12-09).
- Research teams v2 (midas/research_teams.py): all four sites at midnight/6/noon/6 Central; APIs + any page (no
  site rules), niche drill-downs, full-text deep reads, council-checked edge moves, evidence/confidence, trends,
  seller tracking, cross-store winners that grow the focus list; store lists (Amazon best sellers/movers/wished/new,
  Walmart best sellers + stock status -> restock_leads, eBay sold counts, Etsy bestsellers, Google Trends, Slickdeals). Free by default (searches + page reads on our Fly server); paid search only if research_budget_usd > 0. Only popular, high-demand products count. Dashboard:
  Research page.
- Affiliate Top 10s on FB/IG/Pinterest (drafts while those platforms are on hold).

## Job schedule (owner 2026-12-09: minimize CPU; Central time, midas/midas/engine.py _slot)
- Engine heartbeat every 5 min (was 1 min). Sales sync every 10 min. Stock sync (no oversell) every 90 min.
- Research teams 0/6/12/18. Restock scan + price follow 3/9/15/21. Web sourcing leads 1/7/13/19.
- Housekeeping 1 am, backup 2 am, market intel 4 am, digital packaging 5 am, daily commerce batch 7 am.
- Distributor team Sundays 2 am. Product hunter hourly, demand mining every 6 h.
- Off: Top 10 lists, comment replies (their platforms are on hold).

## Owner rules (never break)
(Standing yes, 2026-12-09: MIDAS publishes the digital software tools by itself, on Polar.)
Keys only in GitHub secrets, never in chat or code. Never log in for him or handle passwords/2FA. Nothing public or
paid without his yes. No ad spend before real sales; paid AI only from revenue. Genuine goods only, US suppliers only,
no retail arbitrage, no buying inventory. No stealth scraping. No robocalls. Don't push to main; branch
claude/audit-chatgpt-prs. Anything added is wired for the whole project.

## Deploy
Push to claude/audit-chatgpt-prs -> CI (~35-40 min; a push restarts it) -> `gh workflow run deploy-fly.yml -R
dtmiescke93/MintMogul --ref claude/audit-chatgpt-prs -f allow_fly_billing=true -f app=mintmogul -f
org=dtmiescke93-gmail-com` (refuses without green CI). If CI is cancelled at the 40-min limit after all tests pass,
re-run it. The sandbox can't reach fly.dev; check the live server with the audit workflow.

## Open items
- Owner: LLC + new EIN + S-Corp election; Walmart application; distributor applications; eBay seller activation
  (and Save on the eBay Marketplace Account Deletion page).
- Owner: decide on a bigger Fly machine (CPU throttled: shared-cpu-2x $13.39/mo or performance-1x $33/mo);
  upgrade Oracle to Pay As You Go so the free-server grab can succeed; publish the digital products (Needs you).
- Claude: verify research output + AI brain on the server (audit); distributor order routing + tracking upload to
  Walmart; customer-message auto-replies; profit tracker; speed up midas/tests/test_midas.py (CI near its limit).

## Console design (2026-12-09)
- "Daylight" design: midas/web/midas.css (frosted glass on soft daylight, green money, blue digital, amber needs-you; Dusk is the dark variant).
- Home (owner: 'flow' meant smooth UI, not a pipeline): hero (kept + revenue chart), KPI tiles with change, store cards with Set up/Listed/Selling ladder, sales, needs, What MIDAS did, Next up (/api/hub/flow feeds activity + schedule).
- Transparency: (i) on every Home number explains how it's worked out; 'Get MIDAS selling' checklist (stores + what to do next, collapsible); 'See everything' opens the full activity log (/api/hub/activity: job filter, search, problems only, routine on/off); Next up shows when each job last ran; tap the Live dot to refresh.
- Navigation: cached pages, warm on touch, one crossfade, scroll memory, phone swipe, compact sticky header, sliding nav pill. Live on Fly 2026-12-10 (66d3ddd).
- Nav trimmed to Run / Know / You; Traffic, Top lists, Programs reachable from search. Hologram removed from Home. hub.css only for classic.html.

## Orders ship themselves (2026-12-12)
- midas/midas/fulfill.py, every 5 min in every mode: store orders in (Walmart/eBay/Amazon, all pages; Walmart acknowledged)
  -> cheapest supplier with stock (supplier_stock table, refreshed by restock.sync; next supplier if one fails)
  -> placed blind: supplier order API (order_url) or PO email from the owner's Gmail (order_email), reference NV-<id>
  -> tracking: supplier status_url, or their Gmail reply (UPS/USPS/FedEx/DHL patterns), or the owner pastes it
  -> carrier + tracking sent to the store. Cost of goods booked (ledger cogs). Stock lowered on every store after each order.
  Guards: retries with back-off; no stock within 12 h of ship-by -> Walmart line cancelled + owner told; a sale below
  cost pauses that item everywhere (loss_paused) until the owner reprices (Ask MIDAS: owner listing); 6 h before
  ship-by with no tracking -> Needs you + phone alert. Unique (channel, order, line): never ordered twice.
- Console: Orders page (stages, ship-by countdown, add tracking, try again, I handled it); Distributors > Your suppliers
  (add/edit/test feed/pause/remove: feed URL, order email or API, tracking API, shipping). Ask MIDAS tool: orders.
- Restock: Walmart feed results verified (rejected offers say why); accepted matches cross-listed to eBay (by UPC) and
  Amazon (ASIN from UPC); price and stock changes pushed to all three; one lock around the target list.
- Connectors: order intake/ship/cancel for all three; sales sync pages through every order (was 100 max);
  HTTP 429 retried (any method) and 5xx/timeouts retried for reads, honouring Retry-After.
- Owner items for this to run: a distributor account added under Your suppliers (feed + order email);
  WALMART_CLIENT_ID/SECRET; eBay keys working (its app token returns 401: finish the deletion-notification page);
  Amazon SP keys later. Social posting stays off per platform until the owner says to turn it on.
- Owner rule 2026-12-12: product names and descriptions are never made up for goods made by someone else. Walmart's
  catalog name first, then the distributor's own (restock.source_text). Description: the distributor's text, else
  Walmart's (HTML tags removed, words unchanged). Cut to a store's length only at a word break (fit_title). Walmart
  and Amazon offers sit on the existing catalog page (their own text). creative.listing_copy returns the source text
  for resale avenues with no LLM. Dropship *ideas* with no real UPC are skipped (no manual "link in CJ" step any more):
  physical goods come only from distributor feeds via restock, fully automatic. eBay/Amazon cross-list failures retry
  every 6 h (5 tries).

## Stock: never oversell (2026-12-12)
- midas/midas/stock.py, engine job "stock" every 15 min + after every order pass (fulfill.sync_after_orders):
  refresh (each distributor feed on its own; a failing feed keeps its numbers 3 h, then counts as 0 + Needs-you alert;
  items dropped from a feed -> 0; paused/removed distributors -> 0) -> detail (best distributor stock minus orders placed
  after that feed was read, minus orders taken but not placed) -> allocate (under MIN_STOCK -> 0; else
  sellable - BUFFER split across the stores the item is on, each capped at MAX_OFFER_QTY: stores together can't
  oversell) -> push (only changes, lowering first, 1000 per run, failures retried) -> check (hourly read-back of
  each store's real count via get_inventory/get_quantity; higher than set -> fixed + logged in stock_events).
- Tables: store_qty (upc, channel, qty set, seen, err), stock_events (30 days); orders.placed_ts (auto-added).
- fulfill.sources routes with the same numbers; a distributor refusing an order (out of stock, etc.) -> its count 0
  and every store lowered at once (stock.out_of_stock). place() no longer decrements supplier_stock itself.
- restock.sync now = stock.refresh + stock.push (+ market/autotune); cross_list lists a new store with its share only.
- Console: Stock page (distributor -> sold-not-shipped -> can sell -> each store, feed health, recent changes,
  Update now / Check stores). Ask MIDAS: orders tool actions stock, stock_sync. API: GET /api/hub/stock,
  POST /api/hub/stock/action {sync|check}.
- Refills (2026-12-12): stock job runs every 5 min; feeds are read every 15 min, every 5 min for a distributor holding
  any of our items sold out or low (stock.watched). A refill (ours under MIN_STOCK -> at/above it) is pushed to every
  store immediately, cross_list re-runs (room for eBay/Amazon again), event "refill" logged, low-priority phone note
  for items that sold in the last 14 days. Fast sellers: per-store cap = max(10, 2 x last-24h units), max 50
  (stock.cap_for); the stores together still never exceed distributor stock - reserved - buffer.

## Rules registry (2026-12-12)
- midas/midas/params.py: every rule number (stock, pricing, product choice, orders) with meaning, unit, limits;
  owner overrides in setting `params`, validated per limit and against each other (relations), applied to the
  modules at every engine heartbeat (params.apply) and on save. `undercut` kept in step with the older setting.
  setup_checks(): suppliers (feed, returns, allowed stores, order route, shipping, min stock, feed health), Gmail
  for email orders, store keys, phone alerts, mode, contradicting numbers. brief() goes into Ask MIDAS's prompt;
  orders tool actions rules / set_rule. Console: Settings > Setup check + Rules MIDAS runs on (editable).
  API: GET/POST /api/hub/rules.
- Fixed: the supplier form had no "takes returns" / allowed stores / minimum stock, so every supplier added from the
  console would have been rejected by the restock scan. Now in the form, saved and validated.
- Fixed: a supplier's own min_stock and allowed stores (marketplaces, default Walmart only) are now followed by
  stock (shares/detail per store), order routing (sources by channel) and cross-listing; effective min = max(ours, theirs).
- fulfill: CANCEL_WINDOW, LATE_ALERT, TRACK_LOOKBACK_DAYS, DEFAULT_SHIP_BY are named constants (were inline).

## Sale-safety pass (2026-12-12)
- Stores hand over only real, open, payable work: eBay paid orders only, shipped lines skipped; Amazon merchant-
  fulfilled only and unshipped units only; Walmart/eBay/Amazon cancelled lines come in flagged `cancelled`.
- Cancelled by the buyer: not ordered yet -> never is; ordered -> CANCEL email to the distributor (or owner asked);
  revenue for that line reversed once (key <store>:<store>-<order>, line-level in _lines_reversed).
- Placing: one order pass at a time (_PASS lock); each line claimed ('placing'); a pass that dies mid-order leaves the
  line 'problem' + owner asked (never re-sent). Order API: Idempotency-Key NV-<id>; HTTP 4xx = refused (next
  distributor), timeouts/5xx = Unsure -> held as 'ordered' "not confirmed", owner asked, never sent elsewhere; a 200
  answer with error/rejected status counts as refused. Refusers kept per line (orders.tried).
- Tracking: Gmail search excludes our own mail (-from:me -in:sent); quoted text dropped; UPC/order/PO/ZIP/phone
  numbers never taken; FedEx/DHL need their name right before the number; USPS needs its check digit or context.
  A reply/status saying out of stock / backorder / cancelled -> line back to 'new', next distributor asked in the
  same pass, their stock 0, their cost taken back out.
- Confirm: an "already shipped" answer counts as done; 4th failed upload asks the owner with the number.
- Walmart: ship/cancel send each line's real quantity; un-acknowledged Created orders re-acknowledged; sales sync
  skips cancelled lines and counts units. eBay sales sync skips unpaid/cancelled orders.
- Prices: stock.cost_guard (every feed refresh + restock sync): the floor follows the cost of the distributor orders
  will really go to; a price under it is raised at once on every store (no daily limit), or the item pauses.
- _push_others sends each store its own planned quantity (store_qty), never Walmart's.
- Needs-you alerts per order are never repeated once asked.

## Self-check (2026-12-12)
- midas/midas/doctor.py, engine job "doctor" every 15 min (+ Settings > Self-check "Run now", Ask MIDAS orders
  action selfcheck, POST /api/hub/selfcheck). Checks + autocorrections: orphan store stock -> 0; paused stock -> 0;
  duplicate UPCs merged; live items missing sku/cost/floor filled; price under floor raised (unless owner_price);
  shipped-without-tracking -> ordered; ordered-without-distributor -> problem + ask; placed-without-cost filled;
  cogs per NV-<id> == order cost (ledger notes now start "NV-<id> "); revenue for real orders the sales feed missed
  booked under the sales_sync key (never twice); 5-day no-tracking -> email to distributor once (or ask);
  store refusing an update 3 runs -> ask; duplicate open tasks merged; a job failing 5+/24 h -> ask once a day.
  History in setting _doctor_runs (last 96).
- Also fixed: restock.scan dropped live listings when the list hit QUEUE_MAX (queued ranked first) -> live never
  dropped; one broken feed stopped the whole scan -> per-feed; store still showing a confirmed order as unshipped
  2 h later -> tracking re-sent (3 tries, then ask); owner price below the floor is kept (owner_price) with a warning.

## Rules compliance pass (2026-12-12)
Sources checked: Walmart packaging, shipping & fulfillment, seller performance standards; Amazon drop shipping
policy; eBay drop shipping, third-party fulfillment and item location policies; Etsy Creativity Standards (Oct 2026
AI update); Amazon Associates Operating Agreement; CAN-SPAM; MAP practice.
- Purchase / cancel / tracking-chase emails are sent verbatim (gmail_composio.send verbatim=True): the AI "voice"
  rewrite only touches marketing mail. PO text: Northvale Supply Co is the only seller on any packing slip; no
  supplier invoices, prices, name/logo, inserts or other retailers' packaging; tracking once the carrier has it.
- Suppliers: handling_days (required to list), ship_from_city/state/zip (required for eBay), validated in the form.
  Walmart: item rejected if handling_days > WALMART_MAX_LAG (param walmart_max_lag, default 1, raise only with an
  exemption); lag time set per item (Walmart.set_lag_time, lagtime feed). Amazon: lead_time_to_ship_max_days on
  create_offer and on every quantity update. eBay: one inventory location per distributor warehouse
  (EBay.ensure_location) and a shipping policy per handling time (EBay.policy_for_handling, copies the owner's base
  policy); only the distributor's own image (supplier_image) is used, never Walmart's.
- MAP: feeds' map/min_advertised_price column -> supplier_stock.map; restock.floor_for = max(profit floor, MAP)
  everywhere (first price, cost_guard, doctor). MSRP no longer reads the MAP column.
- Email cap: EMAIL_DAILY_MAX (param email_daily_max, 400) purchase orders a day.
- Self-check store_standards: seller-cancel / late-shipment (orders.shipped_ts) vs each store's limit; at 75% new
  listings on that store pause (setting _hold_new) until under 50%; owner told once a day.
- Etsy: AI-use note added to every listing; AI-made guides/recipes/patterns/instructions not listed on Etsy.
- Newsletter email: Amazon affiliate tags stripped (affiliate.untag_amazon). Real-estate outreach email holds until
  BUSINESS_ADDRESS is set and always carries it + the STOP line.
- 2026-12-12 second audit: booked sale keys live in table sales_seen (sales_sync.booked/_remember; the _sales_seen
  setting keeps only the last 500 for older readers). fulfill.track does one Gmail search per pass for replies newer
  than BATCH_DAYS (3) and per-order searches only for older orders. Walmart lines partly cancelled ship the open units.
  tests/e2e_cycle.py runs the whole selling cycle against fakes (test_e2e.py).

## Independent code review + fixes (2026-12-13, Superpowers plugin)
An independent reviewer (fresh agent, no session history) reviewed the selling code; each finding was checked
against the code, then fixed test-first (midas/tests/test_review_fixes.py, one test per finding).
- Store counts: stores lower their own count on a sale; intake mirrors that in store_qty and stock.check records a
  lower read-back, so the next push tops the store back up (before: a steady seller drained to 0).
- Distributor replies: DECLINE words are only clear refusals; DELAY words (back order, ships on, ETA) keep the order
  with that distributor and ask the owner once. A real decline emails "CANCEL purchase order NV-x" to that
  distributor before the line goes to the next one. API "backordered" asks the owner.
- Tracking: fulfill._mine keeps only email text tied to exactly one NV-ref (a line naming one order inside a summary
  email); no whole-result JSON fallback. A full Gmail batch (200) -> orders not in it get their own search.
- fulfill.owner_action(db, id, tracking|retry|handled) is the one implementation for the app and the assistant.
  Retry only from new/problem. Handled sets orders.handled=1 (self-check leaves it alone); refused while placing.
- orders.sending = distributor a send is in flight to; a crash mid-send -> problem with that supplier, and a buyer
  cancel then emails that distributor.
- eBay cancelState: CANCELED = cancelled; any open request (IN_PROGRESS) = cancel_requested: not ordered for 6 h,
  owner asked to accept it on eBay.
- owner_price items: cost_guard and the loss guard tell the owner but never change or pause his price.
- Revenue reversal: Walmart/eBay sales record per-line booked amounts (sales_sync.sales_lines); a cancelled line comes
  out at its booked amount, and a line never booked takes nothing out. Amazon (order totals only) uses the line price.
- PO ship-by date is the US Central day. Gmail PO cap counts the last 24 hours. Walmart gets carriers outside
  connectors.WALMART_CARRIERS as otherCarrier.
- Engine: orders + stock (5 min) and self-check (15 min) run on their own thread "midas-sales" (Engine.sales_pass),
  never behind the long main cycle; watchdog restarts it. doctor.tick runs one at a time ({busy: true} otherwise).
- Amazon intake passes known saved orders (no per-order address/items calls again; their cancellations still seen).
  The intake window reaches back to the oldest open order (max 90 days).
- Tests can't reach the internet through a loopback proxy (conftest drops proxy env vars).
- Second/third review rounds (same reviewer, then re-checked): replies count only from the current distributor
  (same address or same non-freemail domain; unknown sender kept) and after placed_ts; a decline reroutes only if
  the cancel email sent (else problem + ask, that distributor added to tried); DELAY only backorder/delayed words,
  1 h recheck; handled refuses cancelled/placing atomically; Amazon intake passes every saved order with only its
  open line ids (stubs come back for re-checks); stock.push runs one at a time (stock._PUSH) and never takes the
  listing lock except a 5 s try for the shown qty; loss pauses go through stock.pause_for_loss (pending list
  honored at once, stock.is_paused, owner un-pause calls stock.unpause); cost_guard/doctor price pass wait at most
  5 s for restock._LOCK. Lock order: restock._LOCK -> stock._PUSH; _SALES non-blocking; db.lock holds SQL only.
- Open (noted, fail-safe): per-supplier reply_domains (a distributor replying from another domain waits; tracking
  late); API status "failed" reroutes without a cancel; Composio Gmail field names (sender, messageTimestamp)
  unverified: check one live search result.

## Ad spy + Reddit buyer hunter (2026-12-16)
Design: docs/superpowers/specs/2026-12-16-ad-spy-reddit-hunter-design.md. Owner rule (new): scraping is allowed,
never through GitHub or any host that bans it. Collected through Apify (apify.py) from the Fly server; MIDAS's own
code never evades blocks. Owner accepted that Meta's and Reddit's terms forbid scraping.
- Needs: GitHub secret APIFY_TOKEN (free Apify account). Optional META_AD_LIBRARY_TOKEN (not used yet). Idle until set
  (Setup check warns). Monthly cap hunt_budget_usd (rule, default $4.50, inside Apify's free $5); ad spy 55%, Reddit 45%.
- ad_spy.py (8 am Central): Meta Ad Library via actor curious_coder/facebook-ads-library-scraper; TikTok/Google
  actors wired, off until setting ad_spy_actors names them. Score: days running, versions, active, shop button,
  platforms, rising, minus crowding (>8 advertisers). Winners (rule ad_spy_min_score, 60) matched to restock_targets
  -> hunt_proven (by UPC). Advertisers with 2+ winning ads watched (ad_spy_watch); their new ads = launches.
- reddit_hunter.py (10 am + 8 pm): actor trudax/reddit-scraper-lite; buy-intent score (rule reddit_min_intent, 40),
  budget read; products asked 2+ times in 30 days -> hunt_proven (by UPC, exact asks only); complaints -> reddit_pains ->
  replica.reddit_rows -> replica.scout. Demand proof by exact UPC (hunt_proven): ads need a proven ad (30d, 3 versions) + 2nd advertiser or 60d; Reddit needs 3 exact-product buyer posts from 2+ subs. Reply drafts for the owner (no link, says we sell it). No usernames kept,
  never posts.
- restock reason names the proof (restock.PROOF via research_teams.proof). App page Hunters; assistant tool hunters;
  POST /api/hub/hunters {id,status} | {run:true}.
- Actor field names unconfirmed: first real run logs them (setting apify_fields); check after the token is added.

## Full-loop simulation + audit fixes (2026-12-21)
Real engine on a fast clock for 3 simulated days with fake stores, distributor, Gmail and ad data; every job's reads and
writes traced. Selling loop works end to end (72 orders, 72 purchase orders, nothing oversold). Fixed what it showed:
- Owner rule 2026-12-21: "do not block anything that isn't tobacco and firearms". Only those are auto-blocked
  (guardrails.resale_block, restock.blocked; already listed -> 0 stock). Hazmat, knives, vitamins, children's items etc.
  list normally with a heads-up in the listing's reason (guardrails.resale_note). Still refused: plainly illegal goods
  (BLOCKED_CATEGORIES, prescription medicine). Gated brands go through store approvals (below).
  Owner override by UPC: assistant `owner approve_item` (setting restricted_approved); brands: `approve_brand`.
- Cost <= 0 never lists; gated brands caught however written (restock.gated_brand); word-only research proof also needs
  25+ reviews and 4.0+ rating.
- Turned-down items remembered (setting restock_rejects, 7 days, at once if a hunter proves demand). Ad spy and Reddit
  hunter now look at those first, so their proof changes what gets listed. Both run in every mode (were live-only).
- Assistant: after reading outside text (web, stored posts, emails, db) in a turn, actions wait for the owner's next
  message (agent.INTERNAL / OWN_ACTIONS / READS). Page readers refuse non-https and private addresses. The assistant can't
  switch on its own shell/python (owner, in Settings). SQL tool is truly read-only. "No" on queued app actions means no.
- eBay account-deletion notices match the exact user only. Server drops stalled connections after 30 s. scanner no longer
  reads reddit.com directly. Chat bubble Copy no longer clashes with the hub's Copy.
- NOT linked yet: marketplace sales results don't feed the picker (what sold best doesn't change what's looked for next);
  the ideas/digital loop and the marketplace loop share only the ledger.
- Live-only jobs not covered by the simulation: market_intel, council, experiments, amplifier, commission_lane,
  program_brain, toolsense, flywheel, commerce_daily.
- Audit findings still open: public sign-up emails (double opt-in, daily cap), login lockout order, password in ?key=,
  JSON content-type guard, eBay notice signature; UPC identity check (brand/pack size), flat 15% fee; newsletter
  unsubscribes not processed, CAN-SPAM footer not verified, real-estate opt-out rechecks, affiliate disclosure can be
  cut from captions, Polar refunds not reversed, commission re-import double-books, refunds after shipping.
  Engine/infrastructure review never finished (rate limit).

## Store approvals (2026-12-21)
Owner: "an approval process that I get notified about for Nike etc; follow all store rules, but have no block on what it can
sell based off store rules". approvals.py (table approvals: waiting | applied | approved | skipped | refused):
- Sources: gated brands (Walmart, eBay; restock.GATED), Amazon's Listings Restrictions check before every new offer, and any
  Walmart/eBay/Amazon refusal that reads like an approval rule (approvals.NEEDS_RE; store error bodies are now read).
- The item waits off that store only (target status "approval"); the other stores still list it. Never re-sent while waiting.
- One alert for everything new (ntfy + one Needs-you task), reminder after 7 days. Approved -> queued and listed by itself;
  a store that still refuses reopens it. Amazon is re-asked daily and closes its own request when it opens up.
- UI: Stores page > Store approvals; POST /api/hub/approvals {id, action}; assistant tool `approvals`.
- Amazon offers answered INVALID were being counted as listed; fixed.
- deploy-fly.yml never forwarded WALMART_IO_* (the picker lists nothing without them); fixed, and Setup check now asks for them.
- NOT DEPLOYED: owner said wait until the keys are in (2026-12-21). Live app is still 6c6a481.

## Real store connections + rest of the audit (2026-12-21, evening)
Owner: "make it flawless, working end to end, no code errors before I connect all stores". Tests: test_real_connectors.py
(real connector code against tests/fake_stores.py: HTTP servers that enforce the stores' documented rules; Amazon requests
checked against Amazon's published schemas in tests/specs/amazon.json), test_audit_rest.py, test_engine_audit.py.
Live-mode simulation: `cd midas && python3 tests/live_sim.py DAYS STEP_MIN OUT.json` (5 days: 86 sales, 0 errors, 0 refused
calls, 0 oversold).
- Walmart: MP_ITEM_MATCH needs sellingChannel "mpsetupbymatch" (was "marketplace": every offer would have failed).
- eBay: category tree uses the app token (topsources._ebay_token), never the seller sign-in; required item specifics read
  from the name/description, else "Does Not Apply"; an existing offer is updated, not re-created; per-item refusals in bulk
  updates raise connectors.Refused; sales by last change (late payments are seen).
- Amazon: orders moved to Orders API v2026-01-01 (v0 order calls are removed 2027-03-27); ~20 searches an hour allowed, so
  sales are searched every 25 min; INVALID updates raise; unknown carriers go as "Other" + name; item price, not order total.
- restock.confirm_live: accepted isn't live, so Walmart/Amazon are read back until the offer really shows.
- restock.same_item: page and distributor item must be the same thing and pack size; Amazon picks the matching ASIN.
- stock.tick only lowers when costs couldn't be checked; queued prices older than a day are worked out again.
- restock.sales_fit: what sold (any store) steers what's looked at first; eBay/Amazon sales count in weekly pricing.
- walmart_gaps never lists without a distributor feed. Timed-out PO emails are "unsure", never re-sent elsewhere.
- consent.py: double opt-in for every public form (50 confirmations a day), /confirm and /unsubscribe pages, STOP replies read
  hourly, one suppression list checked again at send. Newsletter footer added at send; real-estate mail capped at 100 a day.
- Refunds (eBay, Walmart, Polar) come out of revenue once, capped at what was booked. Commission reports dedupe by content.
- Server: a signed-in owner can't be locked out; ?key= only opens pages; changes need JSON.
- Threads: Needs-you list changes go through db.one_at_a_time / db.trim_tasks (over half were being lost under load).
  Failed slot jobs retry (Engine.SLOT_OF); orders stuck 30 min -> phone alert. Suggestions (programs, marketplace setup)
  never ping the phone.
- Gmail field names confirmed against Composio's published schema (messageText, sender, messageTimestamp).
- CI now runs midas/tests too (it never did).
- eBay needs only EBAY_CLIENT_ID, EBAY_CLIENT_SECRET, EBAY_RUNAME (+ BUSINESS_ADDRESS); then open /ebay/connect and sign in:
  the refresh token, policies and ship-from location are found and saved by themselves.
Known, small: eBay's own fee (about $1.50 more than Walmart's on a $40 item) isn't in the shared price; Amazon refunds after
shipping aren't read (needs its Finances API); eBay deletion notices aren't signature-checked; Walmart's unpublished-reason
field names come from its docs' older schema. Still never proven: a real call to each store. First day live = watch closely.
