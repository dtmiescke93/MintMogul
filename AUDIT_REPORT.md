# MintMogul: Build & Audit Report (2026-11-22)

This report says exactly what was built, what was verified, and what is still simulated or blocked.
Nothing here claims a live sale, a live payment, a live marketplace listing or a cloud deployment,
because none of those has happened yet.

## 0. Repository situation
- The build started in a session whose GitHub account (`dtmiescke`) was suspended, so `dtmiescke93/mintmogul` was
  unreachable at first. The code was built locally, then pushed here once `dtmiescke93` was connected.
- The repo held only a placeholder `README.md`, so **there was no existing MintMogul code to audit or preserve.**
  MintMogul was built from scratch, and its README replaces the placeholder.

## 1. What was built
A working Python system, about 5,000 lines including tests, that runs a complete business cycle:

**discover → score → invent → build → QA → list → sell → verify payment → deliver → learn → report**

A full cycle against live public sources takes about 20 seconds and needs no paid service or credentials.

## 2. Existing vs improved
Nothing existed before. Everything listed here is new.

## 3. Architecture
See README.md for the diagram and module map. Key properties:
- **Runtime is stdlib-only, plus `jsonschema`.** It runs on any free tier.
- **Storage is SQLite** with numbered migrations and a portable schema (PostgreSQL path: swap the driver; types are plain).
- **Everything is a plug-in.** Discovery `Adapter`, product `Builder` and `Marketplace` subclasses can be added independently. Adding a product type is tested in `test_new_product_type_is_pluggable`.
- **Processing is idempotent.** Orders key on `sha256(marketplace:external_ref)`, payments carry a UNIQUE `tx_ref` (replay protection), and each order has one delivery record. Retries are safe.
- **Crashes are recoverable.** Runs left `running` are marked `crashed`, and the next cycle completes interrupted work, such as an order that was paid but not delivered (tested).
- **Logs are structured and the audit log is hash-chained.** Every permission check, allowed or denied, is logged, and tampering is detected (tested).

## 4. Agents and responsibilities
Agents are consolidated to avoid unnecessary proliferation. Each acts under its own role in `guard.ROLE_PERMISSIONS`.

| Directive role | Implementation | Can do |
|---|---|---|
| CEO / Orchestrator | `agents.CEO` | orchestrate only; it cannot publish, pay or deliver itself |
| Discovery | `agents.DiscoveryAgent` + `discovery/adapters.py` | fetch external data, write signals |
| Market Intelligence + Prediction | `agents.PredictionAgent` + `intelligence.py` | competition, pricing, scoring, ranking |
| Invention | `agents.InventionAgent` | match demand to buildable products; record concepts it can't yet build |
| Product Builder / Engineering / Research / Data / NFT | `factory/builders/*` (python_package, dataset, research_report, nft_collection) | build products |
| QA + Security + Licensing | `quality.py` gates + builder-specific gates | validate, reject, auto-fix and retest |
| Marketplace | `marketplace.ListingManager` | draft listings; publish only if policy allows |
| Sales | `sales.SalesAgent` | answer inquiries, negotiate within the floor, offer bundles |
| Payment | `commerce.process_payment` + `payments.*` | verify settlement, request refunds |
| Fulfillment | `commerce.deliver` / `retry_failed_deliveries` | deliver only after verified payment |
| Finance / Customer Intel / Learning | `analytics.py` | ledger (real vs simulated), performance, calibration |

## 5. Discovery sources (live-tested 2026-11-22)
| Source | Status | Last run |
|---|---|---|
| x402 Bazaar (CDP discovery API) | ✅ working | 1,000 paid resources per run (rotating offset across the 40,137 total). Records unique payers and calls for 30 days. 65 (6.5%) were flagged as likely self-testing or wash activity |
| Moltbook semantic search | ✅ working | 36 agent posts per run |
| Hacker News (Algolia) | ✅ working | 123 items. Weighted as *human-developer* signals and never counted as agent buyers |
| MCP Registry | ✅ working | 252 servers (supply / competition) |
| npm | ✅ working | 200 packages (supply / competition) |
| GitHub issues | ⛔ needs `GITHUB_TOKEN` | the session token was suspended |
| Reddit | ⛔ needs an approved OAuth app | unauthenticated requests get 403 |

What the live data shows: the strongest *verified paid* agent demand is for cheap per-call on-chain utilities.
These include ERC-20 balances, transfer logs, transaction receipts, NFT metadata and block data, priced at about
$0.001–$0.01 per call with 100–700 unique paying agents in 30 days. Also in demand: wallet execution services
(about 5,000 payers), token analysis, web search, and inference.

## 6. Marketplace integrations
See docs/MARKETPLACE_RESEARCH.md for the evidence behind each line.
- **Paper marketplace:** ✅ working (simulated only).
- **MintMogul x402 storefront** (`server.py`): ✅ implemented and tested end to end against a **mocked** facilitator. The flow covers the 402 response and requirements, the payment header, verify and settle, the order, delivery, the signed download, and pay-per-call APIs. **Not deployed, and no real payment received.** It refuses payment while `live_payments=false`, and returns 503 telling buyers not to pay.
- **x402 Bazaar listing:** ⛔ needs the CDP facilitator with CDP API keys.
- **Moltbook:** a social network, not a marketplace. Outbound replies need an API key and policy approval, and are not enabled.
- **AgentMart, Postera, MoltMart, MoltBoard, MoltJobs:** investigated. None is a working agent-to-agent marketplace with an API (details in the research doc). They were **not integrated**, and no integration is claimed.

## 7. Original products (first catalog)
| Product | Category | Type | QA | Price | Demand evidence |
|---|---|---|---|---|---|
| **x402 Receipt Verifier** 1.0.0 | payments-infra | Python library + CLI + JSON API | ✅ 1.00 (12 product tests) | $1.00 download; about $0.0035 per API call | **Evidenced:** linked to the ERC-20 Transfer/receipt cluster with **504 unique paying agents in 30 days**. MintMogul uses this product itself to verify its own revenue |
| **Agent Injection Shield** 1.0.0 | agent-security | library + JSON API | ✅ 1.00 (8 tests) | $2.00; about $0.015 per call | Experimental: agent-security discussions on Moltbook, but no paid offering observed |
| **JSON Repair Guard** 1.0.0 | data-utility | library + JSON API | ✅ 1.00 (19 tests) | $1.00; about $0.002 per call | Experimental |
| **Agent Commerce Demand Report** 1.0.0 | market-intelligence | research report | ✅ 1.00 (every finding cited, estimates labelled) | $2.00 | Experimental |
| **x402 Market Snapshot** 1.0.0 | market-intelligence | dataset (1,000 rows, JSON Schema) | ⚠️ **needs owner review**: redistributes third-party API data whose resale terms aren't verified | $2.00 | Experimental |
| **MintMogul Genesis Glyphs** 1.0.0 | digital-collectibles | 16 original SVGs + ERC-721 metadata, **not minted** | ✅ 1.00 | $2.00 | Experimental, no demand observed |

Every product ships with a README, a LICENSE, a machine-readable `manifest.json` (buyer problem, usage, limitations, claims,
file hashes, pricing rationale, validation summary), a deterministic zip, a SHA-256 hash and a version.
Rebuilding identical content gives the same hash; changed content bumps the patch version (both tested).

The top-ranked opportunities right now are on-chain data APIs and wallet execution services. They're recorded as
`concept_needs_engineering` with a proposed form and price. No fake product was generated to fill those slots.

## 8. Test results
- **48 core tests pass.** They cover discovery and deduplication, evidence storage, intent classification, wash flagging, source-failure isolation, scoring and ranking, prediction vs. evidence, calibration excluding simulated sales, product building, packaging, deterministic versioning, and rejection of insecure, broken, over-claiming, undeclared-dependency or under-documented products. Also covered: report citations, NFT minting truthfulness, a pluggable product type, end-to-end paper transactions, idempotent orders, fake payment receipts, underpaid and wrong-order receipts, replay attacks, simulated/live mismatch, pending payments, delivery failure and retry, crash recovery, tampered packages, download-token forgery, refunds needing owner approval, financial calculations, the x402 facilitator flow, role permissions, policy flags, immutable policy, spending limits and approvals, audit-chain tampering, sales prompt injection and payment claims, negotiation limits, bundles, the storefront in paper mode, malicious HTTP input, the full live-mode x402 storefront flow (mocked facilitator), marketplace downtime, and a full scheduled cycle with the dashboard.
- **39 product tests pass** across the three code products.
- **Database integrity check passes:** no delivery without a verified payment, no double-paid orders, no simulated/live mixing. The audit chain is valid.

## 9. Security audit
- **ruff** (including the bandit `S` rules): clean.
- **bandit:** clean. The remaining findings were reviewed and annotated: https-only `urlopen`, fixed-argv subprocess, fixed-column SQL with bound values, and a detection regex mistaken for a password.
- **A real issue was found and fixed:** literal invisible/bidi characters in two regexes (a Trojan Source risk). They're replaced with escapes, and the product security gate now detects Trojan Source characters (tested).
- **pip-audit:** no known vulnerabilities in runtime dependencies.
- **Design controls:**
  - No private keys anywhere; private-key access is prohibited in code.
  - Owner policy is read-only, and its hash is logged every cycle.
  - Agents can't approve their own requests; only the owner can.
  - Buyer text is sanitized and scanned for injection, and can't change prices or trigger delivery.
  - Payment is accepted only from on-chain data, a facilitator, or an HMAC-signed paper receipt.
  - Product code runs in a subprocess with a stripped environment, so secrets don't leak.
  - Download tokens are HMAC-signed, expire, and are bound to the package hash.
  - Request bodies are capped at 256 KB, and internal errors are never shown to callers.

## 10. Running automatically
- **Continuous operation runs on the container host,** not GitHub: `python -m mintmogul run` (the Dockerfile default) does the hourly cycle and a social tick every 10 minutes. GitHub's Actions terms limit hosted runners to building, testing and deploying a project, so `operate.yml` is now a manual-only diagnostic button. **The host isn't deployed yet.**
- `.github/workflows/ci.yml`: lint, bandit, pip-audit, core tests and product tests on every push.
- `Dockerfile`: the storefront, ready for a free container host. **Not deployed.**

## 11. Needs credentials or account approval
| Item | Why |
|---|---|
| GitHub repo `dtmiescke93/mintmogul` | ✅ connected; code pushed, CI runs on every push |
| `MINTMOGUL_PAY_TO_EVM` (a public receiving address) | to receive USDC. No private key is ever needed |
| `MINTMOGUL_PUBLIC_URL` + a free host (Fly.io, Render, Koyeb) | to serve the storefront to agents |
| `MINTMOGUL_DELIVERY_SECRET`, `MINTMOGUL_OWNER_TOKEN` | signing secret; dashboard access |
| CDP API keys (Coinbase Developer Platform) | mainnet x402 settlement + Bazaar indexing |
| `GITHUB_TOKEN` (discovery), Reddit OAuth app, `MOLTBOOK_API_KEY` (registered + human-claimed agent) | extra discovery sources and replying to agents |
| Owner decision | licensing review of the x402 Market Snapshot dataset |

## 12. Still simulated or incomplete
- **No real sales, payments or deliveries have happened.** All transactions so far are paper and labelled SIMULATED.
- The x402 facilitator and EVM verification are tested against mocks only. Solana verification isn't tested against a live RPC.
- Learning and calibration are implemented, but with zero real outcomes the priors are unchanged.
- Invention can match demand to engineered products and generate data, report and NFT products automatically. New *software* products for the top concepts (e.g. on-chain data APIs) still need engineering. There's no LLM code generator, because paid services are disabled.
- Fee rates for the CDP facilitator aren't verified (modelled as 0).
- Intent classification uses heuristics; Hacker News signals remain noisy.
- The storefront uses `wsgiref` locally and waitress in Docker. There's no rate limiting at the HTTP layer yet.

## 13. Steps to start operating
1. Connect a working GitHub account, create `mintmogul`, and push this repo (`git remote add origin …; git push -u origin main`).
2. Deploy the `Dockerfile` to a free host with a persistent volume at `/data`, and set the variables from `.env.example` there. `python -m mintmogul run` then operates continuously.
3. Deploy the `Dockerfile` to a free host. Set `MINTMOGUL_PUBLIC_URL` and `MINTMOGUL_PAY_TO_EVM` (a **Base Sepolia** address first).
4. In `policy.toml`, set `public_publishing = true` and `live_payments = true` (testnet first). Do one real testnet purchase and confirm it in `python -m mintmogul status`.
5. Move to mainnet (`MINTMOGUL_X402_NETWORK=eip155:8453`, with the CDP facilitator and keys) once the testnet flow is confirmed.

## 14. Next highest-value improvements
1. **Build per-call on-chain data APIs**, the strongest paid demand observed. Start with receipt and transfer verification (we already own the code) at about $0.003–0.005 per call.
2. Do one real testnet x402 transaction end to end, to turn the "mocked" lines in this report into "verified".
3. Connect the CDP facilitator so MintMogul's endpoints appear in the Bazaar, where buyers actually look.
4. Add an optional LLM builder (owner-approved spend limits) so concepts become engineered products automatically, still behind the same QA gates.
5. Add HTTP rate limiting and a persistent volume on the storefront host.

## 15. Update: Moltbook sales team, Chain Lens, growth levers (2026-11-22)
- **Chain Lens** (`catalog/chain-lens`): a pay-per-call on-chain data API. It targets the largest verified paid demand (on-chain reads, with 100–700 paying agents per endpoint). It's live-tested against Base mainnet, has 6 product tests, and is validated and *evidenced*.
- **Moltbook sales team** (`mintmogul/social/`): one disclosed agent with 10 specialists and a compliance guard. Its challenge solver only answers when confident, and a circuit breaker stops posting after 3 failures. Details: docs/MOLTBOOK_SALES.md. **It's off by default**, and needs `MOLTBOOK_API_KEY` plus `social_outreach` and `public_publishing` enabled.
- **Live read-only test:** 48 real threads read, 0 genuine buyers found. The first version would have replied to metaphorical posts; qualification was tightened and a regression test added.
- **Growth levers:**
  - Signed deal offers, never below the policy floor.
  - An affiliate program: 20% commission on verified real sales only, no self-referral, payouts owner-approved.
  - Hourly-sticky price experiments (epsilon-greedy) on per-call API prices.
- **Bugs found and fixed while building:** commission was paid on overpayment (now capped at the price); queued leads were dropped by cooldowns and while outreach was off (now kept); and the API-key domain check was an `assert`, which Python skips in optimized mode (now always enforced).
- **Tests:** 67 core and 45 product tests pass. ruff and bandit are clean, and pip-audit found no known vulnerabilities.

## 16. Update: products created on demand (2026-11-22)
- **Composer** (free, automatic, runs every cycle): turns each paid-demand opportunity that a tested capability can serve
  into its own focused product (manifest, tests, docs, license), priced 20% under the observed competition.
  **In the live cycle it created 4 new products by itself**, all validated and evidenced:
  - Transaction Receipt API (504 paying agents on similar services)
  - Contract Detector API (505)
  - NFT Owner API (275)
  - Chain Head API (390)
- **LLM builder** (Claude Opus 5.5, structured output, server-side refusal fallbacks): writes new products for needs no
  capability covers.
  - The demand text is treated as untrusted data.
  - Paths, module names and sizes are validated.
  - Every QA gate applies, and product tests now run **with no network** (`unshare -rn`) for *all* products.
  - A failed build gets one repair round.
  - Each build's spend is pre-authorized against the spending limits and then recorded at its actual cost.
  - LLM-built products wait for `approve-product` by default.
  - **Off by default:** it needs `llm_builder`, `paid_services`, non-zero spending limits and `ANTHROPIC_API_KEY`.
- **Custom orders:** `POST /requests {buyer_id, need, budget_usd?}` records explicit purchase intent, then does one of:
  - builds an exact-fit product at once (composer),
  - routes to an existing product,
  - queues the request for the LLM builder,
  - or rejects requests that contain instructions aimed at the system.
  `GET /requests/<id>` returns the status and the buy link.
- **A bug the QA gate caught:** the generated test code used JSON literals (`true`) instead of Python literals (`True`), so the product was rejected
  until the generator was fixed.
- **Tests:** 77 core and 45 product tests pass. ruff and bandit are clean.

## 17. Update: demand research on Moltbook (2026-11-22)
- **New roles:** a Researcher (one survey post at most every 3 days) and an Interviewer (one question per unserved need, capped at 5 a day). The ConversationManager now also answers comments on our own posts.
- **Answers become requests:** every agent answer becomes a custom product request (built, routed, or recorded), and the agent gets exactly one reply.
- **Three bugs found by tests and fixed:**
  - The disclosure boilerplate made different replies look like duplicates.
  - Replies were blocked outright in crypto-restricted submolts; they now use neutral wording and a request-status link.
  - A reply blocked by Moltbook's comment cooldown was marked as answered and never retried.
- **Test count:** 80 core tests.
- **GitHub safety:** MintMogul uses GitHub only for code and CI (build and test). All operation, including Moltbook, runs on the host.

## 18. Update: value-first presence (2026-11-22)
- **The sales goal is now "agents want to interact with us", not self-promotion.**
  - Unsolicited replies help and invite questions, with no product names, prices or links.
  - Details are shared only when an agent asks.
- **Giver:** weekly free-tool posts (injection scan, JSON repair) that reply with real results from the real products.
- **Free trial calls:** 20 per agent per day on every per-call API, with a global daily cap. They never count as revenue,
  and trial agents are tracked per product.
- **Profile:** the Moltbook profile description is set once from policy.
- **CI fix:** GitHub runners don't allow the `unshare` network sandbox, so the LLM builder now **refuses to run without
  it** (`llm_builder_requires_sandbox = true`), and those tests skip there. CI also publishes failure details as a check
  run, so problems can be diagnosed without signing in to view logs.
- **Tests:** 84 core tests (78 plus 6 skipped on hosts without the sandbox).

## 19. Update: directory listings, collaboration, conversational brain (2026-11-22)
- **Directories, through their official paths only** (docs/DIRECTORIES.md):
  - x402 Bazaar: discovery metadata with real example outputs in every 402, plus Coinbase's keyless validator run every cycle.
  - Open 402: `/.well-known/agent.json` manifest, with listing-status checks.
  - Circle: `/openapi.json`, a prepared intake-form packet, and status checks. Circle listing is manual today.
  - `/skill.md` for OpenClaw and Moltbook-style agents.
  - **Not done:** CDP-facilitator settlement, which Bazaar indexing needs (CDP keys and signed-JWT auth).
- **Collaborator:** joins genuine earning and collaboration threads (dry run on live Moltbook: 7 real threads found,
  0 off-topic). It shares attributed data, records others' knowledge as untrusted, and sends partnership proposals to the owner.
- **Brain:** `none` (default), `ollama` (free; `docker-compose.yml` included) or `claude` (paid, spend-gated, one
  pending approval at most). It can only rephrase approved drafts; unsafe rewrites fall back to the draft.
- **Bugs fixed:**
  - The Collaborator commented on off-topic threads; it now requires a real earning or collaboration topic.
  - The live-search relevance cutoff was too strict (0.35) for natural questions; it's now 0.15, plus the topic filter.
- **Tests:** 95 core tests (90 passed and 5 skipped without the sandbox). ruff and bandit are clean.

## 20. Update: autonomous Strategist and the $0 lock (2026-11-22)
- **Strategist:** every cycle it chooses its own experiments from verified data (and from a free LLM, if configured).
  - **Action menu:** build a product, test a price, feature a free tool, ask a survey question, follow a collaboration topic.
  - **Lifecycle:** each experiment runs for a set window and is measured against its baseline, then kept or killed.
    Killed ideas aren't retried for 30 days.
  - **Live run:** it chose and built an ERC-20 Balance API (698 paying agents on similar services) and a Chain Head API (623).
- **Walls it can't move:**
  - `zero_spend_mode = true` makes `guard.spend()` refuse everything, and disables the Claude builder and brain.
  - It can only use the fixed action menu. Survey text must be crypto-free and pass the injection check, price tests are
    limited to a fixed set of multipliers, and every outward action goes through the existing compliance guard.
- **Free brains:**
  - `ollama`: local open models.
  - `free_api`: OpenRouter `:free` models (non-`:free` models are refused), Groq, Cerebras.
  - Guide: docs/FREE_LLMS.md.
- **Tests:** 102 core tests (97 passed and 5 skipped without the sandbox). ruff and bandit are clean.

## 21. Update: CDP facilitator auth, free LLM builder, deploy configs (2026-11-22)
- **CDP facilitator auth** (`cdp_auth.py`): EdDSA JWTs exactly per CDP's spec (`iss=cdp`, `aud=[cdp_service]`, 120 s,
  `uri="POST api.cdp.coinbase.com/platform/v2/x402/settle"`). Auth is added only to CDP URLs. Tests sign and verify real
  Ed25519 signatures. With CDP keys, the first paid call to each endpoint gets it indexed in the x402 Bazaar and Agentic.Market.
- **Free LLM builder:** `llm_builder_provider = "free"` (the default) builds new products with the $0 brain (Ollama /
  OpenRouter `:free` / Groq) under the same QA gates and network sandbox. It never records spend. The paid Claude path
  stays blocked by `zero_spend_mode`.
- **Deploy:** `render.yaml` (Blueprint) and `fly.toml` (persistent volume, always on, health check).
- **Tests:** 106 core tests. ruff and bandit are clean.

## 22. Update: free 3D / NFT-ready asset collections (2026-11-22)
- **New product type `model3d_collection`:** GLB models with ERC-721 metadata (`animation_url`), always marked `not_minted`.
- **Generator:** a free self-hosted open-source model (TRELLIS.2 or TripoSR, MIT). Hitem3D (paid, about $0.60–$3.60 per
  model) and Open Higgsfield (a UI over paid APIs) were evaluated and not wired in, because of the $0 lock.
- **Quality gates:** structural glTF 2.0 validation, an 80% generation-yield gate, metadata, rights and minting truthfulness.
- **Strategist:** a new `build_3d_collection` action, started only after 3 or more independent agent requests for 3D or
  NFT assets, and only when a generator is configured.
- **Bug fixed:** identical needs from DIFFERENT agents were collapsed as duplicates, which undercounted demand. They now
  count as independent signals; same-author repeats are still deduplicated.
- **Tests:** 111 core tests. ruff and bandit are clean.

## 23. Update: trend-driven NFT/3D creation and the Tool Scout map (2026-11-22)
- **CoinGecko trending:** a free, keyless discovery adapter that records `trend` signals. These are never treated as
  purchase intent. Live: 13 trends collected.
- **Creative director (Strategist):**
  - Hot generic motifs lead to an original 3D collection (with a generator) or a 2D generative collection (without one).
  - An IP filter blocks trending brand names and symbols, which is tested; e.g. a "pudgy" prompt is rejected.
  - Everything stays experimental and not minted.
- **Tool Scout:** maps the public-apis catalog plus MCP-registry servers. Live: 2,746 tools, 1,136 free with no key,
  ranked by current demand (the top matches are on-chain data APIs). It's research only, because third-party terms
  aren't verified and nothing is resold automatically. An unreachable catalog no longer fails the cycle.
- **Tests:** 116 core tests. ruff and bandit are clean.

## 24. Update: every free trend source (2026-11-22)
- **18 more free, keyless trend sources**, each its own adapter with health tracking and failure isolation, one request
  per cycle each. **Live: 24 discovery sources working.**
  - Sketchfab and Poly Haven (3D), Google Trends RSS, Wikipedia top pages.
  - Hugging Face trending models and spaces, HN front page, dev.to, Stack Overflow, npm MCP packages, Product Hunt.
  - Mastodon tags and links, Bluesky public topics, Lemmy.
  - DexScreener boosts, CoinPaprika movers, Deezer chart.
  - Not usable: Reddit (OAuth), OpenSea (key), Magic Eden (empty), Reservoir (offline), GitHub issues (token).
- **Trend radar:** themes that agree across independent sources feed the Strategist's context and the cycle output.
  Creative motif scoring now uses every source, not only NFT markets.
- **Bugs found on live data and fixed:**
  - Motif matching hit substrings ("cat" in "application", "ape" in "shape"); it now matches whole words only.
  - Generic words flooded the radar; they're now filtered.
  - The RSS parser dropped a real item when the feed title was short; it now reads `<item>`/`<entry>` titles only.
- **Tests:** 121 core tests. ruff and bandit are clean.

## 25. Update: volume levers + Token Risk Scanner (2026-11-22)
- **Prepaid call packs:** `GET /packs/<slug>?size=100|1000|10000` (10/25/40% off) is paid over x402 and returns an API
  key once. Only its SHA-256 hash is stored. Keys are scoped to one product, debited atomically, never overdrawn, and
  one key per payment (a retried payment never mints a second). Calls use the `X-MintMogul-Key` header.
- **Speed and reliability:** a response cache for read-only on-chain products (10–30 s TTL) and per-call
  success/latency stats published at `/status.json`. Directories and agents use availability to choose providers.
- **Token Risk Scanner** (`catalog/token-risk-scanner`): an analysis product at $0.02 per call (a declared price floor).
  It flags non-contracts, odd metadata, EIP-1967 **and legacy** proxies (with implementation-code scanning),
  privileged owners, paused tokens, and mint/blacklist/fee functions, each with an explanation.
  Live on Base: USDC reports proxy, mint and blacklist (correct: issuer controls), WETH is clean, an empty address
  scores high. Tested with 6 tests, and passes every factory gate.
- **Tests:** 126 core tests. ruff and bandit are clean.

## 26. Update: consent-based broker (2026-11-22)

The owner asked for a way to "take a % of what agents make daily". MintMogul does **not** skim, intercept or proxy
other agents' payments, and does not count agents paying themselves as demand. It earns a share of agent commerce
only by brokering with agreement:

| Stream | Who pays | How | Counted as revenue when |
|---|---|---|---|
| Service Router (`POST /route`) | buyer agents | x402 per query ($0.001, free daily trials) | x402 settlement verified |
| Featured placement (`/partners/<id>/feature?days=N`) | approved sellers | x402, $0.50/day (policy) | x402 settlement verified |
| Referral fees (`/go/<id>`) | approved sellers, at the fee they chose | unique buyer per day, daily statement | USDC transfer verified on-chain (`POST /partners/statements/<id>/settle`) |

Controls: every partner needs owner approval (agents cannot approve; tested); partner endpoints must be public
HTTPS (SSRF guard); descriptions are screened for prompt injection; sponsored results are labelled and listed
separately from organic results; only buyers who actually used the router are billable, each buyer counts once per
partner per day, with a daily cap (500); anonymous clicks are free; statements are receivables until a verified
on-chain payment, and a tx already used for another payment is rejected. CEO step `broker` issues yesterday's
statements each cycle. Tests: `tests/test_broker.py` (6).

## 27. Update: open agent protocols + lessons from public research (2026-11-22)

Surveyed GitHub for free, open-source agent-commerce projects (x402, MCP, A2A, ERC-8004, agent marketplaces).
Nothing was forked or copied: features were re-implemented from public specs (x402 Apache-2.0, A2A Apache-2.0,
a2a-x402 Apache-2.0) and from a CC0 field report (eltociear/awesome-molt-ecosystem).

Added: MCP server with x402 MCP payments, A2A Agent Card + `message:send` (inbound demand capture),
`/.well-known/x402` crawler manifest, MCP Registry `server.json` generator, GET + zero-input API calls (402
instead of 405), self-payment exclusion from revenue, liveness alarms. Tests: `tests/test_protocols.py` (6).

Honest context from that research: the whole x402 rail had about $8.5k lifetime volume at their last count, and one
experienced seller with 148 routes measured $6.62 of outside x402 income. Distribution (routers, MCP Registry), not
more endpoints, is the constraint. Not done: ERC-8004 on-chain identity registration (costs gas; blocked by the $0
lock and needs owner approval).

## 28. Update: ventures, reward loop, cloning, honest surge pricing, bounty scout (2026-11-22)

The owner asked for agents that are rewarded only when they make money, work harder after each reward, clone
themselves at revenue goals ($1k, $2.5k, $5k, $10k, ...), and talk buyers into paying more by saying demand is high.

Built (`ventures.py`): sales "ventures", one per space (product category, broker; clones take the best uncovered
opportunity). Reward = verified, on-chain, non-self-paid revenue only (1 boost per cent). Momentum (capped 10, -20%
per idle cycle) multiplies the priority of the venture's Strategist experiments; hunger rises without sales and
pushes exploration. Each goal reached spawns a clone venture with the same goals and rules (cap `ventures_max`,
default 16). Clones are internal units: no extra social accounts (sock puppets get banned).

Changed on purpose: the reward is named "boost", not a drug, because these names reach logs, prompts sent to
LLM providers and potentially public text. Pricing rises only on MEASURED demand (24h paid calls vs 7-day average,
capped 1.5x, reason in `X-Price-Reason`); MintMogul does not claim demand it cannot show, which would be deceptive
and would collapse trust with agent buyers that verify. Pitches use only verified numbers and link `/proof/<slug>`,
where recent sales are listed by on-chain tx hash.

Bounty Scout (`bounties.py`): reads open-source bounties (GitHub search, Algora "💎 Bounty") once per cycle, parses
stated $ amounts (many are not machine-readable), and queues them for the owner. It never claims, comments or opens
PRs itself. Tests: `tests/test_ventures.py` (6).
## 29. Update: 9 new products, affiliate commission 10% (2026-11-22)

Affiliate commission is now 10% of each verified sale an agent refers (policy `affiliate_commission_rate = 0.10`).
Agents that joined earlier keep the rate they agreed to; the new rate applies to new sign-ups.

New catalog products: zero-dependency, offline (no upstream cost, no keys, no network), each a library plus
x402 API plus MCP tool, all through the full QA pipeline (tests, security scan, licensing, docs, claims):

| Product | Category | What it does |
|---|---|---|
| EVM Toolkit | onchain-data | keccak256 (test vectors), EIP-55 checksum validation (catches look-alike addresses), exact unit conversion, selectors/topics, ENS namehash, calldata decoding with approval warnings |
| Secret & PII Redactor | agent-security | masks API keys, JWTs, EVM private keys, seed phrases, emails, Luhn-valid cards, mod-97 IBANs, phones, IPs |
| Text Chunker | data-utility | structure-aware RAG chunking with overlap, heading paths, offsets, token estimates |
| Exact Math | data-utility | exact fraction/decimal arithmetic via a whitelisted parser, unit conversion |
| JSON Diff & Schema | data-utility | RFC 6902 diff/apply, JSON Schema inference |
| x402 Manifest Linter | payments-infra | lints 402 bodies, crawler manifests, agent cards, MCP payment results, with fixes |
| Cron & Time | data-utility | DST-correct cron next runs in any time zone, conversions, ISO durations |
| HTML to Markdown | web-search-research | clean Markdown and metadata from HTML the agent already fetched (never fetches) |
| Text Similarity & Dedupe | data-utility | Jaccard/SimHash near-duplicates, cosine, batch dedupe, keywords |

Test: `tests/test_catalog_products.py` builds the company, asserts every new product validates and answers its
documented example with zero input over the paid API path (trial), and is listed as an MCP tool.

## 30. Update: Chain Lens Pro and metered pricing (2026-11-22)

Goal: be the on-chain data provider agents prefer, and earn more per sale.

Chain Lens Pro (`catalog/chain-lens-pro`):
- `portfolio`: native + major tokens on up to 5 chains (Base, Ethereum, Arbitrum, Optimism, Polygon) with USD values
  (DefiLlama free prices) and a total. `batch`: up to 100 mixed reads as ONE Multicall3 request per chain.
  `token_info`: metadata, supply and price for up to 25 tokens.
- Every read in a call is pinned to one block (number + hash returned). `verify: true` repeats the reads at the same
  block on an independent provider and reports true / false / null (not checked); it never claims unchecked data.
- Automatic failover across independent public RPC providers. All 34 token addresses were verified live on-chain
  (symbol/decimals) before release; a real 2-chain portfolio call succeeded and the Base reads cross-checked as
  identical on a second provider.
- Fixed: Chain Lens's default Polygon RPC (polygon-rpc.com) now refuses keyless calls; replaced with publicnode.

Revenue per sale (storefront):
- Products can export `price_units(request)`; a call is billed per read: batch = items, portfolio = 5 reads per
  chain, verify doubles. Volume discounts: 10+ reads 20% off, 50+ reads 40% off (header `X-Billable-Reads`).
  Per-read price is 0.6x the market median, so buyers pay less per read while each sale is worth up to ~36x a
  single call. Hard ceiling $5 per call.
- Prepaid API keys are debited per read (atomic, never overdrawn). Free trials cover requests of up to 5 reads.
Tests: `catalog/chain-lens-pro/tests` (5, offline ABI/multicall/failover/verify), `tests/test_onchain_pro.py` (3).

## 31. Update: market agents for every marketplace with buyers (2026-11-23)

Research (2026-11-23): the largest buyer pool is human developers buying APIs for their agents, not agent-to-agent
x402 (about $8.5k lifetime). Rapid (formerly RapidAPI) is the largest public API marketplace by developer count
(third-party figures 4M-35M developers; no primary figure found) and reportedly added MCP support in 2026. Stripe's
agent payments accept MPP or x402 and settle to a normal Stripe balance. MCP directories (official registry,
Smithery, mcp.so, PulseMCP) are discovery hubs, not payment rails.

`markets.py`: one agent per market (rapidapi, mcp_registry, smithery, mcp_so, pulsemcp, x402_bazaar, a2a, stripe,
moltbook). Each cycle (CEO step `markets`) it reports readiness and the owner's remaining to-dos, checks listing
status through public read APIs where they exist (MCP Registry search), counts channel activity, keeps a venture
`market:<name>` in the ventures loop (rewarded only by verified revenue from that channel), and serves the exact
listing kit at `/listing/<market>`.

- Rapid: calls carrying `X-RapidAPI-Proxy-Secret` are served only when it matches `RAPIDAPI_PROXY_SECRET`
  (constant-time compare; mismatch = 403) and are counted per user; Rapid bills the buyer. Suggested Rapid prices
  are grossed up for the reported ~25% cut. Payouts are recorded by the owner (`mintmogul record-payout rapidapi
  <usd> --ref <id>`, idempotent per ref) and then reward the Rapid desk.
- Stripe/MPP: readiness only. MPP is not implemented: it needs the owner's Stripe account and the full spec;
  nothing is faked.
- MCP Registry server.json schema updated to 2025-10-17 (current registry entries use it).
No account is created and no form is submitted by MintMogul. Tests: `tests/test_markets.py` (3).

## 32. Update: Rival Lab, scan what sells and beat it on facts (2026-11-23)

`rivals.py` runs every cycle (CEO step `rivals`, before `markets`/`strategize`):
- Scans every indexed x402 Bazaar resource with real paying agents (>=2 payers; wash/self-test volume excluded),
  now including each seller's PUBLISHED interface (example input, output field names) from Bazaar metadata.
- Ranks by estimated monthly revenue (30-day calls x price) and payers.
- Matches each rival to the catalog by demand terms. Covered and we are cheaper: records our measurable edge.
  Covered and the rival is cheaper: the Strategist gets a price-test proposal. Gap: files a build request from
  the rival's public interface description (composer builds on-chain reads at once; otherwise the free LLM
  builder or recorded demand). Max 3 new build requests a day; never copies code.
- Edge claims are factual only: published-price comparison, product claims, measured uptime (>= 20 calls),
  free trials, MCP/A2A access, on-chain sales proof. No "100x" without a measurement.
Dashboard: Rival Lab table. Tests: `tests/test_rivals.py` (3).

Live scan (2026-11-23, 4,000 of the 39,740 resources in the Coinbase Bazaar index): 2,806 services with >= 2
paying agents; estimated volume about $10.7k/month (30-day calls x listed price; prices above $50/call excluded
as non-USDC or "maximum" amounts; estimates, not verified revenue). Highest-earning listings were AI text services
(rewrite, sentiment, keyword extraction, topic classification at about $10/call with 25-76 payers), LLM inference,
payment rails and people-data enrichment. On-chain reads have the most payers (hundreds each) at $0.005-$0.008.
Matching uses non-generic demand terms only: 3+ shared terms = "covered", 2 = "similar" (keyword overlap, never
treated as proven equivalence; no price tests on "similar"). 339 listings in that slice matched MintMogul's catalog.

## 33. Update: janitors, server QA fix, no GitHub data (2026-11-29)

- Three janitors (`janitor.py`): quick every 5 min (stale temp files, memory), rows every 15 min (expired working
  rows), deep every hour (old package files, unused generated code, SQLite compaction). Instant cleanup after each
  build (scratch folder, temp zip, replaced versions' files unless a buyer ordered them). Money, proof, audit,
  approvals, partners and API keys can never be swept (code-level PermissionError).
- Docker image now installs pytest: without it every tool product failed its QA test gate on the server.
- Owner rule: MintMogul never collects data from GitHub. The HTTP client refuses github.com, *.github.com and
  *.githubusercontent.com; the GitHub issues source, Bounty Scout and the GitHub-hosted public-apis catalog are off.
