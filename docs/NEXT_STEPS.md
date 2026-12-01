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
