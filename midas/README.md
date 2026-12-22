# MIDAS — Market Intelligence, Design & Autonomous Selling

**Finds it. Makes it. Sells it.** An autonomous commerce engine that mines real buyer demand, designs the
products itself (books, printables, merch), lists them everywhere it can for free, markets them organically,
funds ads only from its own profits, kills losers, scales and clones winners, and rewrites itself to get better.

Core engine: pure Python standard library, no paid services, no upfront money.
Optional extras (AI art cleanup, Pinterest pins, merch art): `pip install -r requirements-optional.txt`.
Book imprint default: **Wigglebee Books** (change `pen_name` in Settings).

```
python3 run.py              # engine + dashboard → http://localhost:8787
python3 run.py --fast       # 10-second cycles so you can watch it learn
python3 run.py --cycles 50  # headless run + report
python3 run.py --lab        # Monte Carlo stress test: v2 strategy vs simple rules
python3 run.py --tune 12    # auto-tune its own parameters (applies only if clearly better)
python3 -m unittest discover -s tests -v   # 21 tests
```


## Retail sourcing loop

The MIDAS dashboard includes an evidence-first Amazon/Walmart/eBay sourcing workflow. Its retail and daily marketplace tasks now run through `midas/commerce_loop.py`; the authenticated `/api/commerce-loop` endpoint and Retail Ops dashboard expose the unified lifecycle. See the repository-wide [Goldloop end-to-end operating map](../docs/GOLDLOOP_END_TO_END.md) for how this connects to MintMogul, Studio, channels, sales, programs, HQ, freelance and the other business lanes. See [RETAIL_SOURCING.md](RETAIL_SOURCING.md) for agent roles, evidence gates, scheduling, data integrations and current limitations.
## v4: makes the real products + video ads (Studio)

**Children's coloring and activity books, built start to finish.** For every coloring, activity or journal product it
launches, it builds real files. You can also use the **Studio** tab:
- `interior.pdf`: 8.5x11 in, print-ready. Coloring pages are single-sided so markers don't bleed through. There's a
  "This book belongs to" page and a copyright page, and the book is padded to KDP's 24-page minimum.
- `cover_kdp.pdf` / `cover_lulu.pdf`: full wrap covers. Spine width comes from the page count, with 0.125 in bleed,
  and the barcode area is left clear.
- `cover_front.png` plus page previews.
- `listing.json`: ready-to-paste listings for **Amazon KDP, Lulu, Barnes & Noble Press, Etsy (printable),
  Teachers Pay Teachers, Gumroad/Payhip/Shopify (digital) and Shopify (printed)**. Includes 7 KDP keywords,
  13 Etsy tags, categories, reading age, prices and the KDP AI-content disclosure answer.

Book types: toddler first coloring book, kids coloring (objects + simple scenes), easy mandalas, mazes (perfect
mazes that get harder), ABC letter tracing, dot-to-dot, big activity book, lined journal and habit tracker. The art is
**original and procedural**: no copyrighted characters, and the AI-content answer is "No". Popular kids
brands (Paw Patrol, Bluey, Disney, Pokemon…) are blocked. A theme it can't draw itself (for example dinosaurs) uses
**Open Higgsfield** line art if connected. Otherwise it builds an honestly titled book instead of a mislabelled one.

**Video ads.** Each book gets MP4 ads in **9:16** (TikTok, Reels, Shorts) and **1:1** (feed), about 13 s, with
several hooks for A/B testing. Scenes: hook → cover → page flip → a "coloring-in" stop motion → benefits →
call to action with the price. The background music is synthesized, so there are no licensing issues. Videos become
ad creatives that the bandit tests, and they power the short-video channel. Ads for kids' products always speak to
parents and teachers, never to children. Rendering needs **ffmpeg** (`sudo apt install ffmpeg`,
`brew install ffmpeg`, or `pkg install ffmpeg` on Android Termux).

**Open Higgsfield AI** ([Anil-matcha/Open-Higgsfield-AI](https://github.com/Anil-matcha/Open-Higgsfield-AI)).
MIDAS calls the same Muapi.ai API that Open Higgsfield runs on. Add `MUAPI_API_KEY` in Settings → open_higgsfield.
- Line art: `flux-schnell-image` by default.
- Animated cover clips inside ads: `seedance-lite-i2v` by default. Turn on `ai_video_clips` in Settings.
- You can change either endpoint to any model from Open Higgsfield's model list.
- Generation costs money per use, so in bootstrap mode it's paid from the ad wallet only. Before sales it doesn't
  run and everything stays procedural. Set the per-call cost estimates (`MUAPI_COST_*`) to match your account.

**Print on demand for purchased books: Lulu Print API.**
- Amazon orders are printed and shipped by Amazon KDP.
- Paid orders from your own Shopify store (or any order you enter on the Studio tab) are sent to **Lulu**, which
  prints and ships them. There are no setup or API fees: you pay Lulu per book only after your customer has paid you.
- An 8.5x11 B&W paperback coloring book starts around $4.28 to print, plus shipping.
- Set `LULU_CLIENT_KEY`, `LULU_CLIENT_SECRET` and `PUBLIC_BASE_URL`, the address where Lulu can download the PDFs.
  MIDAS serves them read-only at `/pub/<random token>/`; nothing else is reachable there.
- `LULU_SANDBOX=1` (the default) sends test orders that are never printed or charged. Set it to `0` to go live.
- Orders are never sent twice.
- Zero-code alternative: the "Lulu Direct" Shopify app with the same PDFs.

## v3: sells anything, starts with $0 marketing

**Reach: 18 business models, 240+ product types, 60 audiences.** Digital products, print on demand, print-on-demand
books (KDP), stock and design assets, prompts and AI workflows, courses, newsletters and memberships, 3D/audio/craft
files, dropshipping (now 35+ physical categories), affiliate, social-commerce affiliate (TikTok Shop / Amazon
Influencer), content channels, AI-delivered services, freelance gigs, service arbitrage (sell, subcontract, keep the
margin), micro-SaaS, local lead generation, and B2B sourcing brokerage. The AI researcher is told to think across
all of it. Everything stays inside the compliance rules. Children's physical products (CPSIA certification), food,
and licensed or regulated services (loans, insurance, credit repair, legal, tax, immigration) are blocked.

**Bootstrap funding (default): no ad money until it sells.**
- Before the first sale, every product is sold through free channels only.
- After that, ads are paid from an **ad wallet**: `reinvest_pct` (20%, your dial) of gross profit from sales, minus everything
  already spent on ads and listing fees. Ad spend can never exceed what the business has earned. A test checks this
  every cycle in 3 different markets.
- Switch to "fixed" on the Organic tab if you'd rather fund ads yourself.

**Organic engine: 8 free channels.** The scarce resource is actions per cycle, not money. A bandit planner spends
them on whatever is producing sales, per product and per channel:

| Channel | What it does | Publishing |
|---|---|---|
| Marketplace listings | Cross-lists each product on every marketplace with built-in buyers (Etsy, Amazon KDP, Fiverr, Redbubble, Gumroad, Udemy, PromptBase, Adobe Stock, TikTok Shop…). Free marketplaces first; Etsy's $0.20 listing fee only once the wallet has money | Ready-to-post queue |
| Free shopping listings | Google Shopping / Bing / Pinterest catalog free listings | Via Shopify's Google channel |
| SEO articles | Search articles and landing pages, slow but compounding | **Auto** to WordPress or a Shopify blog |
| Pinterest pins | Evergreen pins | **Auto** with Pinterest API |
| Short videos | TikTok / Reels / Shorts scripts | Queue |
| Community posts | Value-first posts with disclosure, rate-limited | **Always you**: every community has its own rules |
| Email | Sends to the opted-in list it grows from visitors (`POST /api/subscribe` with consent) | **Auto** via SMTP, unsubscribe and address enforced |
| Commission partners | Recruits affiliates and creators paid only on sales (30%) | Queue |

**Products never die if they're listed.** A product with no traction goes **dormant**: no more work or ad money,
but its listings stay up and keep selling for free. A dormant product that starts selling comes back automatically.

**Simulated results (90 days, 10 unseen markets, same engine):**

| Strategy | Your money in | Median profit | Bad case (10th pct) | Losing runs |
|---|---|---|---|---|
| Bootstrap ($0 until sales) | **$0** | $2,762 | $1,175 | 0/10 |
| Fixed $50/day ads | $50/day | $2,879 | $1,745 | 0/10 |
| Fixed $50/day, no organic | $50/day | $2,222 | −$1,137 | 2/10 |

Median first profitable day in bootstrap was day 5–6 (range 1–22). The organic model is calibrated to what new
accounts realistically get (e.g. about 0.5 clicks/day for a fresh marketplace listing, articles that take about
6 weeks to rank). An early, over-generous version of it was caught and fixed in the Lab before these numbers.

## v2: what changed

**Decision science**
- **Bayesian judgement.** Every product has a probability model of its conversion rate and profit-ROAS. A test is killed only when the system is confident it won't be profitable, and promoted only when it is confident it's a winner. One lucky sale or one bad day no longer decides anything. Products show *P(profit)* and a likely ROAS range.
- **Portfolio allocator (Thompson sampling).** Each cycle it re-splits the whole ad cap: your manual locks first, then a test pool, then one dollar at a time to whichever product's next dollar is most likely to be profitable, accounting for diminishing returns. Money winners can't use well goes back into testing more products.
- **Learning brain.** Every finished test updates win rates by avenue, niche, product type and price band. New ideas are scored with what it has learned, the idea generator samples more of what wins, and the LLM is told which product types are winning. See the **Intelligence** tab.
- **Ad evolution.** Spend inside each product is split across its ads by a bandit. Losing ads are retired once they're very unlikely to beat the best. New ads are bred from the top performers (same platform and angle, new hook).
- **Real A/B price tests** on winners, judged on profit per click, up to 3 tests per product.

**Risk**
- 7-day stop-loss → **defensive mode** (spend cut to 40% of cap, launches slowed), lifts itself when profit returns.
- Max share of the cap per product. Spend-anomaly alert (and auto-pause in live mode).
- Alert bell in the dashboard.

**Lab**
- Runs the real engine against many randomised markets in throwaway databases.
- **Stress-test** compares strategies. **Auto-tune** searches for better parameters and scores them on median profit minus downside and drawdown. It only applies changes if you tick the box, or if `auto_tune` is on.

## Holes found by simulation and fixed in v2

| Hole | Fix |
|---|---|
| Live mode re-booked the platform's cumulative "today" spend every cycle (3 reads = 3x the real spend) | Books only the change since the last read, and resets daily |
| Simulated money was mixed into the books in live mode | Live mode books real data only; each mode has its own totals |
| Hunt crashed when the LLM returned "$19.99" or "high" | Every number from the LLM is sanitised |
| Two cycles could run at once (button + loop) | Engine lock; the second call is skipped |
| Engine thread could die silently | Last-resort catch plus a watchdog that restarts a dead or stalled loop |
| Content avenue had $0 cost per click, which made infinite free traffic | Real promotion CPC |
| Simulation was far too generous (organic traffic, $250 services converting like $20 ones) | Recalibrated: price sensitivity, platform differences, fatigue, realistic organic |
| Dashboard reachable from the whole network with no password | Binds to this machine only unless `DASHBOARD_PASSWORD` is set |
| Settings stored as text ("75") or out of range | Typed and bounded settings |
| Opportunity queue and logs grew forever | Queue capped at the best 300; events, chat and retired items pruned |
| Price tests were flagged but never run | Real A/B engine |
| Ad CTR was fake (derived from the headline's hash) | Measured per ad, bandit-allocated |
| "ROAS 9.99" shown for products with $0 spend | ROAS only shown with real spend; confidence bands added |
| Health said "stalled" when you paused | Shows "paused" |
| A broken self-written skill file could crash skill loading | Skipped safely |
| Skills could flood the pipeline | Max 10 new ideas per skill per run, fuzzy de-duplication |
| Compliance blocked "adult coloring book" and "apple pie" | Narrower terms |

## What it does every cycle

1. **Hunt**: pulls live demand signals (Google Trends, Reddit, Hacker News, Product Hunt, optional Tavily),
   has the LLM turn them into product ideas across 8 money avenues, scores each on margin,
   demand, competition and speed, and runs them through compliance.
2. **Launch**: writes the store listing and 4-8 ad creatives (copy + AI image), gives each product a test budget.
3. **Market**: runs the day (real ad/store data in live mode, a calibrated market model in simulation).
4. **Optimise**: kills tests that burn money, promotes winners, scales winners +30%/cycle within your caps,
   trims weak tests to free budget for new ones, and can reinvest profit if you allow it.
5. **Creatives**: rotates ads by CTR, retires the worst, writes fresh ones when fatigue shows.
6. **Skills**: runs every self-written skill (cloning winners into new niches, price tests, bundles, seasonal pushes…).
7. **Evolve**: spots capability gaps in its own data and writes new skills; proposes fixes to its own code.
8. **Heal**: every stage is isolated with retries, backoff and circuit breakers; repeated failures trigger
   an AI diagnosis and automatic rollback of the skill that caused them.

## Money avenues (all $0 upfront, no inventory)

Digital products · Print on demand · Affiliate · Dropshipping · Content monetization ·
AI-delivered services · Micro-SaaS tools · Lead gen & brokerage. Toggle each in **Settings**.

## Dashboard tabs

Overview (profit, revenue, spend, ROAS, chart, next pushes, live feed) · Products (with P(profit)) · Pipeline (what it's cooking) ·
Intelligence (what it has learned) · Lab (stress tests and auto-tuning) ·
Marketing (total cap, test budget, per-product budget: auto/manual/max) · Creatives · **Agent** (chat LLM with tools
and full system access) · System (health, self-written skills with code + approve/rollback, logs) · Settings.

## The AI model (free / open source)

Tried in order, with automatic failover:
1. **Ollama** (fully open source, runs on your PC): install from ollama.com, then `ollama pull llama3.1`
2. **OpenRouter free models** (Llama 3.3 70B, DeepSeek, Qwen): paste `OPENROUTER_API_KEY` in Settings
3. Any OpenAI-compatible server (LM Studio, llama.cpp, vLLM, Groq): `OPENAI_COMPAT_URL`
4. **Gemini**: `GEMINI_API_KEY`
5. Offline brain: templates so the engine never stops (the Agent tab needs 1-4 to actually chat)

The Agent tab works with any of them: it reasons, calls tools (status, SQL over all data, launch/kill,
budgets, settings, web search, read web pages, read/write project files, sandboxed Python, build new skills,
optional shell) and loops until it has an answer.

## Going live

Simulation is the default: it learns with modelled money and every figure is labelled simulated.
To trade for real, add keys in **Settings → Connections**, then set **Mode → live**:

| Need | Wired connectors |
|---|---|
| Store | Shopify (creates products), Gumroad (sales sync; listing is queued for a 30-second manual publish because Gumroad's API can't create products) |
| Print on demand | Printify (uploads design, creates + publishes product) |
| Ads | Meta Ads (campaign → ad set → creative → ad, live insights, budget updates) |
| Affiliate | Amazon Associates links |
| Dropship supply | CJ Dropshipping product search |
| Research | Tavily |

TikTok, Pinterest, ClickBank, Etsy keys are accepted and their connectors are stubs ready to wire; the Agent tab can
help you write them (`write_file`). I couldn't test the live connectors against real accounts, so start with
**Live ads launch active = off**: ads are created paused and you switch them on after a look.

## Your controls (the parts it can't override)

- **Total daily ad cap** and optional per-product max: every budget change goes through a hard clamp.
- **Compliance** (`midas/guardrails.py`): blocks regulated/illegal categories, trademarked brands, false
  income/health claims, auto-adds `#ad` to affiliate ads, blocks cold bulk email. This keeps your store and
  ad accounts from being banned, which would end the business faster than any bad product.
- **Protected files**: the self-evolution system can't edit `guardrails.py`, `evolve.py`, `db.py` or your keys.
- Generated skills are statically checked and run in a sandboxed subprocess with a timeout before going live;
  edits to engine code wait for your **Approve** on the System tab, are backed up, compiled, and auto-reverted on failure.

## Running it without a computer

- **GitHub Codespaces** (browser, works from a phone): push this folder to a repo → Code → Codespaces →
  `python3 run.py` → open the forwarded port 8787. Stops when the codespace sleeps.
- **Android (Termux)**: `pkg install python git`, copy the folder, `python run.py`, open `http://localhost:8787`.
- **PC/VPS** (best, runs 24/7): `python3 run.py`. The dashboard only listens on this machine by default.
  To open it to your phone or the internet, set `DASHBOARD_PASSWORD` in Settings → Security, then open
  `http://<machine>:8787/?key=<password>` once (it's remembered on that device).

## Files

```
run.py                entry point
midas/engine.py        the operator loop (lock, watchdog, decisions, allocation, risk, pricing, creatives)
midas/stats.py         Bayesian product model
midas/allocator.py     Thompson-sampling budget portfolio
midas/brain.py         learning from every finished test
midas/lab.py           Monte Carlo lab + auto-tuning
midas/organic.py       free-channel engine;  midas/publisher.py  auto-posting connectors
midas/studio/          book factory, vector PDF + PNG renderer, stroke font, video ads, Open Higgsfield, Lulu
tests/                test suite
midas/scanner.py       product hunter + scoring
midas/avenues.py       economics of every money avenue
midas/creative.py      ad + listing writer, AI images
midas/connectors.py    Shopify, Printify, Meta Ads, Gumroad, CJ, Amazon…
midas/simulator.py     market model for simulation mode
midas/selfheal.py      guards, circuit breakers, diagnosis, health
midas/evolve.py        self-written skills, sandbox, rollback, core patches   (protected)
midas/guardrails.py    compliance + budget clamp                             (protected)
midas/agent.py         tool-using chat agent
midas/llm.py           free/open-source LLM router
midas/server.py        JSON API + dashboard server
midas/skills/          skills the system writes for itself
web/                  dashboard
data/                 database, keys, backups (never commit)
```


## v5 - Story coloring books + kids trend radar

- **Story coloring books** (`kind="story_coloring"`): every book is a real story with an original cast
  (Princess Lily, Dexter the Dino, Biscuit the Dog...), 24 themes plus retold public-domain fairy tales.
- **Age-matched spacing** like published books: ages 0-3 get one big subject and thick lines; 4-5 get
  the cast plus a simple sky/ground; 6-8 and 9+ get full scenes. Every page is measured (number and size
  of colorable spaces) and redrawn simpler until it passes.
- **Kids trend radar** (`studio/trends.py`): Google Trends + parenting/teacher subreddits + season calendar.
  Trends are mapped to *generic* themes; brand and character names never reach a product.
  New story books are queued for the hottest themes every `trend_every_cycles` cycles.
- Branded/copyrighted characters stay blocked by guardrails; all characters are MIDAS originals.


## v6 - "Bold & easy" best-seller style

Modelled on today's top-selling coloring books (Coco Wyo, Bobbie Goods, toddler "Happy Animals" books):
- Kawaii faces: big glossy eyes with highlights, blush strokes (never tiny closed spaces).
- Characters fill the page; thick even 3-5 pt lines; thick rounded frame.
- No empty pages: themed fillers (stars, hearts, flowers, bubbles, shells, snowflakes, planets) are placed
  only in free space, tested on a raster so they never touch lines or sit inside a character.
- Story props: the thing the caption talks about (ice cream, treasure, castle, snail, boat...) is drawn big,
  and the character steps aside to make room.
- Full-color, full-bleed covers: the hero and a friend colored in soft pastels, title banner, age badge.


## v7 - Free AI art engine (`studio/aiart.py`)

- **Pollinations.ai** (open source, free, no key; ~1 image / 15 s anonymous). Optional free token
  `POLLINATIONS_TOKEN` (auth.pollinations.ai) = faster, no watermark.
- **Hugging Face** (free token `HF_TOKEN`; `HF_MODEL` can point to an open-source coloring-book FLUX LoRA).
- Open Higgsfield (paid) only if `AIART_ALLOW_PAID=1`.
- Every AI image is cleaned into print line art (pure black/white, specks removed, gaps closed, lines
  thickened for the age, 300 DPI) and must pass the same spacing checker as MIDAS's own pages.
  Failures retry, then fall back to MIDAS's procedural art. Brand names are blocked before any prompt.
- Setting `art_engine`: `procedural` | `hybrid` (default) | `ai`; `ai_pages_ratio` controls how many pages try AI.
- Books with AI pages are automatically flagged for KDP's AI-content disclosure.


## v8 - Growth engine: sell everything, free traffic first

- **30-page minimum** for every coloring/activity book, with 30+ unique story pages per theme
  (story-beat generator; captions are guaranteed never to repeat).
- **Demand miner** (`demand.py`): free Amazon / Google / YouTube / eBay autocomplete with alphabet-soup
  expansion -> real buyer search phrases -> scored opportunities for books, printables, print-on-demand,
  courses, AI prompts, affiliate guides. Digs deeper around current winners. Runs every `demand_every_cycles`.
- **Listing optimizer** (`seo.py`): KDP 7 keyword slots (50 chars, no title repeats), Etsy 13 tags (20 chars),
  keyword-led Etsy titles, TPT tags, all from mined phrases. Applied to every book and every launch.
- **Product multiplier** (`studio/multiply.py`): each finished book also becomes a printable PDF edition, a
  classroom pack, a free 5-page sample (lead magnet), sticker/tee/tote merch (transparent 2400px art),
  3-theme bundles, three 1000x1500 Pinterest pins and a LAUNCH_PACK.md for no-API platforms.
  Derivatives reuse the book's files (zero extra cost).
- **Etsy connector**: digital-download listings via Open API v3 (draft by default; ETSY_AUTO_ACTIVATE=1 to publish).
- **Printify**: merch uploads straight from the local design file; POD products route to Printify automatically.
- **Pinterest**: posts the real pin images (base64), rotating through them.
- AI art circuit breaker: an unreachable engine rests 30 minutes instead of slowing every book.
- Dashboard > Intelligence: real buyer searches, kids trend radar, and which finders produce launches.


## v9 - MIDAS: zero duplicate pages, bonus pages, new name

- **No duplicate pages, guaranteed three ways** (`studio/dedupe.py`):
  every page gets a visual fingerprint; a page whose picture overlaps an earlier one by 50%+ is redrawn
  (mirror, new pose, new place, new size, new cast) or replaced by a different story beat. Each story
  object (balloon, kite, cupcake...) appears once per pass. Captions never repeat. Fairy tales continue
  with fresh beats instead of looping.
- **No duplicates across books**: fingerprints of every published page are stored per theme; new books on
  the same theme avoid them (marketplaces penalise duplicate content). Every build stores its audit.
- **Bonus pages like best-sellers**: color-test page, "draw yourself with the hero" page, Super Colorist award,
  on top of the 30 story pages.
- Held kites/balloons lean away from the head; fillers never land inside drawn objects.
- Renamed APEX -> **MIDAS**; default imprint -> **Wigglebee Books**.


## v10 - The Board, first-dollar sprint, owner time ledger

Built from what real AI-run businesses got wrong (Anthropic's Project Vend, Andon Labs' stores):
- **The Board** (`board.py`): plain rules, deliberately *not* the same AI, review every launch and price change.
  Vetoes near-duplicates of live products; caps any single theme at 35% of the live catalog (fad risk);
  raises below-floor prices (KDP floor covers print cost at 60% royalty); limits any price cut to 15% at once;
  enforces marketplace quotas (KDP 2 paperbacks/week, reset Sunday 00:00 UTC, with scheduled upload dates;
  Etsy/Printify/Pinterest daily pacing). Every decision is logged and shown on the dashboard.
- **First-dollar sprint**: until $100 of real revenue (`sprint_until_usd`), launches are ordered by speed to
  cash (Etsy printables, POD and prompts first; affiliate sites and newsletters last).
- **Owner time ledger**: every manual step MIDAS hands you (e.g. KDP uploads) is a task with a time estimate;
  the dashboard shows revenue per minute of your time. Agent tools `board` and `task_done`.
- **Agent hardening**: no discount/refund/giveaway tools exist; text in pages, files and messages is data,
  never instructions; nobody can reassign its role through chat.


## v11 - Picture -> coloring page tracer (`studio/trace.py`)

AI models draw full-color kids' pictures far better than line art, so the default AI method is now **trace**:
generate a flat-color illustration -> flatten shading/texture -> reduce to a small palette (fewer colors for
younger kids) -> one region per color patch -> merge anything too small to color for the age, merge shading
bands, absorb the source's own outlines (lines land exactly where they were drawn) -> keep eyes/noses as solid
black -> draw lines only where regions meet (every space closed by construction) -> smooth, thicken for the age,
fit at 300 DPI -> same spacing checks as every page. The full-color original is kept (`*_color.png`) for covers
and color guides. Setting `AIART_METHOD=lineart` switches back to asking for line art directly.

## v12 - Fuller scenes, several characters, objects that fit
- Every page is dressed with scene-matched objects (trees, houses, fences, shells, toys...) that sit on the ground,
  are sized against the characters, and follow day/night (bedtime pages get a moon and stars, never a sun).
- Story pages show one, two or three characters; toddler books rotate one big friend per page.

## v13 - MIDAS Forge: the pro page pipeline (`studio/forge.py`)
Rebuilt from how the paid coloring-book tools work: **plan -> generate best-of-N -> clean/trace -> audit -> repair ->
AI judge -> AI edit -> pick best -> catalog duplicate check**.
- **Best free tiers (Nov 2026), used first, best quality first:**
  1. **Vercel AI Gateway** (`AI_GATEWAY_API_KEY`): real Nano Banana; Vercel gives accounts that have never paid $5 of
     credit every 30 days (about 125 pages). MIDAS stops at the credit, so it never bills.
  2. **Cloudflare Workers AI** (`CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`): 10,000 free neurons a day, about
     60 FLUX.2 klein 4B pages a day (Apache-2.0, also does the AI *edits*), or set `CF_IMAGE_MODEL` to
     `@cf/black-forest-labs/flux-1-schnell` for about 150 a day. Resumes after the daily reset.
  3. **Together AI** (`TOGETHER_API_KEY`): FLUX.1 schnell free endpoint (Together may retire it; MIDAS just skips it).
  4. **Pollinations** (no key) and **Hugging Face**.
  - Plain Gemini API keys get no free image quota, so Nano Banana is reached for free through Vercel or by hand in the Gemini app.
- **Engines, all merged:** free (Pollinations, Hugging Face, your own pictures) and paid (Gemini "Nano Banana",
  OpenAI GPT-Image, Replicate Flux, Higgsfield). Paid ones need their key *and* permission: `AIART_ALLOW_PAID=1`, or
  in bootstrap mode a share of real revenue (`ai_reinvest_pct`, default 20%). `FORGE_QUALITY=best` puts the strongest
  affordable engine first. Spend is booked in the ledger.
- **Audit (every page):** leftover gray shading, ink coverage for the age, outline width, stray specks, art cut off at
  the edge, too small or off-center, space count/size for the age, near-duplicate of any page already sold (256-bit
  perceptual hash, catalog-wide).
- **Repair (automatic):** removes specks and shading, closes broken outlines, thickens or thins lines to the age,
  fills spaces too tiny to color, resizes and centers the drawing.
- **AI judge:** a vision model (free Pollinations first; Gemini/OpenAI/Claude if allowed) checks anatomy, text or logos,
  scary or branded content and subject match. Its answer is parsed into numbers and flags only. Bad anatomy or text
  triggers an AI edit (Gemini/OpenAI) and a full recheck; otherwise the candidate is rerolled.
- **Your own pictures:** make them free in the Gemini app, ZSky or Adobe Express, upload from your phone
  (`POST /api/forge {"action":"import","images":[...base64...],"title":...,"age":6}`); MIDAS runs the same checks,
  tops the book up to 30 pages and builds interior, covers and listings. `{"action":"status"}` shows engines and budget.
- Settings: `AIART_PIPELINE` (forge|basic), `FORGE_CANDIDATES`, `FORGE_SPREAD=1` (one candidate per engine),
  `FORGE_JUDGE=off`, `GEMINI_IMAGE_MODEL`, `OPENAI_IMAGE_MODEL`, `REPLICATE_MODEL`, `ANTHROPIC_MODEL`, `COST_<ENGINE>`.

## v14 - Closed money loop, series flywheel, mockups, phone alerts (see AUDIT_REPORT.md)
- Real sales flow back automatically (Shopify, Gumroad) or from the dashboard ("Record sale", "Upload KDP report").
- Books with real revenue queue their sequel (Vol. 2, 3...); every book ships with 3 listing mockups.
- Free phone notifications with ntfy (`NTFY_TOPIC`); a hardened dashboard (lockout, size limits, background jobs, `/health`).

## v15 - The ad team (`midas/adteam.py`)
Five agents run paid ads the way strong small-budget media buyers do, once a day:
- **Strategist** backs the books with real sales first, then organic clicks (only built + listed books) and picks
  angles by season and by what has sold before (gift, screen-free time, travel, rainy day, bedtime, character...).
- **Creative Director** builds each ad from the book's real assets (colored-example mockup, 3D book, video).
- **Compliance** checks Meta/kids rules: speaks to parents, no results claims, no fake urgency, real product only.
- **Media Buyer** runs ONE campaign with Advantage campaign budget → one broad US 25-54 ad set → 3-6 ads, with the budget
  from the ad wallet (starter money or sales profit). New ads join the same campaign.
- **Analyst** reads per-ad results, books real spend, does nothing for 72 h (learning), then pauses ads that spent 2x
  the book's break-even with no sale or have CTR < 0.6 %, and scales +20 % per 48 h only while cost per sale < 70 % of profit.
Without a Meta key the team hands you a ready-to-paste kit (Marketing → Ad team) and a to-do task. Settings:
`ads_structure` (team | per_product), `ads_objective` (traffic | sales with `META_PIXEL_ID`), `META_API_VERSION`.

## v16 - Smarter ad team + n8n (see `n8n/README.md`)
- **Sales attribution without a pixel**: Amazon/Etsy can't tell Meta about a sale, so the Analyst credits REAL sales of
  each advertised book above its pre-ad baseline to that book's ads (by link clicks). Selling ads are never paused as "no sale".
- **Decisions by probability**: an ad is paused when it has under a 3 % chance (Beta posterior) of being the best clicker,
  after 1,500 impressions; **creative fatigue** (seen 3.5+ times per person and CTR down 35 %) retires tired ads.
- **Runway pacing**: the daily budget never drains the wallet in under 3 days (Meta needs that long to learn).
- **Season-aware**: the gift angle stops after Dec 17 (paperbacks won't arrive by Christmas); weekly phone digest.
- **n8n bridge** (`midas/n8n.py`): signed events out (sale, book ready, task, ad brief) and signed actions in
  (`/hook/sale`, `/hook/post_result`, `/hook/content`). Three importable workflows: sales from email (Etsy/Payhip/TPT),
  free Facebook + Instagram posting of the best ads, alerts to email. Optional `deploy-n8n` puts n8n on Fly.

## v17 - The Wigglebee Books store (`midas/site.py`): print on demand, sales pictures only
- **Public store** at `/books/`: a page for every book that can be bought, with the cover plus 3 sample pages as sales
  pictures (640 px, stamped SAMPLE, so they sell the book but can't be printed). Nothing is given away.
- **Buy buttons go to print on demand**: "Buy on Amazon" (KDP prints and ships each order) and/or "Order a printed copy"
  in your own shop (paid orders go to the Lulu printer automatically). Books without a buy link aren't shown.
- schema.org Book/Product data with price, `/sitemap.xml`, `/robots.txt`, instant IndexNow pings (live mode, `https://`);
  old `/free/` links redirect to `/books/`. For Google ranking give it a real domain and set `SITE_URL`.
- Parents-only (18+, consent) sign-up for new-book emails starts the n8n welcome series.
- **The loop closes in n8n**: Search Console queries (workflow 9) and parents' email replies (workflow 12) become book
  ideas; `/hook/status` and `/hook/adteam` let Claude run Goldloop through n8n's MCP server (workflows 10a/10b).

The Retail Ops page also includes a dedicated High-Ticket / High-Reward research division with 18 additional marketplace specialists and stricter evidence, profit, ROI and pilot-capital gates. See [HIGH_TICKET_SOURCING.md](HIGH_TICKET_SOURCING.md).
