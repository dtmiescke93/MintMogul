# Where we left off (Dec 1, 2026)

## Owner approves
- Merge PR #30 (audit of ChatGPT PRs #23-#29 + security hardening), then close #23-#29.

## Composio apps to connect (owner taps Allow; links expire, ask Claude for fresh ones)
Account A (MintMogul) via Composio: facebook, instagram (business acct linked to the Page), youtube,
googlesheets (live reports), googledrive (packets/files), stripe (payment links), dropbox_sign (RE contracts).
Already connected: gmail (midas.rep2026@gmail.com), pinterest.
Not possible via Composio: threads, tiktok, x/twitter (no managed sign-in).

## After each connects, Claude wires it into MIDAS (owner's yes before anything posts/sends/charges)
- Facebook Page posts, Instagram posts (public image URLs from /pub), YouTube uploads (file upload flow)
- Daily Google Sheets report; Drive storage for RE packets; Stripe payment links; Dropbox Sign for contracts

## Second social account via n8n (account B) — router BUILT (midas/social_router.py)
- Run n8n on the Oracle server (free) or Fly (~$3/mo); owner signs account B into n8n's own credentials.
- MIDAS emits signed events (N8N_SHARED_SECRET) -> n8n posts as account B. Neither side shares logins.

## Waiting on
- Oracle free server (oracle-grab robot retries every 30 min) or Fly as fallback
- eBay developer approval; Walmart (free EIN first, then Marketplace application)

## Later: AI voice, legal only (owner said "we will get back to that")
- No cold robocalls: AI/prerecorded voice needs prior express written consent (TCPA; FCC 2024 ruling). Up to $1,500/call.
- Option 1: AI receptionist answering INBOUND calls from sellers/buyers (needs a phone number service, few $/month).
- Option 2: /sell page consent checkbox ("you may call or text me, including with an automated or AI voice"),
  then AI callbacks only to people who ticked it.

## Strategy agreed (Dec 1): fine-tune once running
- Go live on Fly now (~$4/mo), move to Oracle when the robot gets a server.
- One brand (MintMogul) testing 2-3 niches; brand B (n8n) only after a niche hits ~10 sales.
- Buyer-intent channels first: Pinterest, Etsy, Gumroad, eBay/Walmart; social video second.
- Real estate hands-off (email only); owner just taps yes + e-signs.
- Monday scorecard to phone (built: midas/scorecard.py): grow sellers, drop niches with no sales in 3 weeks.

## Social accounts (Dec 1, 2026)
- Brand A is now **Northvale Supply Co.** (@northvalesupplyco). Logo + headers made (mountain + north star, navy/cream/copper).
- Facebook Page created and connected through Composio. Instagram, X, TikTok: create accounts, then connect.
- Posting code for Facebook, Instagram, X and TikTok is built (`midas/social_composio.py`). Every platform is **OFF**
  until the owner turns it on (agent tool `social_go on <platform>`); while off, posts are saved as drafts.
- TikTok posts go up private (SELF_ONLY) until TikTok audits the app; flip them public in the TikTok app.
- **Meta Muse:** hold off. Revisit around Jan 1, 2027 (after ~30 days of posts) for Page analytics, ad drafts and
  message replies. Connect only the Facebook Page to it, never the software; turn on its approval setting.

## On-demand sourcing via Messenger (planned — owner approved the idea Dec 1, 2026)
Customer asks in Messenger -> bot finds the item at an approved supplier (official APIs only, no scraping) ->
prices it with fees + minimum profit -> builds a Northvale product page with checkout -> customer pays first ->
owner taps approve -> supplier ships direct. Needs: domain (northvalesupply.com?), Stripe, a dropship supplier API.

**HARD RULE (owner): genuine products only, never fakes.**
- Brand-name items only from authorized distributors / brand wholesale programs / suppliers that guarantee authenticity.
- Price check, TRIPLE-checked (owner rule): the item must pass all three, any fail or missing reference = decline:
  1. brand's official MSRP (brand site) — genuine wholesale is roughly 40–60% of MSRP; far below = presumed fake;
  2. prices at major authorized retailers (e.g. Target, Best Buy, the brand's store) — far below what they charge = suspicious;
  3. the supplier's own price history + other legit suppliers for the same item — sudden drop or big outlier = suspicious.
- High-risk categories (designer bags, sneakers, luxury watches, cosmetics, branded electronics) blocked unless the
  supplier is on the owner's authorized list.
- Check supplier rating, age, authenticity guarantee, real invoices. Can't verify -> decline the sale.
- Keep the supplier invoice for every brand-name sale. No brand logos; only supplier-licensed photos; respect MAP/authorized-reseller-only brands.

## Facebook selling plan (owner approved Dec 1, 2026)
- Facebook Shop on the Northvale Page, linked to the Northvale website checkout (Meta ended in-app Shops checkout
  Sept 4, 2025). Turn on "show on Marketplace" in Commerce Manager so Shop products also appear on Marketplace.
- Content that sells stickers/packs: Reels (opening/sorting/sticking packs), selling-allowed groups (planner, teacher,
  craft, sports fans), live "sticker drops", giveaways, mystery packs ("50 random stickers").
- Stickers: test designs on POD sticker sheets first; then a factory run of proven bestsellers as 25/50-packs
  (landed ~$0.05–0.12/sticker), stored at a fulfillment warehouse so shipping stays hands-off.
- Blocked on: domain + Stripe (needed for the Shop checkout and the Messenger sourcing bot).

## Distributor bot team (built Dec 1, 2026 — midas/distributor_scouts.py)
- One scout per area AND per industry (34 built in: stickers/print, kids books, sports, home, toys, baby, pets, beauty,
  electronics, office, auto, tools, garden, furniture, jewelry, shoes, crafts, party, grocery, camping, industrial, ...),
  plus an automatic scout for every niche the business sells. Regulated categories never scouted. Each is tied to the stores
  that sell it; finds are tagged with every matching area so related stores share them.
- US-only, reputation score 0–100 (authorized distributor, resale-certificate required, age, BBB); counterfeit
  wording and overseas bulk/marketplace sites rejected. Search APIs only. Owner approves; nothing is bought automatically.
- Runs daily in live mode (four scouts per day, rotating; ~12 searches/day). Agent tool: `distributors`.

## Market intelligence (built Dec 1, 2026 — midas/market_intel.py)
- Sources (official only): Pinterest keyword + product trends (Composio), YouTube search (needs YouTube connected),
  the hunter's web feeds, our product pipeline (marketplace demand/stockouts/Walmart gaps), TikTok/Instagram trends
  sent in by the owner's n8n (trend_seed), competitors (Amazon via Keepa API — KEEPA_KEY, paid; Etsy via Etsy Open
  API — ETSY_API_KEY, free), and our own real sales (ground truth).
- Clusters similar terms into topics; scores consensus (source-reliability weighted), momentum, persistence, stage
  (emerging/rising/peak/evergreen/declining/fad), saturation and fit; fads, declining and trademark topics score 0.
- Analyst agent (LLM) writes concepts + counter products (complements, bundles, differentiated takes); all guardrailed.
- Feeds the product hunter (signals), distributor scouts (trend seeds → demand). After 30 days, real revenue grades
  which sources called it (learned source reliability).
- Runs daily in live mode. Agent tool: `market_intel` (brief | run | add_competitor | competitors | reliability).
- Not used: GetAnyAPI (paid scraping of Instagram/Google) — conflicts with the no-scraping rule.

## The council (built Dec 1, 2026 — midas/council.py)
Product ideas, trend concepts/counter products and ad copy are decided by up to 3 different AI providers in parallel,
all grounded in a context pack (brain winners, live market-intel trends, scorecard grow/drop, top real sellers, house
rules). Agreement across models adds weight; the strongest model judges against a rubric (fatal flaws = out); a critic
keeps/fixes/drops the top picks; guardrails block brands/claims. Every decision is logged and graded by real revenue
after 30 days → each provider's vote weight is learned. Falls back to the old single-model path when no AI is up.
More free AI keys = more independent models on the council (OpenRouter, SambaNova, NVIDIA, Hugging Face, ...).

## Launch calendar, customer voice, experiment lab (built Dec 1, 2026)
- launch_calendar.py: 19 US shopping events (dates computed per year), build-by deadlines per channel (POD 3 wk,
  digital 2 wk, KDP 6 wk, dropship 3 wk, factory run 10 wk); feeds market intel daily (source "calendar") and the council.
- customer_voice.py: Facebook Page messages (Composio) + Etsy reviews (ETSY_API_KEY + ETSY_SHOP_ID) -> requests
  ("do you have...") become high-weight demand signals; complaints become per-theme fixes; praise = proven ad angles.
  Emails/phones/addresses stripped before storage.
- experiments.py: Bayesian A/B/n for price/title/ad copy/thumbnail; Thompson traffic split; revenue-per-view
  objective for prices; P(best) >= 95% with 200+ views/variant or 21-day limit; price variants under 25% margin refused.
  Agent tool: `intel_extras`. Hooking experiments into live listing/ad publishing is the next wiring step.

## Winner amplifier (built Dec 1, 2026 — midas/amplifier.py)
- Heroes = our products with real revenue in 14 days (velocity-ranked); rising = live products matching a strong
  market-intel trend or a marketplace best-seller (100+ sold/30d).
- Daily: extra posts per product (hero 3, rising 2) with different hooks, via the publisher (so they cross-post to
  FB/IG/X/TikTok when on); council captions when AI is up; heroes first in the ad team + an ad-copy experiment;
  phone ping for new heroes. Daily post ceiling (amplifier_max_posts, default 10). Never adds ad spend.
- Amplifier upgrades: posts scheduled at learned best hours per platform (n8n post results train it; engine publishes
  when due); spin-offs of non-book heroes every 14 days (bundles, sizes, gift/seasonal/personalized, add-ons) through the
  normal pipeline; image rotation across all marketing files per post; losers (15+ posts/21d, no sale/30d) paused 14 days
  and moved to the back of the ad queue.
- Amplifier videos: every hero gets a 9:16 promo video (zoom shots of its own images + caption bar, ffmpeg), rebuilt
  every 14 days as promo_<id>.mp4 (public link → TikTok/Reels/Shorts posters). Experiment lab now wired into live ads:
  a running ad_copy experiment picks each new ad's headline (Thompson) and learns from Meta results automatically.

## Best-seller feeds (midas/midas/bestsellers.py)
What's selling on every platform MIDAS sells on, fed into market intel (the hunter, council, amplifier and program
brain all use it). Official APIs only, no scraping.
- Automatic once set up: Walmart Customer Favorites (seller account), Google Shopping best sellers (free Merchant
  Center: `MERCHANT_ID`, `MERCHANT_CLIENT_ID`, `MERCHANT_CLIENT_SECRET`, `MERCHANT_REFRESH_TOKEN`), Best Buy trending
  (`BESTBUY_API_KEY`, needs a business email), Amazon best sellers (`KEEPA_KEY`), Etsy popular (`ETSY_API_KEY`),
  AliExpress hot products as a trend signal only (`ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`).
- Weekly owner check (no API): eBay Product Research, TikTok Top Products, TikTok Shop Product Opportunities, Amazon
  Movers & Shakers and book best sellers, Etsy Bestseller badges, Facebook Marketplace, POD and digital marketplaces.
  MIDAS posts one task a week with the exact searches; paste results or upload a screenshot (`bestsellers` tool,
  action `import`). Real sold numbers also become retail candidates.
