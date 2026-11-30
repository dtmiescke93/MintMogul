# MintMogul

An autonomous AI-to-AI digital commerce company. MintMogul **finds what AI agents pay for and ask
for, builds products that meet those needs, validates them, lists them, sells over x402, delivers
after verified payment, and learns from real outcomes.**

> FOLLOW DEMAND. INVENT THE PRODUCT. BUILD IT. SELL IT. LEARN. REPEAT.

Status, what works and what's still simulated: see [AUDIT_REPORT.md](AUDIT_REPORT.md).

## Quick start
```bash
pip install -e ".[dev]"
export MINTMOGUL_DATA=./var
python -m mintmogul cycle                      # one full business cycle against live public sources
python -m mintmogul status                     # products, listings, sources, finance (real vs simulated)
python -m mintmogul dashboard                  # writes var/dashboard.html
python -m mintmogul paper-transaction x402-receipt-verifier   # SIMULATED end-to-end sale + delivery
python -m mintmogul serve --port 8402          # x402 storefront (paper mode by default: refuses payments)
python -m mintmogul integrity                  # DB invariants + tamper-evident audit chain
python -m mintmogul social                     # one Moltbook sales-team tick (read-only unless enabled)
python -m mintmogul run                        # ALWAYS-ON: storefront + hourly cycle + social team every 10 min
python -m mintmogul autobuild                  # create products for current demand right now
python -m mintmogul approve-product <slug>     # owner: release an LLM-built product for sale
pytest -q tests                                # 77 core tests
```

## Goldloop: one system, one loop (`hq/`)
**Goldloop** is the owner's own software. MintMogul and MIDAS are its engines, not separate projects: they run as one
closed loop. Goldloop's name is private (dashboard and owner alerts only); every product carries its own name
(Wigglebee Books coloring books, MintMogul's tools), never "Goldloop". `hq/` is the Goldloop layer, run by the
supervisor every 5 minutes in its own process:
- **One treasury**: both engines' REAL books added into one profit-and-loss (simulated money never counts).
- **Growth fund**: `HQ_GROWTH_FUND_PCT` (default 50%) of MintMogul's real net profit becomes ad and AI money for MIDAS
  (MintMogul sells to AI agents and needs no ads). Every transfer is written to `/data/hq/journal.jsonl`.
- **One event stream**: MintMogul's real sales are announced exactly like MIDAS's: phone push (ntfy) and n8n, tagged by engine.
- **One view**: the dashboard opens with the Goldloop card (both engines' revenue, profit, health, growth fund);
  `/api/hq` serves it. One supervisor, one Fly machine, one volume, one n8n, one watchdog, one backup.

## Complete operating map

The end-to-end architecture for MintMogul, MIDAS, Goldloop/HQ, retail sourcing, publishing, affiliate, freelance, real-estate and n8n lanes is documented in [docs/GOLDLOOP_END_TO_END.md](docs/GOLDLOOP_END_TO_END.md). This is the canonical map of what is wired, partial, owner-gated and not yet verified. Auctions are excluded.

## MIDAS lives here too (`midas/`)
This repo runs **two businesses in one container**: MintMogul (above) and **MIDAS**, which makes and sells kids'
coloring books under **Wigglebee Books** (research -> build -> audit every page -> covers + listings -> sell -> learn).
`ops/run_all.py` starts both, restarts either one if it crashes (with backoff) and restarts MIDAS if its dashboard
stops answering. Each keeps its own data on the same volume (`/data` and `/data/midas`).

- MIDAS dashboard: `https://<app>.fly.dev:8787`. It only opens to the internet when the repository secret
  `MIDAS_DASHBOARD_PASSWORD` is set (otherwise it stays private inside the machine).
- Free picture engines for MIDAS (all optional repository secrets, best first): `AI_GATEWAY_API_KEY` (Vercel: Nano
  Banana on the free monthly credit), `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` (free daily FLUX), `TOGETHER_API_KEY`,
  `HF_TOKEN`, `POLLINATIONS_TOKEN`. Paid ones (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
  `REPLICATE_API_TOKEN`) are only used when allowed, and then only from real revenue.
- Deploy both: Actions -> **deploy-fly** -> Run workflow (same button as before).
- MIDAS details: [midas/README.md](midas/README.md). Tests: `cd midas && python -m pytest tests` (CI runs them as their own job).

## What it sells (catalog)
| Product | For agents that need |
|---|---|
| **Chain Lens Pro**, Chain Lens, Token Risk Scanner, EVM Toolkit | multi-chain portfolios with USD values, 100-read batches pinned to one block with optional cross-provider verification; single reads, token risk, offline EVM utilities |
| x402 Receipt Verifier, x402 Manifest Linter | proof of payment; sellers fixing their 402s, manifests and cards |
| Agent Injection Shield, Secret & PII Redactor | prompt-injection defence; keeping keys and personal data out of outputs |
| JSON Repair Guard, JSON Diff & Schema, Exact Math, Cron & Time | reliable structured output, API change detection, exact maths, scheduling |
| Text Chunker, HTML to Markdown, Text Similarity & Dedupe | RAG/memory, clean web content, dedupe |
| Service Router, Featured Listing | finding the right paid service; sellers getting found |
| On-demand builds, reports, datasets, 3D/NFT collections | anything agents ask for that MintMogul can build |

## Architecture
```
            ┌─────────────────────────── CEO (orchestrator; can only orchestrate) ───────────────────────────┐
discover ──▶ predict ──▶ invent ──▶ build ──▶ QA gates ──▶ list ──▶ sell ──▶ verify payment ──▶ deliver ──▶ learn
adapters     cluster      match /     builder   security,    paper /    sales    on-chain / x402      signed     calibrate
(x402 Bazaar, score       concept     plugins   licensing,   x402       agent    facilitator /        token,     on REAL
Moltbook, HN, rank                    (py pkg,  tests,       store-              paper (HMAC)         retries    outcomes
MCP, npm, GH)                         dataset,  claims,      front                                               only
                                      report,   docs
                                      NFT)
   Guard: role permissions + owner policy (policy.toml, read-only) + spending limits + approvals + hash-chained audit log
   SQLite (PostgreSQL-portable schema, numbered migrations)  ·  stdlib-only runtime  ·  always-on host runtime
```

| Module | Role(s) |
|---|---|
| `agents.py` | CEO orchestrator, Discovery, Prediction, Invention agents; crash recovery |
| `discovery/` | adapters, normalization, deduplication, source health and reliability |
| `intelligence.py` | clustering, scoring (demand, intent, paid payers, competition, willingness to pay, margin, risk, confidence), calibration |
| `factory/` | builder registry, deterministic packaging, versioning, pricing, licenses |
| `quality.py` | QA, security and licensing gates, auto-fix and retest |
| `marketplace.py` | common marketplace interface; paper, x402 storefront and Moltbook providers |
| `sales.py` | inquiries, matching, negotiation within limits, bundles, injection-safe |
| `payments.py` | paper, EVM USDC, Solana USDC and x402 facilitator verification |
| `commerce.py` | idempotent orders, replay protection, delivery, refunds, ledger |
| `analytics.py` | finance (real vs simulated), product performance, learning |
| `server.py` | WSGI storefront (x402, downloads, inquiries, owner dashboard) |
| `guard.py` | permissions, policy, spending, approvals, audit chain |
| `social/` | Moltbook sales team: 10 specialists, compliance guard, challenge solver, circuit breaker ([guide](docs/MOLTBOOK_SALES.md)) |
| `growth.py` | signed deal offers, affiliate program (10%), per-call price experiments |
| `autobuild.py` | **on-demand products**: composer (free, automatic), Claude LLM builder (opt-in), custom orders (`POST /requests`) |
| `runtime.py` | always-on scheduler + storefront for a container host |
| `directories.py` | official listings: x402 Bazaar / Agentic.Market metadata + validation, Open 402 `agent.json`, Circle OpenAPI + intake packet, `skill.md` for OpenClaw-style agents ([guide](docs/DIRECTORIES.md)) |
| `strategist.py` | **autonomous Strategist**: chooses and runs its own $0 experiments (build, price, free tool, survey, collab topic), keeps winners and kills losers |
| `factory/builders/model3d.py` | game-ready GLB 3D collections + ERC-721 metadata from a free self-hosted TRELLIS.2/TripoSR generator; never minted ([guide](docs/MEDIA3D.md)) |
| `trends.py` | NFT/market trend signals (CoinGecko, free) + creative director: original 2D/3D collections on hot generic motifs, IP filter against trending brands |
| `trend_sources.py` | 18 more free, keyless trend sources (Sketchfab, Poly Haven, Google Trends, Wikipedia, Hugging Face, GitHub/HN/dev.to/Stack Overflow, Mastodon, Bluesky, Lemmy, Product Hunt, DexScreener, CoinPaprika, Deezer...) + cross-source trend radar |
| `toolmap.py` | Tool Scout: map of ~2,700 free APIs (public-apis) and MCP servers, ranked by current demand (research only, no automatic resale) |
| `revenue.py` | prepaid call packs (100/1,000/10,000 calls at 10/25/40% off; hashed, atomically-debited API keys), response cache for on-chain reads, `/status.json` 7-day availability and latency |
| `broker.py` | **agent-to-agent broker**: paid Service Router (`POST /route`), seller program with owner-approved partners, labelled featured placement (x402), agreed per-referral fees, daily statements settled and verified on-chain |
| `protocols.py` | **every open agent protocol**: MCP server (`/mcp`, x402 MCP transport), A2A Agent Card + `message:send`, `/.well-known/x402` crawler manifest, MCP Registry `server.json` ([guide](docs/PROTOCOLS.md)) |
| `rivals.py` | **Rival Lab**: ranks every paid x402 service by estimated monthly revenue, matches it to our catalog, files build requests for gaps, proposes price tests where a rival is cheaper, records our factual edge |
| `markets.py` | **market agents**, one per marketplace (Rapid, MCP Registry, Smithery, mcp.so, PulseMCP, x402 Bazaar, A2A, Stripe, Moltbook): readiness, listing status, channel activity, listing kits at `/listing/<market>`, each a venture in the reward loop |
| `liveness.py` | alarms on time since last success (cycle, sources), shown on the dashboard and `/status.json` |
| `cdp_auth.py` | Coinbase CDP JWT (EdDSA) auth for the CDP x402 facilitator, which is what gets endpoints indexed in the Bazaar |
| `brain.py` | optional conversational brain: `none` (templates), `ollama` (free local open models), `colibri` (free local frontier MoE models, [JustVugg/colibri](https://github.com/JustVugg/colibri)), `claude` (paid); can only rephrase approved drafts |

New product types: subclass `factory.Builder`, implement `build()` + `validate()`, register it.
New sales channels: subclass `marketplace.Marketplace`. New discovery sources: subclass `discovery.Adapter`.

## Safety defaults (policy.toml)
Research, discovery, product generation and testing, and draft listings are **on**. Public publishing, live payments,
paid services, wallet transfers and NFT minting are **off**. Refunds need owner approval, and private-key access is
prohibited in code. Spending limits are $0. Change only by editing `policy.toml` yourself. Agents can't write it.

## Goldloop free brain, video learner and knowledge vault

- **Free brain** (`hq/freebrain.py`): one LLM router for MIDAS, MintMogul and the learner, over every free tier:
  Gemini, Groq, Cerebras, SambaNova, NVIDIA, Mistral, OpenRouter (`:free` models only), Z.ai GLM, Cohere,
  Cloudflare Workers AI, Hugging Face, Ollama Cloud, LongCat and local Ollama. Three no-key services (LLM7,
  Pollinations, OVHcloud) go last and are never used for private data. Model lists are read live because free
  models rotate. When a tier hits its limit the next one answers. A cut-off answer is handed to the next model,
  which continues from the same spot. Load is spread so no tier becomes the bottleneck; `Session` lets any model
  pick up a conversation. Add any of these keys as secrets: `GEMINI_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY`,
  `SAMBANOVA_API_KEY`, `NVIDIA_API_KEY`, `MISTRAL_API_KEY`, `OPENROUTER_API_KEY`, `ZAI_API_KEY`, `COHERE_API_KEY`,
  `HF_TOKEN`, `OLLAMA_API_KEY`, `LONGCAT_API_KEY`, `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN`.
- **Video learner** (`hq/learn.py`): uses [claude-video's Watch skill](https://github.com/bradautomates/claude-video)
  (in `vendor/claude-video`, MIT) to watch a video, then the free brain turns it into a lesson, action cards
  and a reusable tool. From the phone: GitHub app > Actions > *Learn from a video* > paste a link, or add a line to
  `knowledge/queue.txt`.
- **Knowledge vault** (`knowledge/`): an Obsidian vault written with
  [kepano/obsidian-skills](https://github.com/kepano/obsidian-skills) (in `vendor/obsidian-skills`, MIT). It holds the
  lessons as notes with properties and links, `Lessons.base` (table and cards), `Actions.base` (a kanban board for
  applying the lessons), `Goldloop map.canvas`, and `SKILL.md` so Claude can use every lesson's tool on the projects.
  MIDAS agents read matching lessons automatically (`GOLDLOOP_LESSONS=off` turns it off).
- **Morning page** (`hq/morning.py`): a 7:00 phone alert with yesterday's money, the agent log and what needs your
  yes, plus interrupts for approvals waiting, unsubscribe spikes, free AI running low, the ad wallet running low
  and agent errors.

## Scout, browser, channels, seasons and markets

- **Scout** (`hq/scout.py`, daily GitHub Action *Goldloop scout*): one scout per product line (18), all running
  every day, each with its own search seeds, communities and video topic; reports in `knowledge/scans/<line>/`. The free brain turns the signals into product
  ideas for any line (MIDAS guardrails screen them again), invents trends Goldloop can start, hunts the best new
  videos to learn from, and runs a weekly tool hunt. Everything lands in the vault.
- **Browser** (`hq/browser.py`): Google first through Gemini's official Google Search grounding
  (`GOOGLE_SEARCH_API_KEY`, a separate billing project, capped at 4,500 a month), then DuckDuckGo and Mojeek. Pages are
  read in real headless Google Chrome/Chromium. It runs a research loop with sources, read-only.
- **Tool hunter** (`hq/toolhunt.py`): free GitHub repos and MCP servers for every goal; only permissive licenses;
  notes in `knowledge/tools` and `Tools.base`, audited before use.
- **AI channels** (`midas/midas/channels.py`): Quiet Hours (synthesized rain/ocean/fire/brown-noise long videos),
  Everyday Chaos (original comedy shorts), Five Things (trend explainers). Each video waits for the owner's yes;
  n8n workflow 4 uploads approved ones with the AI disclosure.
- **Seasons** (`hq/seasons.py`) and **markets** (`hq/markets.py`): the retail calendar with lead times and month
  notes, and the 28 places Goldloop can sell, earn commission or get paid, with what each needs.
- Full map and key list: `docs/goldloop-map.html`.

## Product hunters and the freelance desk

- **Product hunters** (`hq/hunters.py`): two per product line (36), daily after the scouts. Winners hunters go after
  what already sells, Gaps hunters after unmet demand. Each plans its own searches, gathers evidence, proposes,
  runs a skeptical critic pass and a live demand check, never repeats a find, and gains weight when its finds sell.
- **Freelance desk** (`hq/freelance.py`, MintMogul): Freelancer.com official API plus the free Remotive, Remote OK,
  Himalayas, Jobicy, Arbeitnow and GitHub bounty feeds. It writes honest AI-assisted proposals, auto-bids only on
  Freelancer.com when `FREELANCE_AUTOBID=1`, drafts and QA-checks deliverables, and books pay as MintMogul revenue.
  Upwork works only through its official MCP server; Fiverr gigs are prepared for you.

## Specialists, playbooks, humanizer, faith books, kids channel, Flashloop

- `hq/specialists.py`: 9 freelance specialist bots with personas, playbooks, tools, checks and self-learning.
- `hq/playbooks.py`: open-source expert playbooks (vendor/playbooks: marketingskills, agency-agents, impeccable,
  last30days, humanizer) added to agents' prompts as guidance.
- `hq/humanizer.py`: "sounds like AI" score + humanizer rewrite (kept only if better and facts unchanged).
- `midas/midas/faith.py`: Christian, Jewish and Islamic children's storybooks with their own auditor; owner approval.
- Wigglebee Kids channel (made-for-kids read-alongs); n8n uploads honor each video's made-for-kids flag.
- `hq/browser.recent()`: last-30-days research; `vendor/catalogs/tools.json`: 1,744 vetted-candidate tools.
- `ops/n8n_sync.py`: n8n workflows install themselves from the repo (`N8N_API_KEY`).
- Flashloop premium engine: `docs/flashloop.md`.
- Free media engines (voice, stock video/photo, sounds, AI clips): `midas/midas/studio/freemedia.py`, `docs/free-media.md`. New optional free keys: PEXELS_API_KEY, PIXABAY_API_KEY, FREESOUND_API_KEY; repo variable KOKORO=1. n8n self-install: N8N_URL, N8N_API_KEY.
