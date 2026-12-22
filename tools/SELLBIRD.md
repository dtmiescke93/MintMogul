# Sellbird (cold email) inside MintMogul

`tools/sellbird` is a modified copy of the open-source Sellbird agent
(github.com/ethanplusai/sellbird). It works exactly like upstream, except that it thinks
with free models (Gemini, Cerebras, Groq, Mistral, OpenRouter's free models, or your own
Ollama) instead of a Claude or ChatGPT subscription. What changed is in
`tools/sellbird/MODIFICATIONS.md`. It stays a separate program under its own AGPL-3.0
license (MIDAS code does not import it), and its source must stay public.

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

## Setup (any computer with Python 3.11+; no Claude or ChatGPT plan needed)
```
git clone https://github.com/dtmiescke93/MintMogul
cd MintMogul/tools/sellbird
python3 -m venv .venv && source .venv/bin/activate && pip install -e .
cp .env.example .env      # add GEMINI_API_KEY (free) and your mailbox + verifier keys
sellbird setup            # picks "free" models by default
sellbird train https://<your site>
sellbird discover
sellbird dashboard        # approve emails here
sellbird run
```
`sellbird status --check` shows which free models are ready.
