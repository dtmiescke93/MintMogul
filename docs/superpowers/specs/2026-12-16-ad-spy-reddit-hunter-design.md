# Ad spy + Reddit buyer hunter (MIDAS) — design

Owner, 2026-12-16: "Add competition ad spy and reddit buy hunter as well if they help ... so they fit flawlessly."
Then: scraping is allowed, "just not through github or any other platform that bans that style of scraping";
"Do all that"; "Make it as advanced as possible".

## Why
More proven winners for the restock picker (only popular, high-demand products are listed), and real buyers'
words: what they ask for, what they'd pay, what they hate about what they have.

## Goals
- Ad spy: find products competitors keep paying to advertise (long-running, many versions, rising), score them
  like the paid spy tools do, match them to products our distributors carry, and give those a demand boost.
- Reddit buyer hunter: find posts where people ask to buy / for a recommendation, score buy intent, match them to
  distributor products, count demand over time, keep complaints for the Replica fix briefs, and list buyers with
  a ready, honest reply draft the owner can post himself.
- Both fit the existing flow: they write word groups into `research_popular` (keys `ad_spy`, `reddit_buyers`),
  which `restock.evaluate` already treats as demand proof; nothing new for the picker to learn.

## Non-goals / anti-goals
- No scraping from GitHub Actions or any host whose rules ban it. Scrapes run through Apify (a scraping
  platform) called from the Fly server; Fly's usage policy doesn't restrict it.
- MIDAS's own code never evades blocks (no fake browsers, no proxy rotation). Apify does the collecting.
- No automated posting or DMs on Reddit (Reddit bans promotional bots; no Reddit login is ever handled).
- Never copy ad text, images or video into our listings; never a competitor's name in our copy. Ads are evidence.
- No usernames stored from Reddit; post link, subreddit, title, time only.
- Never over the monthly budget (default $4.50, inside Apify's free $5 credit); stops for the month when used.

## Approaches considered
1. Official APIs only (Meta Ad Library API, Google BigQuery ads data, Reddit Data API): free and clean, but Meta and
   Google only cover ads shown in Europe, and Reddit closed new API access on Oct 31, 2026 (commercial needs a
   contract). Too thin.
2. Own scraper on Fly: Meta and Reddit block server traffic; working would need block evasion. Rejected.
3. **Apify actors called from Fly (picked)**: pay per result, free $5/month covers a daily sweep, scraping is the
   platform's business. Official Meta API kept as an extra free source when META_AD_LIBRARY_TOKEN is set.

## Design (builder's calls marked "call")
- `apify.py`: run an actor (run-sync-get-dataset-items), APIFY_TOKEN secret, per-actor price estimate, monthly
  spend ledger + cap (setting `hunt_budget_usd`), raw-field logging on first run of each actor (field names unconfirmed).
- `ad_spy.py`: queries rotate over distributor catalog products + research focus (call: 6 queries/day, 40 ads each).
  Sources: Meta (default actor curious_coder/facebook-ads-library-scraper, US, active); TikTok and Google wired,
  off until their actor id is set (call). Ads normalized; history table tracks first/last seen per ad.
  Winner score 0-100: days running (cap 90), versions (collation count), rising (new ads in 7 days vs before),
  shop-type call to action/landing page, platforms; crowd penalty when many advertisers run it (saturation).
  Advertisers with 2+ winners are watched: their new ads count as "new launch" signals.
  Matched products (2/3 of the words) with score >= 60 go into `research_popular["ad_spy"]`.
- `reddit_hunter.py`: buy-intent query templates x products (call: 6 queries/day, 50 posts each, past week).
  Intent score from weighted phrases (where to buy / looking for / recommend / budget $X / gift), minus sellers,
  giveaways, memes. Budget extracted. Products asked for 2+ times in 30 days go into `research_popular["reddit_buyers"]`.
  Complaints ("broke", "stopped working", "waste of money") saved per product in setting `reddit_pains` for Replica.
  Each buyer gets a short honest reply draft (answers the question, discloses we sell it, no link unless the sub allows it).
- Schedule (call): ad spy 08:00, Reddit 10:00 and 20:00 Central, in the main cycle (not the sales thread).
- App: new page "Hunters" (winning ads with score/days/versions/links; buyers with intent, budget, reply draft,
  Done/Skip). Assistant tool `hunters`. Rule numbers in params REG. Setup check: APIFY_TOKEN missing (warn).
- Tests with fake actor results; no network in tests.

## Left to the owner
- Free Apify account and its token as GitHub secret APIFY_TOKEN (deploy passes it to Fly).
- Optional: Meta developer app token (META_AD_LIBRARY_TOKEN) for the free EU-ads source.
- Risk accepted by the owner: Meta's and Reddit's terms forbid scraping; the platform account risk is his.

## Changes after review (2026-12-16)
- Demand proof is by exact UPC (setting hunt_proven; restock._hunt_proof), never loose word groups.
- Ad match: 80% of the product's words and half of the words beyond the search query; winner needs a proven ad
  (30+ days, 3+ versions, active) plus a second advertiser or a 60+ day proven ad; one advertiser counts once.
- Reddit: buyer list matches the product type loosely; demand proof needs 3 buyer posts from 2+ subreddits in 30 days.
- Apify: maxTotalChargeUsd per run, token in a header, timeouts kept as spent, daily cap 2x the daily share.
- Each hunter runs on its own thread with a one-at-a-time lock; queries use whole title words.
