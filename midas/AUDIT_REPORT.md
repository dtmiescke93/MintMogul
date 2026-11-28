# MIDAS audit (Nov 27, 2026)

Scope: everything in `midas/` plus the glue that runs it next to MintMogul (`ops/run_all.py`, `Dockerfile`,
`fly.toml`, the CI and deploy workflows). MintMogul has its own report: [../AUDIT_REPORT.md](../AUDIT_REPORT.md).
Methods: a static scan (ruff: errors, bugbear, security, pylint rules), a line-by-line review of security,
money and concurrency code, live runs of both businesses under the supervisor, crash tests, and the full test suite.

## 1. What everything does

**Running it**
| File | Job |
|---|---|
| `run.py` | Starts the engine and the dashboard (`--cycles N` runs headless, `--lab` and `--tune` run the simulator) |
| `../ops/run_all.py` | Runs MintMogul and MIDAS together, restarts either on crash (with backoff) and MIDAS if `/health` stops answering |
| `engine.py` | The autonomous loop, one cycle: hunt → demand mining → launch → organic posting → **real sales sync** → **series flywheel** → market day → Bayesian decisions → budget allocation → risk guard → price tests → creatives → studio → skills → self-evolution → pipeline ranking. Includes a watchdog thread that restarts a dead loop |
| `db.py` | SQLite with WAL and one lock: products, opportunities, ledger (real vs simulated money kept apart), events, settings |
| `config.py` | Defaults, secrets (environment variables first, then `data/secrets.json`), settings groups for the dashboard |
| `server.py` | Dashboard and JSON API (standard library only), `/health`, build-file downloads, a public sign-up endpoint |
| `web/` | The phone-friendly dashboard: Overview, Products, Pipeline, Marketing, Organic, Studio, Creatives, Intelligence, Lab, Agent, System, Settings |

**Finding what to sell**
| File | Job |
|---|---|
| `scanner.py` | Live demand signals → ideas → scores (with learned priors) → compliance checks |
| `demand.py` | Mines what buyers actually type into search boxes (free autocomplete sources) |
| `avenues.py` | Every way to sell with $0 upfront: fees, time to cash, risks |
| `studio/trends.py` | Kids' trends plus the seasonal calendar (this month and next) |
| `brain.py`, `stats.py`, `allocator.py` | Learning: what wins, Bayesian posteriors, Thompson-sampling budgets |
| `board.py` | Independent rule-based reviewer: duplicates, theme cap, price floors, discount cap, KDP weekly quota, first-dollar sprint, your to-do list |
| `guardrails.py` | Protected: blocks brands and characters, unsafe products, and unsafe generated code. The self-evolution system cannot edit it |

**Making the books (`studio/`)**
| File | Job |
|---|---|
| `factory.py` | A whole book end to end: interior PDF, KDP and Lulu covers, free sample, printable, **mockups**, listings, duplicate audit |
| `stories.py`, `characters.py`, `people.py`, `scenes.py`, `dress.py`, `boldeasy.py` | Original story books: cast, beats, scenes, scene-fitting objects, the bold-and-easy style |
| `artgen.py`, `draw.py`, `font.py` | Procedural art, one drawing model with two renderers (PDF + raster), the stroke font |
| `quality.py`, `dedupe.py` | Colorability by age (space count and size) and no repeated pages, in or across books |
| `forge.py` | The pro AI page pipeline: best engine first → clean or trace → 9 checks → automatic repair → AI judge → AI edit → best candidate |
| `trace.py`, `aiart.py` | Color picture → outlines; line-art cleanup; engine adapters |
| **`mockups.py`** (new) | Listing images: the book as a 3D object, a "before → after" colored example, a "Look inside" grid |
| `video.py`, `higgsfield.py` | Ad videos (with locally made music) and the Open Higgsfield integration |
| `multiply.py` | One book → printable, classroom pack, merch, bundle, Pinterest pins |
| `manager.py`, `fulfillment.py` | Builds from the engine or dashboard, your-pictures import, Lulu print orders |

**Selling and learning**
| File | Job |
|---|---|
| `connectors.py` | Shopify, Gumroad, Etsy, Printify, Meta / TikTok / Pinterest ads, Amazon, ClickBank, CJ |
| `organic.py`, `publisher.py`, `seo.py`, `creative.py` | Free marketing, posting where an API exists, listing SEO from real searches, ad copy |
| **`sales_sync.py`** (new) | Real sales from every channel → ledger → learning |
| **`flywheel.py`** (new) | Books that earn real money queue their Vol. 2 |
| **`notify.py`** (new) | Free phone push notifications (ntfy) |
| `agent.py`, `llm.py` | Chat agent with tools on free LLMs first |
| `evolve.py`, `selfheal.py`, `lab.py`, `simulator.py` | Self-evolution with tests and rollback, self-healing, the Monte Carlo lab |

## 2. Flaws found and fixed

| # | Severity | Flaw | Fix |
|---|---|---|---|
| 1 | **Critical (open loop)** | In live mode MIDAS only learned from ad-platform numbers. With the organic, $0-ad plan it would never see a real sale, so Shopify and Gumroad sales and KDP royalties never reached the ledger, the Board's sprint, or the learning | `sales_sync.py`: automatic Shopify and Gumroad sync every cycle (deduplicated by order id); "Record sale" and "Upload KDP report" (.xlsx/.csv) in the dashboard; an agent tool. Sales are matched to their product, booked as real money and counted as orders |
| 2 | High (security) | Commands the agent ran inherited every API key and password, so a prompt-injected command could leak them | Child processes get an environment with all KEY / TOKEN / SECRET / PASSWORD variables removed |
| 3 | High (security) | The dashboard password check had no limit on guesses and wasn't constant-time | `hmac.compare_digest`, plus a 15-minute lockout after 10 wrong tries per IP |
| 4 | High (reliability) | Importing a book of pictures ran inside the web request while holding the engine lock for minutes, freezing the business loop and timing out on phones | Runs as a background job (`/api/jobs`); the dashboard polls it |
| 5 | Medium | Request bodies had no size cap (memory exhaustion) | 120 MB cap (about 60 phone pictures) |
| 6 | Medium | The public sign-up endpoint had no rate limit (spam) | 20 per minute per IP |
| 7 | **Medium (print defect)** | Long captions were measured with a rough width guess and could run past the print-safe margin, where KDP trims | Captions are measured with the real stroke font **and** the PDF font, then shrunk or wrapped to 470 pt |
| 8 | Medium (cost) | Forge made 3 AI candidates per page even when the first was good, using up free daily quotas three times as fast | Stops at the first page scoring ≥ 85 (`FORGE_GOOD_ENOUGH`) |
| 9 | Medium | The supervisor checked the dashboard home page, not real health | New public `/health` (engine thread alive, cycle number); the supervisor uses it |
| 10 | Low | Phone pings could fire from simulation or Lab runs | Only in live mode, never from the Lab |
| 11 | Low | MIDAS data was stored inside the code folder, which a redeploy would wipe | `MIDAS_DATA` → `/data/midas` on the persistent volume |
| 12 | Low | 13 unused imports and 3 dead variables (e.g. ad-music `rng`); Pillow 14 deprecation in the page hash | Removed or fixed |

Reviewed and **not** bugs (scanner false positives): the `v != v` NaN checks, loop variables used inside the same
iteration, the built-in skill library's `exec` (fixed code, not user input), `shell=True` on the agent shell (off by
default, owner opt-in, now secret-free), and the build-file routes (they already block path traversal and use an
allow-list for public files).

## 3. Improvements added

1. **Closed money loop**: real sales from Shopify, Gumroad, KDP reports and manual entries feed the learning (see #1).
2. **Series flywheel**: a book with ≥ $20 of real revenue (`series_trigger_usd`) queues "… Vol. 2" with a high score.
   The sequel still goes through guardrails, the Board and the page audits. One per volume; simulated money never counts.
3. **Listing mockups for every book**: the 3D book with a "30 Pages • Ages 3-7" badge, a "Before → After" colored
   example made from a real page, and a "Look inside" grid. All 2000 × 2000 px, built only from the book's own pages.
4. **Phone push notifications (free, ntfy)**: a real sale, a book ready, a task for you. Max 30 per hour; live mode only.
5. **Dashboard cards**: "Money in" (record a sale, upload a KDP report) and "Turn your pictures into a book" (choose
   from your phone's photos, with live progress).
6. **Settings groups** for picture engines and notifications, so keys can be entered in the dashboard too.
7. **The best free picture engines, quality first**: Vercel (Nano Banana on free credit), Cloudflare (FLUX.2,
   including edits), Together, Pollinations, Hugging Face. Paid engines only from real revenue.

## 4. The brainstorm: every idea considered, and its status

**Making books people buy**
- ✅ Mockups, colored example, look-inside grid · ✅ Series flywheel · ✅ Bonus pages (color test, draw yourself, certificate) · ✅ Seasonal calendar
- ⏳ Name personalization ("Emma's Unicorn Book"): needs a print-on-demand flow per order (Lulu API exists → next)
- ⏳ Bilingual editions (English/Spanish captions) for a second market from the same art
- ⏳ Activity mix inside story books (a maze or spot-the-difference every 5 pages), which top sellers use
- ⏳ Large-print "big & easy" editions for seniors and dementia care (a separate, underserved market)
- ⏳ Classroom licences and teacher bundles on TPT (the multiplier already makes packs)

**Selling more**
- ✅ SEO from real searches · ✅ Multiplier (printables, merch, pins) · ✅ Free sample as a lead magnet
- ⏳ A/B test covers on Etsy (swap the main image weekly and keep the winner, using real sales from `sales_sync`)
- ⏳ Email follow-up to sample downloaders ("the full book is $X"); sign-up collection already exists
- ⏳ Amazon A+ content images made from the mockups (manual upload, so a task for you)
- ⏳ Price ladder: digital $3.99 → paperback $7.99 → 3-book bundle $17.99

**Running itself**
- ✅ Supervisor, health checks, crash restarts · ✅ Phone notifications · ✅ Background jobs
- ⏳ Nightly database backup to a second place (GitHub release or Cloudflare R2's free tier)
- ⏳ Weekly owner digest: real revenue, best book, what MIDAS will do next week

**Quality**
- ✅ Forge audits, repair, AI judge, AI edit · ✅ Duplicate guard across the catalog · ✅ Print-safe captions
- ⏳ Preflight for KDP's own checks (bleed, minimum line width at the printed size, text in the safe zone) on every PDF
- ⏳ Reading-level check for captions by age

## 5. Still not automatic (honest limits)

- **KDP has no upload API.** Uploads stay a task for you (with a phone notification); royalties come back through the report upload.
- **Etsy needs an approved app key**, and Pinterest and TikTok posting need approved apps, before MIDAS can post there by itself.
- **Not tested against the live services.** The picture engines, ntfy, Shopify and Gumroad couldn't be called from the audit
  machine (no internet access). Every call is wrapped so a failure only skips that step, and the tests cover the logic with recorded responses.
- **Memory on Fly.** The machine has 512 MB for both businesses. If Fly's logs show it running out, move to 1 GB.

## 6. Verification

- The static scan is clean of real errors (`ruff --select F`); the remaining scanner warnings are the reviewed false positives above.
- New tests: closed-loop sales, report import and dedupe, sequels; the dashboard lockout and limits; mockups and caption safety.
  These are in addition to the existing suite (Forge, tracer, Board, sprint, agent rules, books, duplicates).
- Both businesses ran together under the supervisor. MIDAS was killed on purpose and was back up about 15 seconds later.
