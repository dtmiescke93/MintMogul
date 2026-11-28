---
title: "agency-agents: ~200 ready-made AI agent roles for a one-person agency"
creator: "ai.with.andrew (TikTok)"
source: "uploaded video fefbae21-1000004748.mp4 (TikTok, ai.with.andrew)"
learned: 2026-11-28
engine: "local frames + on-screen captions, read by Claude"
topics:
  - agents
  - tools
  - automation
projects:
  - "[[MintMogul]]"
  - "[[Goldloop]]"
tool: "role-brief"
status: learned
tags:
  - lesson
  - topic/agents
  - topic/tools
  - topic/automation
---

# agency-agents: ~200 ready-made AI agent roles for a one-person agency

Shows the GitHub repo msitarzewski/agency-agents (MIT): about 200 agent definitions organized like an agency, in folders such as academic, design, engineering, finance, game-development, gis, healthcare, integrations, marketing, sales and more. Roles include Minimal Change Engineer, Prompt Engineer, Multi-Agent Systems Architect, WooCommerce and Drupal shopping-cart engineers, Payments & Billing Engineer and Internationalization Engineer. Pitch: one person runs an agency by customizing these agents.

## Key points

- Agents defined as reusable role files
- Organized by department like a real agency
- Customize instead of writing from scratch

## Techniques

- **Role files as agents:** Each markdown file gives one role's mission, rules, deliverables and workflow; load it as the agent's brief

## For my projects

- [[MintMogul]]: The freelance desk's specialists use these roles as personas (writer, SEO, data, design, translator, AI engineer).
- [[Goldloop]]: Overseers and hunters get role briefs.

## Actions

Tracked on the [[Actions.base|actions board]]:

- [[actions/mintmogul-specialist-bots-use-agency-agents-roles-as-their-p|Specialist bots use agency-agents roles as their persona]] (mintmogul, small, free)

## Tool: `role-brief`

> [!tip] Use when
> Giving any agent a job

1. Pick the closest role file
2. Add the project's rules and playbook
3. Add rules learned from past feedback
4. Run, then check with the role's quality bar

Prompt template:

```
Act as {role}. Follow its deliverables and quality bar for: {task}
```

> [!warning] Cautions
> - 200-agent claim is the repo's; only relevant roles were imported

Raw watch report: [[videos/agency-agents-200-ready-made-ai-agent-roles-for-a-one-person.report|report]]
