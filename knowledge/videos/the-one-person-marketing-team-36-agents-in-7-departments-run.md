---
title: "The One-Person Marketing Team: 36 agents in 7 departments run as one loop"
creator: "ReStructure AI (restructureai, TikTok)"
source: "uploaded video c89a77d0-1000004740.mp4 (TikTok, ReStructure AI)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - marketing
  - agents
  - automation
  - social
  - email
  - seo
  - analytics
  - customer
projects:
  - "[[MIDAS]]"
  - "[[MintMogul]]"
  - "[[Goldloop]]"
tool: "agent-department-map"
status: learned
tags:
  - lesson
  - topic/marketing
  - topic/agents
  - topic/automation
  - topic/social
  - topic/email
  - topic/seo
  - topic/analytics
  - topic/customer
---

# The One-Person Marketing Team: 36 agents in 7 departments run as one loop

A system map of a marketing team run by 36 AI agents in 7 five-agent departments, running as a loop with the owner only at the edges. The departments are Research & Content (trend spotter, audience researcher, keyword finder, post writer, email writer), Creative Studio (video maker, graphic designer, voiceover, editor, approval desk), Distribution & Community (scheduler, short- and long-form posters, comment & DM agent, escalation), Email & Nurture (newsletter, sequences, lead magnet, segmenter, win-back), Leads & Booking (lead catcher, lead scorer, call booker, reminder, payment link), Search & Website (SEO writer, rank tracker, page updater, repurposer, lead forms) and The Analytics Loop (post analyst, call tracker, revenue tracker, email analyst, loop feeder that sends 'what's working' back to research). Every morning a terminal-style status shows posts written, videos posted, comments replied, calls booked and items waiting on you. A 'what interrupts the loop' list decides when a human steps in.

## Key points

- Small agents with one job each, grouped in departments
- The Analytics Loop feeds results back into Research, so the system learns what works
- An Approval Desk sits inside Creative, before anything is distributed
- Morning status: written / posted / replied / booked / waiting on you
- Human handoff triggers: customer wants a person, angry comment, post makes a risky claim, post goes viral, hot lead comes in, music isn't licensed, someone unsubscribes, credits running low
- 'You move the brand': the owner sets direction, approves and handles the interrupts

## Techniques

- **Department-of-agents map:** 7 departments x 5 agents, each agent a single narrow task, connected in a loop
- **Loop feeder:** Analytics agents summarize what worked and hand it to research and writing as the next brief
- **Interrupt list:** A fixed list of events that stop the loop and ping the human: the safety and opportunity triggers
- **Morning status:** One short terminal-style brief each morning with counts and a 'waiting on you' number

## For my projects

- [[MIDAS]]: MIDAS already has most departments (adteam agents, n8n posting, Brevo welcome series, Search Console ideas, Reddit trend scout). Missing pieces: an explicit loop feeder from post/ad results back into book and post ideas, and a written interrupt list.
- [[MintMogul]]: Its social team can use the same escalation triggers (angry comment, risky claim, customer wants a person).
- [[Goldloop]]: Goldloop should send one morning status for both apps and enforce one shared interrupt list.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-morning-page-at-7-00-owner-time-yesterday-s-sales-p|Morning page at 7:00 owner time: yesterday's sales, posts, subscribers, approvals waiting, free-brain usage]] (goldloop, small, free)
- [[actions/goldloop-shared-interrupt-rules-angry-comment-risky-claim-vi|Shared interrupt rules (angry comment, risky claim, viral post, hot lead, unlicensed music, unsubscribe spike, credits low) that push a phone alert and pause the related job]] (goldloop, small, free)
- [[actions/midas-loop-feeder-top-posts-ads-books-by-real-sales-become-n|Loop feeder: top posts/ads/books by real sales become next week's themes and hooks]] (midas, medium, free)

## Tool: `agent-department-map`

> [!tip] Use when
> When designing or auditing an autonomous team for any project

1. List the departments the work needs (research, create, distribute, nurture, leads, search, analytics)
2. Give each department 3-5 agents with exactly one job each
3. Put an approval desk before anything public goes out
4. Add a loop feeder: analytics results become the next research brief
5. Write the interrupt list: events that stop the loop and call the human
6. Ship a morning status with counts and 'waiting on you'

Prompt template:

```
Map {project} as departments of single-job agents. For each department list agents (one job each), their inputs, outputs, the tool they use (free first), and which interrupt events they must escalate. End with the morning status fields.
```

> [!warning] Cautions
> - The agent counts and the morning numbers are an illustration, not real results
> - Many tools shown are paid (HubSpot, Canva, etc.); map them to free equivalents first

Raw watch report: [[videos/the-one-person-marketing-team-36-agents-in-7-departments-run.report|report]]
