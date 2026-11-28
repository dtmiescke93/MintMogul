---
title: "Claude Code Repo Resource Bible: 54 tools, repos and MCP servers"
creator: "your.aimentor (TikTok photo)"
source: "photo shared by the owner (your.aimentor, TikTok): Claude Code Repo Resource Bible"
learned: 2026-11-28
engine: "image read by Claude"
topics:
  - tools
  - mcp
  - agents
  - automation
projects:
  - "[[Goldloop]]"
tool: "catalog-vetting"
status: learned
tags:
  - lesson
  - topic/tools
  - topic/mcp
  - topic/agents
  - topic/automation
---

# Claude Code Repo Resource Bible: 54 tools, repos and MCP servers

A one-page list of Claude Code resources: official docs and MCP servers; directories (Everything Claude Code, awesome-mcp-servers, awesome Claude skills, Skill Codex); MCP servers (Playwright, Firecrawl, Supabase, Postgres, GitHub, Sentry, Dokploy, Slack, Notion, Figma, Linear); skills (Superpowers, Taste, Chrome CDP, delivery lifecycle, Codex settings, CLUI, Loop, Clawd Cursor); terminal multiplexers (cmux, gmux, claude-squad, dmux, mux); agent frameworks (ClawTeam, CLI-Anything, Collaborator AI, Autoresearch, ACE, Hermes Agent, CopilotKit); automation (n8n-as-code, Office Agents, Cloak Browser, OpenLogs, Vercel Chat SDK).

## Key points

- Directories are the best source of new tools
- MCP servers connect agents to real apps
- n8n-as-code keeps workflows in git

## Techniques

- **Workflows as code:** Keep n8n workflows in the repo and sync them to n8n by API

## For my projects

- [[Goldloop]]: The list seeds the tool hunter's catalog (plus 1,700+ relevant entries from awesome-mcp-servers); n8n workflows now install themselves from the repo.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/goldloop-tool-hunter-checks-15-catalog-tools-a-week-license-|Tool hunter checks 15 catalog tools a week (license, stars, activity)]] (goldloop, small, free)

## Tool: `catalog-vetting`

> [!tip] Use when
> Adding tools from any list

1. Check license is permissive
2. Check stars and last push
3. Note what it could do for us
4. Audit before enabling

Prompt template:

```
Vet {repo} for Goldloop: license, activity, use, risks.
```

> [!warning] Cautions
> - Cloak Browser (stealth/anti-detection) was left out on purpose: evading site bot detection breaks site rules
> - Firecrawl is free only within its credits or self-hosted (AGPL)

Raw watch report: [[videos/claude-code-repo-resource-bible-54-tools-repos-and-mcp-serve.report|report]]
