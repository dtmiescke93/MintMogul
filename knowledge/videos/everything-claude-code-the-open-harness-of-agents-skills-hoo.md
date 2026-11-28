---
title: "Everything Claude Code: the open harness of agents, skills, hooks and MCP configs"
creator: "sadie.ontech (TikTok)"
source: "uploaded video 2c007e93-1000004743.mp4 (TikTok, sadie.ontech)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - tools
  - agents
  - mcp
  - automation
projects:
  - "[[Goldloop]]"
  - "[[MIDAS]]"
tool: "tool-adoption-audit"
status: learned
tags:
  - lesson
  - topic/tools
  - topic/agents
  - topic/mcp
  - topic/automation
---

# Everything Claude Code: the open harness of agents, skills, hooks and MCP configs

Introduces 'Everything Claude Code', a very popular open repository (a GitHub star count of 182,000 is shown) that grew out of a hackathon: production agents, skills, hooks, MCP configurations and rules for Claude Code and other coding agents, with folders for .claude, .codex, .cursor, .gemini and more. The video highlights its security review covering settings, MCP servers, access and permissions, which shows how much an unaudited setup exposes. Repo URL not shown in full; the frames show the owner 'affaan-m'.

## Key points

- Reuse a battle-tested harness instead of writing every agent from scratch
- Security review of settings, MCP servers and permissions is part of the setup
- One config can target many coding agents

## Techniques

- **Harness reuse:** Pull proven agents/skills/hooks into the project, then trim to what is needed
- **Agent security audit:** Check settings, connected MCP servers, access scopes and permissions before running autonomously

## For my projects

- [[Goldloop]]: Goldloop's tool hunter should look at large open harnesses like this for free skills and hooks; adopt a security audit of every MCP/tool before enabling it.
- [[MIDAS]]: Reuse proven skills (marketing, SEO, content) instead of writing new ones.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-tool-hunter-checks-github-for-open-agent-harnesses-|Tool hunter checks GitHub for open agent harnesses, skills and MCP servers weekly; each candidate gets a license + security note before use]] (goldloop, medium, free)

## Tool: `tool-adoption-audit`

> [!tip] Use when
> Before adding any repo, skill or MCP server to Goldloop

1. Confirm license (MIT/Apache/BSD = ok)
2. Read what it can access: files, network, keys
3. Run it in a sandbox first
4. Keep secrets out of its reach
5. Record it in the vault with the decision

Prompt template:

```
Audit {repo} for use in Goldloop: license, what it accesses, risks, the smallest part we need.
```

> [!warning] Cautions
> - Popularity is not safety: audit before enabling
> - Exact repo name was partly hidden on screen

Raw watch report: [[videos/everything-claude-code-the-open-harness-of-agents-skills-hoo.report|report]]
