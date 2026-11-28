---
title: "Kids + YouTube Shorts via a video MCP and Claude scheduled tasks"
creator: "flashloop.jalv (TikTok)"
source: "uploaded video db9fba62-1000004750.mp4 (TikTok, flashloop.jalv)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - video
  - social
  - content
  - automation
projects:
  - "[[MIDAS]]"
  - "[[Goldloop]]"
tool: "kids-readalong"
status: learned
tags:
  - lesson
  - topic/video
  - topic/social
  - topic/content
  - topic/automation
---

# Kids + YouTube Shorts via a video MCP and Claude scheduled tasks

Claims a kids YouTube Shorts channel can earn $20k a month. Shown: connecting the Flashloop MCP (an AI video and image generator) to Claude through Customize > connectors, using Claude's scheduled tasks to make kids Shorts, and a YouTube analytics screen with 7.8M views and 697.9K watch hours. Income and results are the creator's claims; Flashloop's pricing was not shown.

## Key points

- Kids Shorts can get large view counts
- An MCP connector + scheduled tasks automates making them
- YouTube requires kids content to be marked made-for-kids (fewer ad features)

## Techniques

- **Scheduled MCP video jobs:** A scheduled task asks the video MCP for a new Short each day

## For my projects

- [[MIDAS]]: Wigglebee Kids channel: read-along Shorts from our own approved storybooks, made-for-kids, owner approval, n8n upload.
- [[Goldloop]]: Faith and story books feed the kids channel; free, no paid video tool needed.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/midas-wigglebee-kids-read-along-shorts-from-approved-books|Wigglebee Kids read-along Shorts from approved books]] (midas, small, free)

## Tool: `kids-readalong`

> [!tip] Use when
> Turning an approved picture book into a Short

1. Use only approved books
2. One picture + one big simple caption per page
3. Soft original audio, no talking about buying
4. Mark made-for-kids
5. Owner approves, n8n uploads

Prompt template:

```
Make a read-along Short from {book}: {n} pages, captions under 12 words.
```

> [!warning] Cautions
> - $20k/month is the creator's claim
> - Made-for-kids videos get no personalized ads and no comments
> - YouTube does not pay for mass-produced repetitive kids content

Raw watch report: [[videos/kids-youtube-shorts-via-a-video-mcp-and-claude-scheduled-tas.report|report]]
