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

