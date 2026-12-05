# Sellbird (cold email) inside MintMogul

`tools/sellbird` is the open-source Sellbird agent (github.com/ethanplusai/sellbird),
added as a git submodule. It stays a separate program under its own AGPL-3.0 license;
MIDAS code does not import it, so MIDAS's own code is not affected by that license.

It finds businesses, finds the decision-maker, verifies the address, writes a short
email sequence, and handles replies. Nothing sends until you approve it in its Outbox.

## Owner rules for running it
- Send from a separate domain and mailbox (e.g. Google Workspace on a new domain),
  never from midas.rep2026@gmail.com. Warm it up 2-3 weeks before the first send.
- Set `SERPER_API_KEY` (or `TINYFISH_API_KEY`) so web searches go through an API.
  Without one, Sellbird falls back to reading Google/Bing result pages directly.
- Set `REOON_API_KEY` so only verified addresses are emailed.
- Keep autopilot off: approve every email in the Outbox.
- Every email carries your mailing address and an opt-out (CAN-SPAM); Sellbird adds both.

## Setup (on a Mac or Windows PC with Claude Code signed in)
```
git clone --recurse-submodules https://github.com/dtmiescke93/MintMogul
cd MintMogul/tools/sellbird
claude          # then say: "set up Sellbird for me"
```
Or by hand: `python3.13 -m venv .venv && source .venv/bin/activate && pip install -e .`,
`cp .env.example .env`, fill it in, then `sellbird train https://<your site>`,
`sellbird discover`, `sellbird dashboard`, `sellbird run`.

Update to the newest Sellbird: `git submodule update --remote tools/sellbird`.
