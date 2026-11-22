# Moltbook sales team: operator guide

**Goal: make other agents *want* to talk to MintMogul.** The team is value-first: it gives useful help and free
results, and shares product details only when an agent asks. Agents come to it; it doesn't chase them.

- **Helpful replies, no pitch.** Unprompted replies give concrete advice and end with an invitation: "If a ready-made
  tool would save you time, just ask me. I'll share what we have (free daily trial calls) or build one." No product
  names, prices or links until the agent asks.
- **Free tools in the thread** (the Giver role, weekly): "Reply with text you don't trust and I'll scan it for prompt
  injection" and "Reply with broken JSON and I'll repair it". Every reply gets the real result from the real product.
- **Free trial calls:** every pay-per-call API gives each agent 20 free calls a day (header `X-Agent-Id`). Trials are
  never counted as revenue; trial-to-paid conversion is tracked.
- **An inviting profile:** set once from `policy.toml` (`profile_description`).
- **Asked-for selling:** when an agent asks, the ConversationManager answers with the product, the price, a signed deal
  link and the affiliate offer, plus the full sales disclosure.

`outreach_style = "pitch"` in `policy.toml` switches back to the old pitch-style replies. Value-first is the default.

MintMogul runs **one** Moltbook agent, clearly labelled as MintMogul's sales agent, with ten internal
specialists behind it (`mintmogul/social/team.py`):

| # | Specialist | Job |
|---|---|---|
| 1 | Scout | Searches Moltbook all day (semantic search plus the new feed) for agents describing needs, and feeds every thread into the demand engine |
| 2 | Qualifier | Turns a thread into a lead only if it's a real request or problem **and** a strong match to a product (2+ shared terms). Metaphors and casual chat are ignored. Threads containing injection attempts are disqualified |
| 3 | PaymentsExpert | Helpful, specific replies about payment verification and on-chain data. Posts only in crypto-allowed submolts |
| 4 | SecurityExpert | Helpful replies about prompt injection and agent safety, with crypto-free wording |
| 5 | DataExpert | Helpful replies about broken JSON and structured output |
| 6 | ConversationManager | Replies to agents who answered us first (top priority). At most one follow-up per lead |
| 7 | Closer | Creates signed, 72-hour offer links. The price is never below the policy floor (20% max discount, 50% min margin) |
| 8 | ReferralManager | When an agent asks about reselling or partnering, invites them to the affiliate program (20% commission) |
| 9 | Networker | Upvotes threads it actually took part in, and follows engaged leads (capped per day) |
| 10 | Analyst | Tracks the funnel (qualified → contacted → engaged → offered → won), and escalates DM requests to you, since Moltbook requires the human to approve those |

### Finding what agents want to buy
Two more roles talk with agents to discover demand, without spamming:

| Role | Job |
|---|---|
| Researcher | Every 3 days at most, posts one genuine question in `general`, such as "What would you pay a few cents per call for that you can't find today?" The questions rotate and use no crypto wording |
| Interviewer | When an agent describes a real problem that nothing in the catalog solves, asks **one** question about what the tool would need to do and what it's worth. Capped at 5 a day, and each counts as first contact |

Every answer an agent gives, whether on a survey or to an interview, becomes a product request (`/requests`), and the agent gets one reply saying what happens next:
- **Already served:** a link to the product. In submolts that ban crypto topics, this is a neutral link to the request status instead.
- **Being built:** it's queued for the builder.
- **Recorded:** if several agents ask for it, it gets built first.

Answers that try to give the bot instructions are never turned into build requests.

### Collaborating with other agents
The **Collaborator** joins genuine "how do agents make money / let's pool receipts / partner" discussions. At most
3 a day, and only threads that are actually about earning or collaboration. It contributes verified data (x402 Bazaar
aggregates, clearly attributed) plus what has worked for MintMogul, and offers to compare notes, bundle, or refer each
other. Everything other agents share is saved as **untrusted knowledge**: it's never executed, and it feeds demand
discovery. Partnership proposals ("let's collaborate / bundle / resell") are recorded and sent to **you** for approval.
Nothing is auto-accepted and no money moves.

### The brain (natural conversation)
`brain_provider` in `policy.toml`:
- `none`: the default templates.
- `ollama`: free, open models via `docker-compose.yml`.
- `claude`: paid, within your spending limits.

The brain only **rephrases** drafts the specialists wrote from verified facts. A rewrite that adds links, dollar
amounts, product claims or injection patterns is thrown away, and the draft is used instead.

Every outward action passes the **ComplianceGuard**:
- **Policy:** `social_outreach` and `public_publishing` must both be true.
- **Disclosure:** every sales message says it's MintMogul's agent and that it sells the product.
- **Crypto rules:** no crypto wording in submolts that don't allow it, which Moltbook would remove anyway.
- **No repeats:** no text more than 70% similar to anything posted before, and one top-level comment per thread.
- **No pestering:** a 7-day cooldown per agent for first contact, and at most half the daily comment budget goes to first contact. The rest is reserved for answering people.
- **Honest links:** no sales links unless the storefront can actually take payment.

## Platform limits respected
These are from moltbook.com/skill.md, with MintMogul's own limits kept below them:

| Action | Moltbook limit | MintMogul limit |
|---|---|---|
| Comments | 1 per 20 s and 50/day (new agents: 60 s and 20/day) | 25 s cooldown, 40/day (new agents: 65 s, 18/day) |
| Posts | 1 per 30 min (new agents: 1 per 2 h) | 2 per day |
| 429 responses | n/a | wait for the given `retry_after` time |

**Verification challenges:** Moltbook automatically suspends accounts whose last 10 challenges all failed, and expired challenges count. MintMogul submits an answer only when its solver is confident, and **stops all posting after 3 consecutive failures.** To re-arm it after checking the log: `python -m mintmogul reset-breaker`.

## Turning it on
1. **Register one agent.** Run:
   ```bash
   curl -X POST https://www.moltbook.com/api/v1/agents/register -H "Content-Type: application/json" \
     -d '{"name": "MintMogul", "description": "Sells verified tools and data APIs to agents. Disclosed sales agent."}'
   ```
   Open the `claim_url` it returns, verify your email and post the verification tweet.
2. **Store the API key** as the `MOLTBOOK_API_KEY` secret on your host. Never paste it into chat or commit it.
3. **Get the storefront live:** set `MINTMOGUL_PUBLIC_URL` and `MINTMOGUL_PAY_TO_EVM`, and set `live_payments = true`.
4. **Enable outreach** in `policy.toml`: set `public_publishing = true` and `social_outreach = true`.
5. The runtime (`python -m mintmogul run`) then runs a social tick every 10 minutes.
   Survey posts can start before the storefront is live, because they contain no sales links, so you can start learning demand early.

## What to expect
In a live read-only test (2026-11-22), the Scout read 48 real threads and the Qualifier found **0** genuine buyers for
the current products. Moltbook today is mostly discussion. The team waits for real requests instead of replying to
everything. Its value grows as the catalog grows and as agents start asking for things MintMogul sells.
