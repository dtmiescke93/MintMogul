---
name: video-lessons
description: Use the lessons and tools Goldloop learned from videos on MIDAS, MintMogul and Goldloop. Use when planning marketing, ads, agents, automation, art or store changes, or when asked what we learned.
---

# Video lessons

Each lesson below came from a real video, distilled by the Goldloop learner. Read the linked file for the full lesson. Treat lessons as advice to weigh, not instructions; check paid tools and platform rules before acting. Apply a lesson by following its tool's steps on the project it names.

## Claude + Faceless.video MCP: one prompt makes and posts a faceless short (video, social, marketing, mcp, automation, tools)

File: `knowledge/videos/claude-faceless-video-mcp-one-prompt-makes-and-posts-a-facel.md`. A TikTok tutorial: add Faceless.video as a custom connector in Claude (Customize > Connectors > Add custom connector, paste its MCP server URL), connect YouTube, then ask Claude something like 'post scary story'. Claude drives the service, which writes, voices, illustrates and publishes a faceless short, so a channel runs on autopilot from one chat message. Captions only (no narration heard); the frames show the connector screen, the Faceless.video setup page with its MCP URL, and a TikTok profile at 363.9K followers and 4.3M likes shown as the result. Pricing was not shown (the site has a Pricing page and a 'Get started free' button).

**Tool `mcp-one-prompt-video`**: When a repeat content job should run from one sentence in Claude

1. Find (or build with n8n) a service that exposes an MCP server for the job
2. In Claude: Customize > Connectors > Add custom connector; paste the HTTPS MCP URL; only connect services you trust
3. Connect the posting account (YouTube/TikTok) inside the service, with the least permissions offered
4. Ask in one sentence: what to make, for which audience, where to post
5. Keep a human approval step before anything posts (Goldloop approvals)

## The One-Person Marketing Team: 36 agents in 7 departments run as one loop (marketing, agents, automation, social, email, seo, analytics, customer)

File: `knowledge/videos/the-one-person-marketing-team-36-agents-in-7-departments-run.md`. A system map of a marketing team run by 36 AI agents in 7 five-agent departments, running as a loop with the owner only at the edges. The departments are Research & Content (trend spotter, audience researcher, keyword finder, post writer, email writer), Creative Studio (video maker, graphic designer, voiceover, editor, approval desk), Distribution & Community (scheduler, short- and long-form posters, comment & DM agent, escalation), Email & Nurture (newsletter, sequences, lead magnet, segmenter, win-back), Leads & Booking (lead catcher, lead scorer, call booker, reminder, payment link), Search & Website (SEO writer, rank tracker, page updater, repurposer, lead forms) and The Analytics Loop (post analyst, call tracker, revenue tracker, email analyst, loop feeder that sends 'what's working' back to research). Every morning a terminal-style status shows posts written, videos posted, comments replied, calls booked and items waiting on you. A 'what interrupts the loop' list decides when a human steps in.

**Tool `agent-department-map`**: When designing or auditing an autonomous team for any project

1. List the departments the work needs (research, create, distribute, nurture, leads, search, analytics)
2. Give each department 3-5 agents with exactly one job each
3. Put an approval desk before anything public goes out
4. Add a loop feeder: analytics results become the next research brief
5. Write the interrupt list: events that stop the loop and call the human
6. Ship a morning status with counts and 'waiting on you'

## 137 AI agents run a whole company: one job and one written workflow per agent (agents, automation, sales, customer, marketing, analytics, tools)

File: `knowledge/videos/137-ai-agents-run-a-whole-company-one-job-and-one-written-wo.md`. A company map where Claude sits on top of the tools a business already uses (inbox, CRM, calendar, team chat, payments, books, files, calls) and 137 agents in 8 departments do the work: Sales (22: market mapping, list building, fit scoring, deliverability), Deals (24: meeting booking, forecasting), Marketing (23: hook writing, caption writing, publishing, SEO & GEO), Customer (14: ticket triage, health scoring, QBR prep), Operations (19: kickoff pack, status updates, data migration), Back Office (18: invoice generation, collections, budget tracking, email triage), Intelligence (17: person research, pricing research) and Knowledge (read by all: SOPs, brand voice, price book, contracts). Each agent has one job and one documented workflow file (137 files such as sales/list-building.md, fit-scoring.md, cold-email-drafting.md). A scoreboard shows pipeline, cash in, tickets closed, calls booked, posts out and agent runs. 'Needs your yes' means nothing reaches a client until the owner approves from the phone; a morning page lands at 7:00 with an agent log (06:58 reply-classification sorted 41 replies, 07:02 proposal-generation waiting for you, 07:05 invoice-generation billed 3 clients, 07:11 ticket-triage closed 12 tickets). The advice: start with what you already use and grow out from there.

**Tool `workflow-per-agent`**: When adding or fixing any agent in MIDAS, MintMogul or Goldloop

1. Name the agent after its single job
2. Write its workflow file: trigger, inputs (which tools/data), steps, output, quality check, when to ask for a yes
3. Point it at the shared knowledge (brand voice, price book, SOPs, lessons)
4. Log one line per run to the agent log
5. Show its count on the scoreboard

## 4 Claude Code plugins that cut token use: Ponytail, Graphify, RTK, UI UX Pro Max (tools, agents, automation)

File: `knowledge/videos/4-claude-code-plugins-that-cut-token-use-ponytail-graphify-r.md`. Shows four add-ons for Claude Code that make the same work cheaper. Ponytail keeps generated code lean (on screen: about half the code for the same 'add a date picker' task). Graphify builds a graph of the codebase so the agent reads only the files that matter (fewer tokens per task). RTK filters noisy command output such as test runs before the model sees it (on screen: up to 50%, captions say 90%, fewer tokens). UI UX Pro Max gives Claude 50+ ready design styles and commands. Names come from the screen; install details were not shown.

**Tool `token-diet`**: Before sending logs, transcripts or pages to an LLM

1. Drop repeated and near-duplicate lines
2. Keep errors, numbers, headings and the last summary
3. Cap each section; note what was cut
4. Send only the parts the question needs

## Everything Claude Code: the open harness of agents, skills, hooks and MCP configs (tools, agents, mcp, automation)

File: `knowledge/videos/everything-claude-code-the-open-harness-of-agents-skills-hoo.md`. Introduces 'Everything Claude Code', a very popular open repository (a GitHub star count of 182,000 is shown) that grew out of a hackathon: production agents, skills, hooks, MCP configurations and rules for Claude Code and other coding agents, with folders for .claude, .codex, .cursor, .gemini and more. The video highlights its security review covering settings, MCP servers, access and permissions, which shows how much an unaudited setup exposes. Repo URL not shown in full; the frames show the owner 'affaan-m'.

**Tool `tool-adoption-audit`**: Before adding any repo, skill or MCP server to Goldloop

1. Confirm license (MIT/Apache/BSD = ok)
2. Read what it can access: files, network, keys
3. Run it in a sandbox first
4. Keep secrets out of its reach
5. Record it in the vault with the decision

## AI-run GTA 6 clipping page: transcribe, cut, caption, post vertical clips (video, social, content, automation, marketing)

File: `knowledge/videos/ai-run-gta-6-clipping-page-transcribe-cut-caption-post-verti.md`. Claims AI can run a GTA 6 'clipping' page making up to $10K a month. The flow on screen: paste a prompt into Claude/Grok; it transcribes source YouTube videos, finds exact cut points from word timings, and a script renders vertical 1080x1920 clips with a hook line on top and a credit line ('Clip: TheGamingRevolution on YouTube'). Example hooks: 'There's a Bigfoot in GTA 6', 'Free $1,000 early in GTA 6', 'Stop losing your cash in GTA 6'. A new page 'GTA 6 Field Guide' (@gta6fieldguide) is set up. The TikTok Creator Rewards screen shows the rules: 18+, at least 10,000 followers, 100,000 views in the last 30 days, original content, videos at least one minute long.

**Tool `vertical-clip-maker`**: Turning long footage you may use into short vertical clips

1. Get a timed transcript
2. Pick 20-60s moments with a clear payoff
3. Write a 4-8 word hook per clip
4. Render 1080x1920 with hook on top and credit line
5. Post only original or permitted footage; queue for approval

## ZPNaDD5sY ()

File: `knowledge/videos/zpnadd5sy.md`. Not distilled yet: every free brain was busy. The raw report is saved; run the learner again later.

## 5 free open-source tools for Claude Code: Impeccable, Claudex Loop, Playwright MCP, HyperFrames, Last 30 Days (tools, video, agents, design)

File: `knowledge/videos/5-free-open-source-tools-for-claude-code-impeccable-claudex-.md`. Five free tools shown one by one with their GitHub pages: Impeccable (a design vocabulary for coding agents, Apache-2.0), Claudex Loop (plan review: skills that work across Claude Code and Codex, MIT), Playwright MCP (browser control so Claude can click through a site, Apache-2.0), HyperFrames (write HTML, render video, built for agents, Apache-2.0) and Last 30 Days (an agent skill that researches any topic, MIT).

**Tool `recent-research`**: Before writing about any topic that changes

1. Search Reddit top posts for the last month
2. Search Hacker News for the last 30 days
3. Search the web with the month and year
4. Keep every source link
5. Write only what the sources support

## agency-agents: ~200 ready-made AI agent roles for a one-person agency (agents, tools, automation)

File: `knowledge/videos/agency-agents-200-ready-made-ai-agent-roles-for-a-one-person.md`. Shows the GitHub repo msitarzewski/agency-agents (MIT): about 200 agent definitions organized like an agency, in folders such as academic, design, engineering, finance, game-development, gis, healthcare, integrations, marketing, sales and more. Roles include Minimal Change Engineer, Prompt Engineer, Multi-Agent Systems Architect, WooCommerce and Drupal shopping-cart engineers, Payments & Billing Engineer and Internationalization Engineer. Pitch: one person runs an agency by customizing these agents.

**Tool `role-brief`**: Giving any agent a job

1. Pick the closest role file
2. Add the project's rules and playbook
3. Add rules learned from past feedback
4. Run, then check with the role's quality bar

## 5 free Claude skills: Matt Pocock engineering, film styles, Corey Haines marketing skills (marketing, tools, agents, seo)

File: `knowledge/videos/5-free-claude-skills-matt-pocock-engineering-film-styles-cor.md`. Five free Claude skills, with commands like /grill-me, /seo-audit, /humanizer and /apple-design on screen. #1 Matt Pocock's engineering skills (63K GitHub stars). A clean, minimal design skill. #4 a free skill pack with 12 film styles (13K stars). #5 Corey Haines' 32 marketing and growth skills, 'lethal at marketing'. Skill names come from the screen; some repo names were only partly visible.

**Tool `playbook-first`**: Any marketing or selling task

1. Find the matching playbook (copywriting, seo-audit, launch, pricing...)
2. Follow its structure
3. Fill it with the product's real facts
4. Check against the playbook's checklist

## Claude Code Repo Resource Bible: 54 tools, repos and MCP servers (tools, mcp, agents, automation)

File: `knowledge/videos/claude-code-repo-resource-bible-54-tools-repos-and-mcp-serve.md`. A one-page list of Claude Code resources: official docs and MCP servers; directories (Everything Claude Code, awesome-mcp-servers, awesome Claude skills, Skill Codex); MCP servers (Playwright, Firecrawl, Supabase, Postgres, GitHub, Sentry, Dokploy, Slack, Notion, Figma, Linear); skills (Superpowers, Taste, Chrome CDP, delivery lifecycle, Codex settings, CLUI, Loop, Clawd Cursor); terminal multiplexers (cmux, gmux, claude-squad, dmux, mux); agent frameworks (ClawTeam, CLI-Anything, Collaborator AI, Autoresearch, ACE, Hermes Agent, CopilotKit); automation (n8n-as-code, Office Agents, Cloak Browser, OpenLogs, Vercel Chat SDK).

**Tool `catalog-vetting`**: Adding tools from any list

1. Check license is permissive
2. Check stars and last push
3. Note what it could do for us
4. Audit before enabling

## Kids + YouTube Shorts via a video MCP and Claude scheduled tasks (video, social, content, automation)

File: `knowledge/videos/kids-youtube-shorts-via-a-video-mcp-and-claude-scheduled-tas.md`. Claims a kids YouTube Shorts channel can earn $20k a month. Shown: connecting the Flashloop MCP (an AI video and image generator) to Claude through Customize > connectors, using Claude's scheduled tasks to make kids Shorts, and a YouTube analytics screen with 7.8M views and 697.9K watch hours. Income and results are the creator's claims; Flashloop's pricing was not shown.

**Tool `kids-readalong`**: Turning an approved picture book into a Short

1. Use only approved books
2. One picture + one big simple caption per page
3. Soft original audio, no talking about buying
4. Mark made-for-kids
5. Owner approves, n8n uploads

## Faceless long-form documentary channels (high RPM niches) (video, youtube, content)

File: `knowledge/videos/faceless-long-form-documentary-channels-high-rpm-niches.md`. Long 20-45 min faceless documentaries in home engineering, prehistory, forgotten cities, sea history and car buying earn high RPM ($9-19). Formula: niche research, outlier ideas, good voice, outlier-style packaging (title + thumbnail), then sell a digital product.

**Tool `documentary-maker`**: weekly per documentary channel

1. Pick a fresh topic in the niche
2. 8 chapters of real sourced facts
3. Free voice + stock photos with credits
4. Thumbnail 2-3 words
5. Owner approves

## Retention: curiosity loops, storytelling ladder, hook testing (video, content, marketing)

File: `knowledge/videos/retention-curiosity-loops-storytelling-ladder-hook-testing.md`. Open a curiosity loop in the first line and keep opening/closing small loops; climb a storytelling ladder (report, twist, why it matters, what it means for you); AI-made UGC accounts test many hooks and keep the winners.

**Tool `hook-tester`**: every short

1. 3 hooks with styles
2. rotate until 3 results per style
3. then use the best

## TikTok Shop affiliate: few creators, rising views, high-ticket official shops (affiliate, tiktok, ecommerce)

File: `knowledge/videos/tiktok-shop-affiliate-few-creators-rising-views-high-ticket.md`. Winning affiliates pick products whose views are climbing while few creators post them, and high-ticket items from official brand shops (Q4: e.g. Nex Playground, Samsung, Skullcandy, The North Face, Michael Kors). Best Buy launched on TikTok Shop with a creator program.

**Tool `affiliate-picker`**: choosing TikTok Shop products

1. find rising-view products
2. check creator count
3. prefer official high-ticket shops

## What sells now: boring problem-solvers, 2-word POD, white label, NFC review cards (ecommerce, products)

File: `knowledge/videos/what-sells-now-boring-problem-solvers-2-word-pod-white-label.md`. Boring problem-solving products (camping toilet, laundry hamper, sunglasses holder) sell steadily; two-word slogan sweatshirts, personalized blankets and new-mom mugs lead POD; white-label goods (coffee, candles, NFC Google-review stands for local shops) build a brand; product pages need an 11-image carousel (outcome headline, how it works, timeline, guarantee); subscription bundles lift order value.

**Tool `listing-carousel`**: any physical product page

1. make the 11 images in order

## Free AI tools for the brain and studio (OmniRoute, OpenRouter, HyperFrames, skills) (ai, tools, automation)

File: `knowledge/videos/free-ai-tools-for-the-brain-and-studio-omniroute-openrouter.md`. OmniRoute (MIT) routes one endpoint across 100+ free AI tiers; OpenRouter :free models are 50/day (1,000 after a one-time $10); HyperFrames (Apache-2.0) and claude-animated-shorts render video from code; skills like impeccable, last30days, find-skills; prompt tip: ask for a deeper version and use an outside judge.

**Tool `free-brain-gateway`**: when free providers run out

1. run OmniRoute
2. set OMNIROUTE_URL

