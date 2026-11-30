# Goldloop End-to-End Operating Map

**Purpose:** one operating system for every business engine in this repository, without collapsing distinct business models into one unsafe workflow.

## 1. The actual system boundary

This repository is not only the Walmart / eBay / Amazon retail scout. It contains several business engines and a supervisor:

- **MintMogul** — AI-agent-to-AI-agent digital products, data/API tools, service routing, directories, x402 checkout, payment verification, digital delivery, and outcome learning.
- **MIDAS** — consumer commerce and product businesses: retail product research and sourcing, physical-product opportunities, books/printables, digital products, organic marketing, ads, creator channels, marketplace listings and sales reporting.
- **Goldloop / HQ** — the control plane: supervisor, shared company P&L, treasury/growth-fund accounting, health checks, alerts, morning report, knowledge vault, lessons, sector oversight and daily research.
- **Freelance / service desk** — external service opportunities and bounties; proposals and deliveries remain approval-gated.
- **Real-estate desks** — separate property and referral research pipelines; not product inventory and not merged into retail economics.
- **n8n workflows** — event-driven integrations for sales email, social publishing, alerts, welcome email, trend research, backups, search-console ideas, Goldloop MCP and error alarms.
- **Catalog and vendor assets** — reusable products (including Chain Lens, security/data utilities, x402 tools and 3D/NFT-ready assets), open-source playbooks, skills and reference tools. Flashloop and other specialist product lines are separate ventures, not one generic retail SKU. These files are not automatically running agents or connected services merely because they are in the repository.

The runtime supervisor in ops/run_all.py starts the business processes and restarts failures. hq/loop.py is the company-level review and treasury cycle. MintMogul and MIDAS keep separate databases and accounting; HQ combines their verified real results without mixing simulated revenue into real profit.

## 2. Four separate operating lanes

Do not force every product through the same checkout or fulfillment logic.

### Lane A — AI-agent digital commerce (MintMogul)

`public demand / paid-use signals / MCP & API catalogs / developer communities`
→ normalize and deduplicate source evidence
→ classify buyer intent, actual payers, competition, willingness to pay, margin and confidence
→ rank demand clusters and identify gaps
→ invent a buildable product or service
→ build package / dataset / report / API / tool / 3D asset
→ security, license, schema, tests, claims and quality gates
→ draft listings and directory metadata
→ owner policy check before any public publication
→ inquiry and buyer matching
→ order creation with idempotency
→ payment proof verification (paper by default; live x402/chain paths are policy-gated)
→ signed delivery and retry
→ refund exposure / owner approval
→ real-only revenue, cost, conversion and payer learning
→ update ranking, pricing and product roadmap.

Existing core modules: mintmogul/agents.py, discovery/, intelligence.py, factory/, quality.py, marketplace.py, sales.py, payments.py, commerce.py, analytics.py, server.py, guard.py, directories.py, protocols.py, broker.py, revenue.py, strategist.py, ventures.py, rivals.py, markets.py, trend_sources.py, toolmap.py, social/.

### Lane B — Physical retail / resale / sourcing (MIDAS Retail Ops)

`store / marketplace / clearance / outlet / fixed-price listing / supplier / distributor leads`
→ product identity and exact SKU / UPC / model
→ demand proof (completed sales, purchase velocity, trend, stockout history)
→ competition and price-history audit
→ product restriction / counterfeit / provenance / warranty screen
→ supplier discovery
→ exact-match, supplier legitimacy, inventory, MOQ, lead-time and freight verification
→ category- and account-specific marketplace fee model
→ landed cost, net contribution, return reserve, ROI and capital exposure
→ standard or high-ticket risk gates
→ ranked owner-review handoff and listing draft
→ owner obtains/validates supplier and marketplace approvals
→ only after separate explicit authorization: purchase, list, fulfill and advertise
→ import actual order, refund, fee, return and inventory outcomes
→ update capture rate, sell-through, supplier reliability and category learning
→ repeat discovery with better source weights.

Existing modules: midas/midas/retail_ops.py, walmart_gaps.py, connectors.py, programs.py, syndicate.py, sales_sync.py, board.py, guardrails.py, config.py, db.py, and Retail Ops dashboard.

**Important separation:** a physical item opportunity must not be sent to the digital-product autobuilder as if it were a Python package or report. It remains in the retail pipeline until its own supplier, inventory, fee, compliance and owner-approval gates pass.

### Lane C — Books, printables, POD, digital downloads and media (MIDAS Studio)

`trend / keyword / buyer problem`
→ niche and product concept
→ original content / artwork / page generation
→ page-by-page quality, originality, age-appropriateness and rights review
→ interior, cover, mockup, listing metadata and promotional assets
→ platform-specific draft for KDP, Lulu, Etsy, Shopify, Gumroad/Payhip and eligible POD channels
→ owner approval and account setup
→ publication only where explicitly enabled
→ sales/royalty import (API, n8n sales email, webhook or report)
→ actual profit, returns, quality and audience learning
→ sequels and related products for demonstrated winners.

Existing modules: midas/midas/studio/, faith.py, factory-like book workflows, site.py, publisher.py, syndicate.py, channels.py, n8n workflows, adteam.py, organic.py, creative.py, sales_sync.py and flywheel.py.

### Lane D — Services, freelance, real estate and partner revenue

These are separate opportunity types with their own evidence, legal and fulfillment rules:
- Freelance desk: source jobs/bounties → qualify scope → draft honest proposal → owner approval (unless a specifically enabled bounded auto-bid rule) → deliverable build and QA → customer acceptance/payment → ledger.
- Real estate: source and qualify leads → property/deal underwriting → compliance and provenance → owner review → owner signs/contacts; never auto-buy or bind the owner.
- Affiliate / partner revenue: discover program → verify official terms, geography, attribution, commission and payout → owner enrollment → approved links/content → click/conversion attribution → reconcile actual commission.
- B2B software / data licensing: demand evidence → rights and license review → package/API → terms and pricing → customer contract/payment → metered usage and renewal learning.

## 3. Goldloop control plane

`ops/run_all.py` supervises the app processes and restarts crashed processes.
`hq/loop.py` performs the company cycle:
1. Read MintMogul and MIDAS books independently.
2. Compute consolidated REAL revenue and net profit; simulated money is not counted.
3. Calculate the configured growth-fund transfer and write its journal entry.
4. Publish a unified sale event stream and health status.
5. Run daily feeder, sector overseers and chief-of-staff recommendations.
6. Schedule the daily research scan, freelance desk and media-channel production.
7. Sync new knowledge/lessons, market/program status and the owner morning page.
8. Persist one status document for dashboard/alerts.

The Goldloop layer is the coordinator and reviewer, not a replacement for each lane's specialized transaction engine.

## 4. Automation and infrastructure layer

- `ops/run_all.py` is the process supervisor for the app processes.
- `.github/workflows/` contains CI, deployment, operating, scouting, video-learning, key-check and integration workflows (including Fly, n8n, Oracle and Composio-related workflows). Workflow files existing in GitHub do not prove a workflow ran successfully or that a host is deployed.
- `midas/n8n/workflows/` holds event workflows for sales from email, social posting, alerts, welcome sequences, trend scouting, watchdog checks, backups, Search Console and Goldloop MCP.
- `hq/bridges.py` can discover and invoke configured Zapier, Composio and custom MCP servers. Read-only tools may run directly; actions that send, buy, publish, delete or modify are queued for owner approval.
- `hq/freebrain.py`, `hq/browser.py`, `hq/toolhunt.py` and `hq/learn.py` provide model routing, read-only web research, tool discovery and video-to-lesson learning. A provider key or catalog entry is not proof of a working live connection.
- `knowledge/` is the shared lesson and action vault; `vendor/` contains third-party skill/playbook repositories; `catalog/` contains MintMogul product packages; `docs/` contains operating guides and research.

These are shared capabilities used by the business lanes, not additional commerce checkouts. Keep secrets in deployment secret stores, not repository files.

## 4. New MIDAS commerce coordinator in this change

`midas/midas/commerce_loop.py` is now the single entry point for retail sourcing and daily marketplace-program operations.

- `sourcing_tick()`: runs the existing Retail Ops evidence → supplier economics → owner-review workflow and returns the unified pipeline snapshot.
- `daily_live()`: routes the existing daily syndication, marketplace setup, Walmart gap/stock checks, program eligibility tasks, real-estate desks and replica research through the existing self-healing stage guard.
- `snapshot()`: exposes candidate stages, owner-review handoffs, program status, real ledger totals, learning segments, latest run and safety policy.

The MIDAS engine now calls this coordinator at the existing cadence: sourcing each 10 cycles; broader external discovery each 60 cycles; coordinated marketplace operations once per 288 cycles while in live mode. Existing live sales synchronization remains a separate idempotent step before daily operations. This avoids running duplicate syncs or changing the engine's existing schedule. The 5-minute Goldloop HQ cycle also reads the same coordinator snapshot into its company status, so retail pipeline health is visible alongside both businesses' consolidated real P&L.

Authenticated endpoint: `GET /api/commerce-loop`.
Retail Ops dashboard now includes the unified pipeline counts and program/ledger summary.

## 5. Cross-lane handoff contract

Use stable IDs and explicit event names when linking modules. Never infer a downstream stage from a search hit.

| Event | Required evidence | Allowed next step |
|---|---|---|
| `demand.signal.observed` | source, timestamp, URL/ref, raw payload hash | normalize/dedupe |
| `demand.opportunity.qualified` | independent evidence, demand score, confidence, risk flags | route to correct lane |
| `product.build.requested` | buyer need, scope, acceptance tests, license | digital builder |
| `product.qa.passed` | test report, security/license checks, artifact hash | listing draft |
| `retail.supplier.qualified` | exact match, verified supplier, stock evidence, MOQ, freight, warranty | economics / owner review |
| `commerce.owner.approved` | owner decision, scope, limits, timestamp | only the specifically approved action |
| `commerce.order.created` | idempotency key, buyer, product, channel, total | await payment |
| `commerce.payment.verified` | provider proof, amount, asset/currency, recipient, replay check | fulfill |
| `commerce.delivery.confirmed` | artifact/fulfillment reference, timestamp | reconcile |
| `commerce.sale.reconciled` | order ID, gross, fees, COGS, shipping, returns, net | real-only learning |
| `commerce.refund.requested` | order, reason, amount, exposure | owner decision |
| `commerce.outcome.learned` | reconciled real outcome, source lineage | recalibrate and rescan |

Each event should retain source lineage, timestamps, external IDs, confidence, status, evidence references and a dedupe key. A source listing, bestseller badge, estimated sales figure, or supplier search result is not a completed sale, stock confirmation or authorization.



### Canonical event contract implementation

`hq/events.py` now defines the allow-listed event vocabulary and a shared `publish_event()` entry point for demand, qualification, build/QA, supplier, owner approval, listing, order, payment, fulfillment, delivery, sale, refund, commission, payout, learning and circuit-breaker facts. Unsupported event names and non-object payloads are rejected. `hq/bus.py` is a compatibility facade over this contract. The dispatcher forwards canonical event names plus stable event IDs/keys to n8n; verified sale events additionally trigger the existing phone notification.

**Wiring boundary:** this creates the shared contract and relay, not automatic publishers in every business module. MintMogul and MIDAS real-sale paths are wired; the other event families remain available for lane-specific source instrumentation. The outbox is not transactionally atomic with each engine's SQLite ledger, and delivery remains at-least-once. A crash between external delivery and acknowledgement can repeat a notification, so external consumers must deduplicate on `event_key`. Do not treat an event's presence as payment verification or owner approval unless the source event itself contains the required evidence.

## 6. Canonical product/opportunity record

Every opportunity should carry:
- stable internal ID and lane (agent digital / retail / publishing / service / real estate / affiliate);
- product name, exact model/SKU/UPC or digital version/hash;
- source channel, source URL, source timestamp, image rights/source, raw evidence hash;
- demand proof type and observation window; completed sales separated from estimates;
- active competition, seller count, price history, stock status and confidence;
- supplier identity, authorization, exact-match, quantity, MOQ, lead time, warranty, condition, provenance and evidence;
- unit price, freight, tax/duty where relevant, packaging, platform fee, payment fee, ad spend, expected returns and reserve;
- gross revenue, contribution margin, ROI, cash required, downside and break-even;
- legal/compliance/restriction flags, license and image usage rights;
- program eligibility, application state, API scopes, approval and credential status;
- owner decision, listing/order/fulfillment references;
- actual units, revenue, fees, COGS, returns, refunds and net profit;
- lifecycle state, last verified timestamp and learning attribution.

Do not mix the acquisition marketplace with the destination sales marketplace. Do not use a generic 15% fee placeholder as final purchase math. Missing fee, stock, demand or supplier proof means the opportunity stays unverified.

## 7. Operating cadence and recovery

| Frequency | Work |
|---|---|
| Every engine cycle | core discovery/build/QA/listing drafts, sales/creative/risk decisions, self-healing stages |
| Every 10 MIDAS cycles | retail sourcing/evidence/supplier analysis |
| Every 60 MIDAS cycles | expanded public discovery across the registered non-auction channels |
| Every 288 MIDAS cycles in live mode | daily marketplace/program, WFS, property and replica work |
| Every MintMogul cycle (default hourly) | AI-agent demand, prediction, build, QA, directories, payment recovery, learn/report |
| Every 10 minutes by default | social team tick, policy-gated |
| Every 5 minutes | Goldloop company oversight (subject to process cadence) |
| Daily | line scouts/hunters, knowledge learner, sector oversight, affiliate/program status, content generation |
| Every 2 hours when enabled | freelance desk |

Recovery rules:
- Every stage is isolated; a failing source should not stop other sources.
- Use per-source cursors and idempotency keys for ingestion.
- Re-running a stage must not double-create orders, sales, payments, payouts or deliveries.
- Dead-letter or quarantine malformed, duplicate, suspicious and rights-unclear records.
- Store last-success, last-attempt, error count, latency, records in/out and next due time per adapter.
- A failed or stale connector is marked unavailable, never silently treated as empty inventory or zero demand.
- Preserve existing selfheal circuit breakers and process supervisor restarts.

## 8. What is actually wired versus a target

### Existing runtime paths (repository code)
- MintMogul CEO cycle and hourly scheduler; digital demand discovery, ranking, product builders, QA, listing drafts, directories, sales/inquiry handling, payment verification, delivery/retries, finance and learning.
- MIDAS engine cycle, trends, product/creative decisions, organic channels, Studio, retail sourcing, Walmart gap scanner, marketplace connectors, seller-program tracker, syndication, sales sync, books/media, ad team and learning.
- Goldloop process supervision, consolidated real P&L/growth fund, health/status, knowledge and daily overseers.
- n8n workflow definitions for sales email, social publishing, alerts, welcome email, Reddit trend research, watchdog, backups, Search Console and Goldloop MCP.

### Partial / credential-dependent
- Marketplace and seller APIs, Shopify and sales-channel connectors, affiliate network enrollment, Walmart supplier programs, Amazon SP-API, eBay seller operations, supplier feeds, payment facilitators, social posting, creator uploads, ad accounts, freelance platforms and external MCP bridges.
- Credential presence is not proof of a successful authenticated request; each integration needs a safe read-only smoke test and a recorded last-success.
- Some research features are seller-console UI tools, not public APIs (for example Amazon Product Opportunity Explorer).

### Research-only / owner-gated
- Public search-based merchant/supplier leads, program application opportunities, real-estate leads, freelance proposals, listing drafts, ads and social content.
- Owner approval is required for program enrollment, contacting suppliers, purchases, public listings, paid traffic, payouts, refunds and legal commitments.

### Not verified by this change
- A live marketplace sale, paid affiliate conversion, supplier stock confirmation, API-wide integration, live payment, public deployment or external account approval.
- CI and tests must pass before merge; no local runtime execution is claimed.

## 9. Auction exclusion

Hard exclusion across the whole project:
- no auction websites, auction listings, bidding, auction sourcing, auction liquidation, auction feeds or auction-specific software features;
- eBay research is fixed-price only; do not query or ingest auction-format listings;
- do not use Whatnot or auction-based liquidation venues;
- do not implement a program integration if qualification requires adding auction support.

Non-auction fixed-price marketplaces, standard retail stores, authorized wholesale, distributor feeds, clearance, outlet, refurbished, open-box and fixed-price overstock are allowed subject to source terms and evidence checks.

## 10. Safety and operating truth

- Current policy remains owner-controlled; zero-spend and no live payments remain the defaults.
- No new secret is committed to Git. Credentials belong in the host secret store and use scoped OAuth/API permissions.
- No buying, supplier outreach, paid advertising, affiliate enrollment, payouts, refunds, public publishing or live payment is activated by this orchestration change.
- Program "qualified" is an internal local rule only; it is not external approval.
- Actual outcomes, not forecasts or simulations, train profitability and conversion models.
- No feature is called connected until authenticated data is fetched, validated, stored, and observed again on a subsequent run.

## 11. Remaining engineering work, in dependency order

1. Get CI runner execution working and pass the full root and MIDAS test suites.
2. Add contract tests for the new coordinator and its isolated daily stages.
3. Add a shared event/outbox table with idempotent cross-process consumption; keep business databases separate until migrations and recovery are proven.
4. Add a canonical adapter registry with terms, allowed-use, auth, scopes, rate limits, freshness, health and evidence metadata.
5. Replace placeholder economics with marketplace/category/account-specific fee schedules and real shipping/tax/return assumptions.
6. Implement read-only smoke tests for each configured API, then seller-authorized read/write operations only behind explicit owner approvals.
7. Connect actual order/return/commission reports to one reconciled real ledger; never count the same sale twice across Shopify/Marketplace Connect.
8. Add stale-data, mismatch, fraud, supplier reliability and refund/chargeback circuit breakers.
9. Add dashboard drill-down from company KPI → lane → product → source evidence → supplier → order → actual profit.
10. Only after all gates and CI pass, consider merging the stacked PR chain and deploying.



## 8. Durable Goldloop event outbox (implemented in this change)

`hq/outbox.py` adds a stdlib-only SQLite/WAL event queue shared by the Goldloop process. It provides:

- stable idempotency keys (duplicate publishes return the original event);
- atomic claims with expiring leases, so crashed workers do not permanently strand work;
- acknowledgement only by the worker holding the current lease token;
- bounded exponential retry and a dead-letter state after repeated failures;
- pending / processing / delivered / dead counters for the HQ status document.

`hq/bus.py` now persists MintMogul's verified, non-simulated ledger sale events before attempting phone notification and n8n delivery. Event keys use the MintMogul ledger row ID, preventing repeated HQ cycles from creating duplicate event records. The HQ cycle drains due events and exposes outbox counters in its status output.

**Current coverage is intentionally narrower than the target architecture:** this first implementation durably relays MintMogul real-sale notifications. It does not yet atomically write events inside MintMogul or MIDAS source transactions, and it does not yet publish every retail, Studio, freelance, real-estate, affiliate, order, refund or fulfillment transition. Those require source-database migrations and lane-specific event publishers. The outbox therefore improves delivery durability, but it is not yet a complete transactional outbox across all engines. Delivery is at-least-once: downstream handlers must remain idempotent.

The outbox database defaults to `$MINTMOGUL_DATA/goldloop_outbox.sqlite3` (or `/data/goldloop_outbox.sqlite3`) and can be overridden with `GOLDLOOP_OUTBOX_DB`. On a multi-instance deployment, all workers must share a durable filesystem/database; separate local disks do not form a shared queue.
