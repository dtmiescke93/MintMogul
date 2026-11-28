---
title: "5 free open-source tools for Claude Code: Impeccable, Claudex Loop, Playwright MCP, HyperFrames, Last 30 Days"
creator: "chase_ai (TikTok)"
source: "uploaded video 0d919776-1000004745.mp4 (TikTok, chase_ai)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - tools
  - video
  - agents
  - design
projects:
  - "[[Goldloop]]"
  - "[[MIDAS]]"
tool: "recent-research"
status: learned
tags:
  - lesson
  - topic/tools
  - topic/video
  - topic/agents
  - topic/design
---

# 5 free open-source tools for Claude Code: Impeccable, Claudex Loop, Playwright MCP, HyperFrames, Last 30 Days

Five free tools shown one by one with their GitHub pages: Impeccable (a design vocabulary for coding agents, Apache-2.0), Claudex Loop (plan review: skills that work across Claude Code and Codex, MIT), Playwright MCP (browser control so Claude can click through a site, Apache-2.0), HyperFrames (write HTML, render video, built for agents, Apache-2.0) and Last 30 Days (an agent skill that researches any topic, MIT).

## Key points

- Design vocabulary makes AI-built pages look designed
- Browser control lets agents test real flows
- HTML-to-video lets agents make motion graphics
- Recency research keeps content current

## Techniques

- **HTML to MP4:** Agents write HTML/CSS/JS scenes; HyperFrames renders deterministic video (needs Node 22 + FFmpeg)
- **Last-30-days research:** Search communities and the web for one topic over a fixed recent window, keep sources

## For my projects

- [[Goldloop]]: Last 30 Days rebuilt as browser.recent; Impeccable skills are design playbooks; Playwright MCP is recommended for Claude; HyperFrames is the next channel renderer.
- [[MIDAS]]: Explainer channel uses last-30-days facts; HyperFrames would give channels animated scenes.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/midas-add-hyperframes-as-a-second-channel-renderer-node-22-i|Add HyperFrames as a second channel renderer (Node 22 in the image) for animated explainer/comedy shorts]] (midas, medium, free)

## Tool: `recent-research`

> [!tip] Use when
> Before writing about any topic that changes

1. Search Reddit top posts for the last month
2. Search Hacker News for the last 30 days
3. Search the web with the month and year
4. Keep every source link
5. Write only what the sources support

Prompt template:

```
Using only these last-30-days sources, give 5 current facts about {topic} with links.
```

> [!warning] Cautions
> - Each tool's license should be re-checked on update

Raw watch report: [[videos/5-free-open-source-tools-for-claude-code-impeccable-claudex-.report|report]]
