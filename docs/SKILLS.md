# Skills MIDAS writes and designs with

Every AI call in the project gets the skills for its job: hq/skillmesh.py sits in hq.freebrain (HQ agents), midas.llm (MIDAS) and Sellbird's brain, guesses the job (hq/playbooks.py GUESS) and adds that job's skills (JOBS) plus the toolsense brief. 11 skill repos, about 413 skill files. Agent tool: `skills` (list | jobs | advice | humanize | design_audit).

## Packs

- **agency-agents** (137): agency roles used as personas (freelance desk, overseers, hunters)
- **apple-design** (1): Apple design skill (MIT; HIG notes stay Apple's): clarity, deference, depth
- **hallmark** (100): Nutlope/hallmark (MIT, linked repo): anti-AI-slop design, slop-test gates, macrostructures; weekly audit of public pages (midas/design_check.py)
- **humanizer** (1): blader/humanizer: the gate every public text passes (midas/voice.py)
- **impeccable** (2): design vocabulary (store pages, covers, thumbnails)
- **last30days** (1): research the last 30 days
- **marketingskills** (53): Corey Haines marketingskills (MIT): copy, ads, CRO, SEO, email, cold email, pricing, launch, referrals
- **remotion** (71): Remotion official skills (linked repo): video compositions, captions, render (hq/remotion.py)

## Which skills each job reads first

- **listing**: copywriting, product-marketing, marketing-psychology, pricing, copy-editing
- **ad**: ad-creative, ads, copywriting, marketing-psychology
- **social**: social, copywriting, content-strategy, influencer-marketing
- **video**: video, remotion-best-practices, social, ad-creative
- **email**: emails, copywriting, sms
- **cold_email**: cold-email, prospecting, copywriting
- **seo_page**: programmatic-seo, seo-audit, ai-seo, schema, site-architecture
- **landing**: hallmark, cro, copywriting, popups
- **pricing**: pricing, offers, paywalls, marketing-psychology
- **launch**: launch, product-marketing, public-relations, directory-submissions
- **referral**: referrals, free-tools, lead-magnets, co-marketing
- **retention**: churn-prevention, onboarding, emails
- **growth**: marketing-plan, marketing-loops, marketing-ideas, marketing-council
- **measure**: analytics, attribution, conversion-tracking, ab-testing
- **design**: hallmark, apple-design, impeccable
- **design_audit**: gates, hallmark, audit

## Humanizer gate

midas/voice.py runs on listing descriptions, ad bodies, social captions, every published post/pin/email body and every Gmail send. Sellbird drafts get its own humanizer pass (on by default). Off switch: HUMANIZE=off; daily cap HUMANIZE_DAILY (400).

## Remotion

Promo videos render with Remotion when it is installed on the server (npm i in data/remotion, REMOTION_DIR); otherwise the ffmpeg promo is used. Remotion is free for individuals and companies up to 3 people.

## Toolsense (self-learning tool performance)

midas/toolsense.py learns how every agent tool, engine stage, best-seller feed, scout team, expert skill and AI model
performs (reliability, speed, yield, and real sales credited back to the source that found the product and the
skills that wrote its listing and ads). Daily it:
- reorders best-seller feeds (best first, failing ones rested but retried),
- reorders each job's skills by what has sold,
- writes a plain brief of what works best, which the agent brain, the scout council, every product finder and
  every other brain in the project read before they work.
Agent tool: `toolsense` (brief | stats | learn).

## Ponytail (token saver)

DietrichGebert/ponytail (MIT, vendor/skills-ponytail). Every AI call in the project (MIDAS, HQ agents, Sellbird) runs in
Ponytail lean mode through hq/skillmesh.py: the least words and code that fully do the job, never cutting facts,
safety, required formats/lengths or anything asked for. Code-writing calls (MIDAS skill evolution, core patches,
the coder specialist) get Ponytail's full ruleset; reviews and audits get ponytail-review / ponytail-audit.
PONYTAIL=full (default) | lite | ultra | off. Leaner modes also send less skill text per call (2600 -> 1800 -> 1000 chars).

## Tokensaver (all token savers stacked, hq/tokensaver.py)

Every AI call in the project (MIDAS, HQ agents, Sellbird) passes through these, in order:
1. Input compression (Headroom-style): JSON minified and long arrays trimmed, HTML turned into text, repeated log
   lines folded into one with a count. Uses the real Headroom package if it is installed (headroom-ai); not in the
   server image by default because it pulls large dependencies.
2. Ponytail lean mode (all calls) and Ponytail's full rules for code writers.
3. Caveman terse voice: internal calls only (research, planning, reviews, JSON answers). Never listings, ads,
   posts, emails, cold email or pages.
4. Answer cache: the same low-temperature request within 12 hours is answered from disk with no model call.
   Creative calls (temperature over 0.6) always get a fresh answer.
5. Savings logged to toolsense.
Switches: PONYTAIL, CAVEMAN, TOKENSAVER_COMPRESS, TOKENSAVER_HEADROOM, TOKENSAVER_CACHE_HOURS (0 = off),
TOKENSAVER=off for everything.

## NVIDIA skills (vendor/playbooks/nvidia)

Selected from NVIDIA/skills (Apache-2.0 / CC-BY-4.0): ethos-write / ethos-explore / ethos-orchestrate (each agent's purpose and boundaries), nemotron-policy-generator (content-safety rules), nemotron-speech (voiceovers, speech-to-text, translation), data-designer (synthetic test data), nemo-retriever + nemotron-retrieval-recipes (embedding / rerank search). Left out: GPU-hardware, robotics, biology and medical skills (DeepStream, Jetson, Isaac, BioNeMo...), which need NVIDIA GPUs MIDAS does not run on.
