---
title: "4 Claude Code plugins that cut token use: Ponytail, Graphify, RTK, UI UX Pro Max"
creator: "ai.gustas (TikTok)"
source: "uploaded video 9e66d0aa-1000004742.mp4 (TikTok, ai.gustas)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - tools
  - agents
  - automation
projects:
  - "[[Goldloop]]"
  - "[[MIDAS]]"
tool: "token-diet"
status: learned
tags:
  - lesson
  - topic/tools
  - topic/agents
  - topic/automation
---

# 4 Claude Code plugins that cut token use: Ponytail, Graphify, RTK, UI UX Pro Max

Shows four add-ons for Claude Code that make the same work cheaper. Ponytail keeps generated code lean (on screen: about half the code for the same 'add a date picker' task). Graphify builds a graph of the codebase so the agent reads only the files that matter (fewer tokens per task). RTK filters noisy command output such as test runs before the model sees it (on screen: up to 50%, captions say 90%, fewer tokens). UI UX Pro Max gives Claude 50+ ready design styles and commands. Names come from the screen; install details were not shown.

## Key points

- Token use is the bottleneck of free tiers: shrinking inputs stretches every quota
- Filter tool/command output before the model reads it
- A map of the project beats re-reading every file
- Shorter generated code is cheaper and easier to check

## Techniques

- **Output filtering (RTK idea):** Collapse repeated lines, keep errors/failures and the summary, drop the rest
- **Graph-first reading (Graphify idea):** Index files and links once; send only the relevant nodes

## For my projects

- [[Goldloop]]: The free brain should compact big inputs (logs, transcripts, scraped pages) before sending them, so free quotas last longer.
- [[MIDAS]]: Agents read only the relevant lessons/knowledge, not the whole vault.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-free-brain-compacts-long-inputs-dedupe-repeated-lin|Free brain compacts long inputs (dedupe repeated lines, keep errors and summaries) before any call]] (goldloop, small, free)

## Tool: `token-diet`

> [!tip] Use when
> Before sending logs, transcripts or pages to an LLM

1. Drop repeated and near-duplicate lines
2. Keep errors, numbers, headings and the last summary
3. Cap each section; note what was cut
4. Send only the parts the question needs

Prompt template:

```
Using only these trimmed notes, answer: {question}
```

> [!warning] Cautions
> - Savings figures are the creator's claims
> - Check each plugin's license and source before installing

Raw watch report: [[videos/4-claude-code-plugins-that-cut-token-use-ponytail-graphify-r.report|report]]
