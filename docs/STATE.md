# Project state: read this first (updated 2026-12-09)

Every Claude session working on MintMogul / MIDAS reads this before acting, and updates it before finishing when
something here changes (keys, accounts, decisions, open items). It is the project's long-term memory: chat sessions
get summarized and forget details; this file doesn't.

## Owner
Dylan Miescke (Wisconsin), works from his phone. Brand: Northvale Supply Co. Software: Goldloop (runs MIDAS + MintMogul).

## Keys and accounts (owner confirmed)
- ALL project API keys are already GitHub secrets, incl. OPENROUTER_API_KEY (owner, 2026-12-09). Don't ask for them
  again; to see what the server has, run the read-only audit (branch claude/connection-check, ops/sales_audit.py).
- Composio (COMPOSIO_CONNECT_KEY on the server): Facebook Page, Instagram, Pinterest, Gmail, YouTube (on hold),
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
- Distributors to apply to: Kole Imports, BryBelly, Essential Pet Products, Pet Stores USA, PetDropshipper; later
  TopDawg (Walmart integration). Ask each: Walmart allowed? blind ship? feed/API with UPC + stock? order/tracking flow?

## What runs (see AGENTS.md for detail)
- Selling sites ON: Walmart, Amazon, eBay, Etsy. Everything else ON HOLD (kept, re-addable): midas/sellsites.py.
- Restock finder (midas/restock.py): every 90 min; $5 min profit ($2.50 for scarce high-demand + 100+ units);
  out-of-stock pages at Walmart's price, in-stock top sellers $3 under; market-following + weekly sales tuning;
  anti-churn (1 change/listing/day, 15% max step, 300/day); pet distributor = whole catalog; rank: Walmart picks,
  research picks, $15-$50, profit.
- Research teams (midas/research_teams.py): midnight / 6 am / noon / 6 pm Central, one site per slot; official
  APIs + any informative page (seller pages first, trusted data next; never Amazon/Walmart shopping pages, Google,
  YC, Crunchbase); kept in the brain (lessons, market intel, restock keywords). Dashboard: Research page.
- Brand line (Northvale Coffee Co / Candle Company + mugs, tumblers, pet) via Printify; affiliate Top 10s on FB/IG/
  Pinterest.

## Owner rules (never break)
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
- Claude: verify research output + AI brain on the server (audit); distributor order routing + tracking upload to
  Walmart; customer-message auto-replies; profit tracker; speed up midas/tests/test_midas.py (CI near its limit).
