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
