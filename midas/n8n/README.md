# MIDAS + n8n (free)

n8n Community Edition is free when you self-host it for your own business. MIDAS talks to it both ways, signed with a
shared secret, so n8n can do the jobs MIDAS has no key for.

| Workflow (import from `workflows/`) | What it does |
|---|---|
| `1-sales-from-email.json` | Watches Gmail for "you made a sale" emails (Etsy, Payhip, TPT) and books each one as a REAL sale in MIDAS, once (by email id). Closes the money loop for shops without a sales API. |
| `2-free-social-posting.json` | Twice a day asks MIDAS for its best compliant ad and posts it for free to your Facebook Page and Instagram (JPEG link MIDAS serves publicly). |
| `3-alerts-to-email.json` | MIDAS events (sale, book ready, task for you, weekly ad brief) as emails. |

## Setup from a phone (about 15 minutes)
1. **Run n8n**: in GitHub, add repository secrets `N8N_ENCRYPTION_KEY` (any long random text) and run
   Actions → **deploy-n8n**. n8n opens at `https://mintmogul-n8n.fly.dev`; create your owner account. (Fly charges about
   $3/month for this machine; n8n itself is free. Skip this step if you already run n8n somewhere.)
2. **Shared secret**: make a long random password and save it twice: GitHub secret `N8N_SHARED_SECRET`, and paste it
   into each workflow's **Settings** node, along with your MIDAS address (`https://<app>.fly.dev:8787`).
3. **MIDAS → n8n**: import workflow 3, open its first node, copy the *Production URL*, save it as GitHub secret
   `N8N_WEBHOOK_URL`. Change the webhook path to something random first: it works like a password.
4. **Public images**: GitHub secret `MIDAS_PUBLIC_URL` = your MIDAS address (Instagram downloads images from it).
5. Re-run Actions → **deploy-fly** so MIDAS gets the new secrets, then switch each workflow to *Active* in n8n.

Gmail and Facebook/Instagram connect inside n8n (Gmail through n8n's Google sign-in; Facebook needs a long-lived Page
token and your Instagram Business account id, both shown in Meta's Graph API Explorer).
