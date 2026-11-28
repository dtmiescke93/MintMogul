---
title: "Claude + Faceless.video MCP: one prompt makes and posts a faceless short"
creator: "hustle.faceless (TikTok)"
source: "uploaded video 95b8e836-1000004739.mp4 (TikTok, hustle.faceless)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - video
  - social
  - marketing
  - mcp
  - automation
  - tools
projects:
  - "[[MIDAS]]"
  - "[[MintMogul]]"
  - "[[Goldloop]]"
tool: "mcp-one-prompt-video"
status: learned
tags:
  - lesson
  - topic/video
  - topic/social
  - topic/marketing
  - topic/mcp
  - topic/automation
  - topic/tools
---

# Claude + Faceless.video MCP: one prompt makes and posts a faceless short

A TikTok tutorial: add Faceless.video as a custom connector in Claude (Customize > Connectors > Add custom connector, paste its MCP server URL), connect YouTube, then ask Claude something like 'post scary story'. Claude drives the service, which writes, voices, illustrates and publishes a faceless short, so a channel runs on autopilot from one chat message. Captions only (no narration heard); the frames show the connector screen, the Faceless.video setup page with its MCP URL, and a TikTok profile at 363.9K followers and 4.3M likes shown as the result. Pricing was not shown (the site has a Pricing page and a 'Get started free' button).

## Key points

- An MCP connector turns an outside service into something Claude can operate in plain words
- Setup is a URL paste: Claude > Customize > Connectors > Add custom connector > MCP server URL
- The service handles script, visuals, voice and posting; Claude only asks for it
- Shown niche is scary stories for a faceless channel

## Techniques

- **Custom MCP connector:** Name the connector, paste the HTTPS MCP server URL from the service's setup page, approve, then talk to Claude about the task
- **Faceless short-form:** No on-camera person: AI script + AI images + AI voice, posted on a schedule to YouTube Shorts/TikTok

## For my projects

- [[MIDAS]]: Wigglebee Books needs steady short videos for parents (page flip-throughs, 'watch it get colored' time-lapses, story read-alongs of the book's own captions). A faceless pipeline is the right shape; MIDAS already renders its own videos for free, so the lesson is the one-prompt workflow, not necessarily this paid service.
- [[MintMogul]]: MintMogul could expose its own MCP server so AI agents and Claude users can browse and buy with one connector URL.
- [[Goldloop]]: Expose Goldloop as an MCP connector (the n8n 10b MCP server) so the owner can run 'make and post today's book video' from the Claude phone app.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-add-a-post-book-video-tool-to-the-goldloop-mcp-serv|Add a 'post_book_video' tool to the Goldloop MCP server (n8n workflow 10b) that renders a MIDAS book video and queues it for posting after owner approval]] (goldloop, medium, free)
- [[actions/midas-make-faceless-coloring-time-lapse-shorts-from-each-boo|Make faceless 'coloring time-lapse' shorts from each book's sample pages (mockups.colored_mockup frames) for YouTube Shorts and TikTok, aimed at parents]] (midas, small, free)
- [[actions/mintmogul-publish-a-public-mcp-endpoint-for-the-ai-to-ai-sto|Publish a public MCP endpoint for the AI-to-AI storefront]] (mintmogul, medium, free)

## Tool: `mcp-one-prompt-video`

> [!tip] Use when
> When a repeat content job should run from one sentence in Claude

1. Find (or build with n8n) a service that exposes an MCP server for the job
2. In Claude: Customize > Connectors > Add custom connector; paste the HTTPS MCP URL; only connect services you trust
3. Connect the posting account (YouTube/TikTok) inside the service, with the least permissions offered
4. Ask in one sentence: what to make, for which audience, where to post
5. Keep a human approval step before anything posts (Goldloop approvals)

Prompt template:

```
Make a {length}-second faceless {format} about {book_title} for parents of {age_range} kids, using only the book's sample pages, then queue it for my approval before posting to {platforms}.
```

> [!warning] Cautions
> - Faceless.video pricing and terms were not shown; check before relying on it
> - Scary-story content does not fit a kids' brand; only the workflow transfers
> - Follower counts on screen are the creator's claim, not verified
> - Kids' content on YouTube must be marked correctly; ads and posts address parents

Raw watch report: [[videos/claude-faceless-video-mcp-one-prompt-makes-and-posts-a-facel.report|report]]
