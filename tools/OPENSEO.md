# OpenSEO (SEO research) inside MintMogul

`tools/open-seo` is OpenSEO (github.com/every-app/open-seo, MIT license), linked as a git
submodule so it stays identical to upstream. It's an open-source alternative to Semrush and
Ahrefs: keyword research, rank tracking, competitor insights, backlinks, site audits and AI
visibility, plus an MCP server that AI agents can use.

## Free SEO data: MintMogul's own SEOData (instead of paying DataForSEO)
`hq/seodata` is MintMogul's own service that speaks DataForSEO's API, so OpenSEO works with it unchanged except
for one setting. It answers from free, official sources:

| OpenSEO feature | Where SEOData gets it |
|---|---|
| Search volume, CPC, competition | The volume engine (`hq/seodata/volume.py`): Google's own numbers first (Keyword Planner exact numbers on a spending Ads account; Keyword Planner ranges on a free account as hard bounds; Search Console impressions of your pages turned into volume by position), then a Bayesian estimate from similar keywords with Google numbers and a self-refitting prior. Each number carries `volume_source`, `volume_low`/`volume_high` and `confidence` |
| Keyword ideas / suggestions | Datamuse, Wikipedia, and the free AI models tuned to what MintMogul sells |
| Live Google results, rank tracking, SERP competitors | Gemini's Google Search, Tavily, Brave Search API |
| Site audits (Lighthouse) | Google PageSpeed Insights |
| Domain strength, backlink summary | Open PageRank (estimate) |
| Backlink lists, other sites' ranked keywords, AI-mention databases, business listings | Not available free: empty, or the real DataForSEO if you set keys and a daily dollar cap |

Turn it on:
1. On the MintMogul server set `SEODATA_LOGIN` and `SEODATA_PASSWORD` (any values). `ops/run_all.py` then starts it
   on port 8790 (this machine only). Optional free keys: `OPENPAGERANK_API_KEY`, `BRAVE_API_KEY`,
   `PAGESPEED_API_KEY`, and the Google Ads keys (`GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CLIENT_ID`,
   `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN`, `GOOGLE_ADS_CUSTOMER_ID`) for exact volumes.
2. Build OpenSEO with the one small change that lets it use another address (it applies cleanly):
   ```
   cd tools/open-seo && git apply ../patches/open-seo-dataforseo-base-url.patch
   export COMPOSE_FILE=deploy/standalone/compose.yaml:deploy/standalone/compose.build.yaml
   ```
3. In `deploy/standalone/.env`: `DATAFORSEO_BASE_URL=http://127.0.0.1:8790` (or the server's private address) and
   `DATAFORSEO_API_KEY=` the output of `printf 'LOGIN:PASSWORD' | base64` with your SEOData login.
4. `docker compose up -d --build`.

Feed it Google's real numbers (each makes every estimate better):
- **Search Console** (best, free): create a Google OAuth client with the read-only Search Console scope and set
  `GSC_CLIENT_ID`, `GSC_CLIENT_SECRET`, `GSC_REFRESH_TOKEN` (optional `GSC_SITES`). MIDAS syncs it daily.
- **Keyword Planner export**: in Google Ads, Keyword Planner > Discover new keywords > Download keyword ideas, then
  give the file to MIDAS (`seo_data` tool, `import_planner`) or POST it to `/v3/mintmogul/planner_import`.
- **Keyword Planner API**: the Google Ads keys above. On a non-spending account set `GOOGLE_ADS_LIMITED_DATA=1`
  (or leave `auto`) so its rounded numbers are used as ranges.

Optional paid backup for the thin parts: `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` and `SEODATA_DAILY_USD_CAP`
(for example `0.50`) on the MintMogul server. Leave the cap unset and it never spends.

## What it costs (with real DataForSEO instead)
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
