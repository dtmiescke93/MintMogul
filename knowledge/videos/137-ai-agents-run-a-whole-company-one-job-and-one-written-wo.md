---
title: "137 AI agents run a whole company: one job and one written workflow per agent"
creator: "SkillTree (skilltree69, TikTok)"
source: "uploaded video 4595e0d7-1000004741.mp4 (TikTok, SkillTree)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - agents
  - automation
  - sales
  - customer
  - marketing
  - analytics
  - tools
projects:
  - "[[MIDAS]]"
  - "[[MintMogul]]"
  - "[[Goldloop]]"
tool: "workflow-per-agent"
status: learned
tags:
  - lesson
  - topic/agents
  - topic/automation
  - topic/sales
  - topic/customer
  - topic/marketing
  - topic/analytics
  - topic/tools
---

# 137 AI agents run a whole company: one job and one written workflow per agent

A company map where Claude sits on top of the tools a business already uses (inbox, CRM, calendar, team chat, payments, books, files, calls) and 137 agents in 8 departments do the work: Sales (22: market mapping, list building, fit scoring, deliverability), Deals (24: meeting booking, forecasting), Marketing (23: hook writing, caption writing, publishing, SEO & GEO), Customer (14: ticket triage, health scoring, QBR prep), Operations (19: kickoff pack, status updates, data migration), Back Office (18: invoice generation, collections, budget tracking, email triage), Intelligence (17: person research, pricing research) and Knowledge (read by all: SOPs, brand voice, price book, contracts). Each agent has one job and one documented workflow file (137 files such as sales/list-building.md, fit-scoring.md, cold-email-drafting.md). A scoreboard shows pipeline, cash in, tickets closed, calls booked, posts out and agent runs. 'Needs your yes' means nothing reaches a client until the owner approves from the phone; a morning page lands at 7:00 with an agent log (06:58 reply-classification sorted 41 replies, 07:02 proposal-generation waiting for you, 07:05 invoice-generation billed 3 clients, 07:11 ticket-triage closed 12 tickets). The advice: start with what you already use and grow out from there.

## Key points

- Start from the tools you already use; Claude reads all of it
- One job per agent, one markdown workflow per agent (the workflow IS the agent)
- A Knowledge base every agent reads: SOPs, brand voice, price book, contracts
- Scoreboard + agent log + morning page at 7:00
- Needs your yes: human sign-off from the phone before anything reaches a client
- Grow out from a small core

## Techniques

- **Workflow-per-agent files:** A folder per department, one .md per agent describing trigger, inputs, steps, output and when to ask for a yes
- **Shared knowledge layer:** SOPs, brand voice, price book and contracts in one place that every agent reads before acting
- **Approval queue from phone:** Agents draft; anything client-facing waits in 'needs your yes' until approved
- **Agent log:** Timestamped one-line record of what each agent did and what is waiting

## For my projects

- [[MIDAS]]: MIDAS agents should each get a written workflow file and read one shared Wigglebee brand-voice + price book before writing listings, posts or emails.
- [[MintMogul]]: Its specialists can use the same playbook files and a price book for the storefront.
- [[Goldloop]]: Goldloop gets a knowledge/ folder read by all agents (these video lessons are its first entries), the morning page with an agent log, and keeps 'needs your yes' for anything public or paid.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-knowledge-base-read-by-all-agents-video-lessons-now|knowledge/ base read by all agents: video lessons now, plus brand voice and price book files]] (goldloop, small, free)
- [[actions/midas-one-markdown-workflow-per-agent-adteam-agents-listing-|One markdown workflow per agent (adteam agents, listing writer, poster, emailer) in midas/playbooks/]] (midas, medium, free)
- [[actions/goldloop-agent-log-lines-in-the-morning-page|Agent log lines in the morning page]] (goldloop, small, free)

## Tool: `workflow-per-agent`

> [!tip] Use when
> When adding or fixing any agent in MIDAS, MintMogul or Goldloop

1. Name the agent after its single job
2. Write its workflow file: trigger, inputs (which tools/data), steps, output, quality check, when to ask for a yes
3. Point it at the shared knowledge (brand voice, price book, SOPs, lessons)
4. Log one line per run to the agent log
5. Show its count on the scoreboard

Prompt template:

```
Write the workflow file for the {agent_name} agent of {project}: trigger, inputs, step-by-step procedure, output format, quality checks, what needs owner approval, and the one-line log message it writes.
```

> [!warning] Cautions
> - Scoreboard numbers are labeled 'illustrative' in the video
> - The map uses paid SaaS (HubSpot, QuickBooks, Slack); keep Goldloop on free equivalents

Raw watch report: [[videos/137-ai-agents-run-a-whole-company-one-job-and-one-written-wo.report|report]]
