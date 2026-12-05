# OpenSEO (SEO research) inside MintMogul

`tools/open-seo` is OpenSEO (github.com/every-app/open-seo, MIT license), linked as a git
submodule so it stays identical to upstream. It's an open-source alternative to Semrush and
Ahrefs: keyword research, rank tracking, competitor insights, backlinks, site audits and AI
visibility, plus an MCP server that AI agents can use.

## What it costs
- The software is free.
- SEO data comes from DataForSEO, pay per call (no subscription; $1 free credit to start).
  Example: a SERP search is about $0.002. Self-hosting has no markup.
- Hosting: Docker on your own computer (free), or a small server (needs at least 4 GB of
  memory), or Cloudflare via EveryApp (about $5 a month).
- Its built-in SEO agent can run on free models: set `OPENROUTER_BASE_URL` to any
  OpenAI-compatible server (for example Gemini's
  `https://generativelanguage.googleapis.com/v1beta/openai` with your Gemini key as
  `OPENROUTER_API_KEY` and `OPENROUTER_MODEL=gemini-3.8-flash`), or use OpenRouter's free models.

## Run it (Docker, on a computer)
```
git clone --recurse-submodules https://github.com/dtmiescke93/MintMogul
cd MintMogul/tools/open-seo
export COMPOSE_FILE=deploy/standalone/compose.yaml
cp deploy/standalone/.env.example deploy/standalone/.env
# in that .env: STORAGE_SECRET_KEY (openssl rand -hex 32), DATAFORSEO_API_KEY,
# and optionally the free-model settings above
docker compose pull && docker compose up -d
```
Open http://localhost:3001 and create the admin account first, before it is reachable from
the internet. Agents connect to `/mcp` with an API key from Settings.

Update to the newest OpenSEO: `git submodule update --remote tools/open-seo`.
