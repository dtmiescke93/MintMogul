# MIDAS + n8n (free)

n8n Community Edition is free when you self-host it for your own business. MIDAS talks to it both ways, signed with a
shared secret, so n8n can do the jobs MIDAS has no key for.

| Workflow (import from `workflows/`) | What it does |
|---|---|
| `1-sales-from-email.json` | Watches Gmail for "you made a sale" emails (Etsy, Payhip, TPT) and books each one as a REAL sale in MIDAS, once (by email id). Closes the money loop for shops without a sales API. |
| `2-free-social-posting.json` | Twice a day asks MIDAS for its best compliant ad and posts it for free to your Facebook Page and Instagram (JPEG link MIDAS serves publicly). |
| `3-alerts-to-email.json` | MIDAS events (sale, book ready, task for you, weekly ad brief) as emails. |
| `4-youtube-shorts.json` | Every afternoon uploads one new 9:16 ad video as a YouTube Short (title, description with the store link, tags). Each video once. |
| `5-email-welcome-series.json` | Each consented parent sign-up from the store gets 3 emails over a week through Brevo's free plan (300 emails/day): welcome → a look inside the book → the series. |
| `6-trend-scout-reddit.json` | Every Monday reads the top Reddit posts about kids' coloring books, counts the themes parents ask for, and sends them to MIDAS as new book ideas (brands and characters are blocked by MIDAS's guardrails). |
| `7-outside-watchdog.json` | Checks MIDAS and MintMogul every 15 minutes from the n8n machine, so you hear about it even if the whole Fly server is down. |
| `8-nightly-backup-drive.json` | Every night saves a full copy of the MIDAS database to your Google Drive. |
| `9-search-console-ideas.json` | **The flywheel's return path.** Every Sunday reads what people searched on Google to find your books and sends those themes to MIDAS as new book ideas. |
| `10a-goldloop-gateway.json` | One signed door into MIDAS that other workflows reuse. Import it first. |
| `10b-goldloop-mcp-server.json` | **Talk to Goldloop from Claude**: "how are sales?", "record a $2.15 KDP sale", "add book ideas: trains, rockets", "run the ad team". Point each tool at the gateway after importing; add the server URL + bearer token as a connector in Claude. |
| `11-error-alarm.json` | Any n8n workflow that fails pings your phone. Set it as the *Error workflow* in each workflow's settings. |
| `12-parent-replies-ideas.json` | When parents reply to the welcome emails ("she loves horses!"), the themes become book ideas. |

## Setup from a phone (about 15 minutes)
1. **Run n8n**: in GitHub, add repository secrets `N8N_ENCRYPTION_KEY` (any long random text) and run
   Actions → **deploy-n8n**. n8n opens at `https://mintmogul-n8n.fly.dev`; create your owner account. (Fly charges about
   $3/month for this machine; n8n itself is free. Skip this step if you already run n8n somewhere.)
2. **Shared secret**: make a long random password and save it twice: GitHub secret `N8N_SHARED_SECRET`, and paste it
   into each workflow's **Settings** node, along with your MIDAS address (`https://<app>.fly.dev:8787`).
3. **MIDAS → n8n**: import workflows 3 and 5, change each webhook path to something random (it works like a
   password), copy both *Production URLs* and save them together, separated by a comma, as GitHub secret `N8N_WEBHOOK_URL`.
4. **Public images**: GitHub secret `MIDAS_PUBLIC_URL` = your MIDAS address (Instagram downloads images from it).
5. Re-run Actions → **deploy-fly** so MIDAS gets the new secrets, then switch each workflow to *Active* in n8n.

Gmail and Facebook/Instagram connect inside n8n (Gmail through n8n's Google sign-in; Facebook needs a long-lived Page
token and your Instagram Business account id, both shown in Meta's Graph API Explorer).

Node fields can shift between n8n versions. After importing, open each node once and check that the fields are filled; run
each workflow manually before switching it to *Active*. See [CATALOG.md](CATALOG.md) for everything else n8n can do for MIDAS.
