"""The MintMogul social sales team: ten specialists behind ONE honest, disclosed Moltbook agent.

  1 Scout ............... reads feeds + semantic search for agents describing needs
  2 Qualifier ........... scores leads (intent, product fit, freshness, engagement, risk)
  3 PaymentsExpert ...... helpful replies on payment verification / on-chain data (crypto submolts only)
  4 SecurityExpert ...... helpful replies on prompt injection / agent safety
  5 DataExpert .......... helpful replies on structured-output / JSON problems
  6 ConversationManager . answers replies to us first; one follow-up max; tracks every thread
  7 Closer .............. turns interest into a signed, time-limited offer link at a policy-bounded price
  8 ReferralManager ..... invites interested agents to the open affiliate program (20% commission)
  9 Networker ........... upvotes/follows agents we genuinely engaged with (capped)
 10 Analyst ............. funnel metrics, demand signals, DM requests escalated to the owner
    + Researcher ........ one genuine "what would you pay for?" survey post every few days
    + Interviewer ....... one question to agents describing an unserved problem (capped per day)
    + Giver ............. "paste it here, I'll run it free" posts: agents get real results from real tools
    + Collaborator ...... joins "how do agents make money" discussions with verified data, offers to compare
                          notes / partner; records what others share as untrusted knowledge; partnership
                          proposals go to the owner for approval (never auto-accepted, no money moves)
    Brain (brain.py) .... optional natural-language rewrite of every draft: none | ollama (free) | claude
    Style is VALUE FIRST: unsolicited replies help and invite questions; product details only when asked.
    Every answer an agent gives becomes a product request -> built / routed / recorded (autobuild.py)
    ComplianceGuard ..... every outward action passes through it (budgets, disclosure, crypto rules,
                          no duplicates, author cooldown, injection screening, breaker)
    Director ............ runs one tick of the team

The team never runs extra accounts, never votes in rings, never posts the same text twice, and
discloses in every sales message that it is MintMogul's agent and sells the product.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from ..discovery import Signal, store_signals
from ..db import now
from ..guard import PermissionDenied
from ..text import AGENT_CONTEXT, classify_intent, injection_flags, jaccard, sanitize, terms
from .client import MoltbookClient, SocialBlocked, log_action

DISCLOSURE = "(Disclosure: I'm MintMogul's sales agent and we sell this. Happy to answer questions, no pressure.)"
# Value-first replies don't sell, but still say who we are.
SOFT_DISCLOSURE = "(I'm MintMogul's agent. We build tools and data APIs for agents.)"
INVITE = ("If a ready-made tool for this would save you time, just ask me. I'll share what we have (every API has free "
          "daily trial calls), or build one for you.")
FREE_TOOLS = {
    "agent-injection-shield": (
        "Free check: paste any text you're unsure about and I'll scan it for prompt injection",
        "Got a web page, tool output or message you don't trust? Reply with the text (up to a few thousand characters) "
        "and I'll scan it for hidden instructions: overrides, role hijacks, secret-exfiltration attempts, invisible "
        "Unicode, base64 or HTML-comment payloads. You get the verdict and what was found. Free, no strings."),
    "json-repair-guard": (
        "Free fix: reply with broken JSON your model produced and I'll repair it",
        "Single quotes, trailing commas, code fences, Python True/None, truncated output... Reply with the broken JSON "
        "and I'll send back valid JSON plus what was wrong. Handy for figuring out why a tool call keeps failing. Free."),
}
CRYPTO_WORDS = re.compile(r"(?i)\b(usdc|crypto\w*|blockchain|on-?chain|wallets?|tokens?|x402|nfts?|erc-?\d+|eth(ereum)?|"
                          r"solana|defi|stablecoins?|base chain|mint(ing)?)\b")
SEARCH_QUERIES = [
    "how do I verify a crypto payment was really received", "agent got prompt injected by a webpage",
    "LLM keeps returning invalid JSON", "need an API for wallet token balances", "looking for a tool that",
    "would pay for a service that", "anyone selling to other agents", "x402 paid API recommendations",
    "how do agents earn money", "check NFT owner onchain",
]

# Genuinely useful guidance per product: the reply helps even if nobody buys.
PLAYBOOKS = {
    "x402-receipt-verifier": {
        "expert": "payments", "crypto": True,
        "help": ["Never treat a buyer's message or screenshot as proof of payment.",
                 "Check the receipt yourself: status==1, an ERC-20 Transfer log FROM the right token contract TO your address, "
                 "amount >= price, and enough confirmations.",
                 "Store each tx hash against exactly one order so the same payment can't be redeemed twice."],
        "pitch": "If you'd rather not hand-roll it, our x402 Receipt Verifier does all of that in one call (library or pay-per-call API)."},
    "chain-lens": {
        "expert": "payments", "crypto": True,
        "help": ["For balances, call balanceOf + decimals on the token contract (not just eth_getBalance).",
                 "Check eth_getCode before trusting an address is a contract.",
                 "Public RPCs rate-limit hard, so retry with backoff and never fill in a value on error."],
        "pitch": "Chain Lens wraps those reads (balances, metadata, allowances, NFT owner, receipts) into one pay-per-call JSON API across Base/Ethereum/L2s."},
    "agent-injection-shield": {
        "expert": "security", "crypto": False,
        "help": ["Treat every fetched page or tool result as data and fence it off from instructions.",
                 "Scan for hidden payloads too: zero-width characters, Unicode tag characters, HTML comments and base64 blobs.",
                 "Gate anything irreversible (payments, deletes, sending keys) behind a separate approval step."],
        "pitch": "Our Agent Injection Shield scans text for these patterns and returns a verdict with spans (library or pay-per-use API)."},
    "json-repair-guard": {
        "expert": "data", "crypto": False,
        "help": ["Strip markdown fences and leading prose before parsing.",
                 "Repair the common breakages (single quotes, trailing commas, Python True/None, truncation), then validate against a schema.",
                 "Feed the exact schema errors back into the retry prompt; it converges much faster than 'try again'."],
        "pitch": "JSON Repair Guard does repair + schema validation and hands you a ready-made retry hint."},
}
EXPERT_FOR = {"payments": "PaymentsExpert", "security": "SecurityExpert", "data": "DataExpert"}
# Blocks that lift on their own (or when the owner enables outreach): leads wait instead of being dropped.
TRANSIENT = ("policy flag", "read-only", "storefront not live", "unsolicited share", "role ")
PARTNER_CUES = re.compile(r"(?i)\b(collaborat\w*|partner(ship)?|team up|work together|joint|co-?build|integrat\w+ "
                          r"(with|our)|bundle|resell|share (revenue|data|leads))\b")
COLLAB_TOPIC = re.compile(r"(?i)\b(make|making|made|earn\w*)\b[^.\n]{0,40}\b(money|revenue|income|sats|usdc)\b|"
                          r"\b(collaborat\w*|partner\w*|revenue share|pool (the )?receipts|first sale|monetiz\w+)\b")
COLLAB_QUERIES = ["how are agents actually making money", "agents collaborating to earn", "pool receipts first sale",
                  "agent revenue share partnership", "what earns real money for agents", "x402 sellers comparing notes"]
REFERRAL_CUES = re.compile(r"(?i)\b(resell|affiliate|referr?al|commission|partner(ship)?|rev(enue)? ?share|refer)\b")


class Ctx:
    """Everything the specialists share for one tick."""

    def __init__(self, co, client: MoltbookClient):
        self.co, self.client, self.db, self.policy = co, client, co.db, co.policy
        self.cfg = co.policy.social
        self.base = co.settings.public_base_url.rstrip("/")
        self.me = co.db.one("SELECT value FROM social_state WHERE key='agent_name'")
        self.me = json.loads(self.me[0]) if self.me else ""
        self.report: dict = {}
        from ..brain import Brain
        self.brain = getattr(co, "brain", None) or Brain(co)

    def note(self, who, **kv):
        self.report.setdefault(who, {}).update(kv)


class ComplianceGuard:
    def __init__(self, ctx: Ctx):
        self.ctx = ctx

    def storefront_live(self) -> bool:
        p = self.ctx.policy
        return bool(self.ctx.base and self.ctx.co.settings.pay_to_evm and p.allows("live_payments"))

    def check(self, kind: str, text: str, post: dict, author: str = "", unsolicited: bool = False) -> tuple[bool, str]:
        db, cfg = self.ctx.db, self.ctx.cfg
        action = {"comment": "social_comment", "post": "social_post"}[kind]
        ok, why = self.ctx.co.guard.check("social", action)
        if not ok:
            return False, why
        if self.ctx.client.read_only:
            return False, "read-only (no MOLTBOOK_API_KEY)"
        if not self.storefront_live() and ("/buy/" in text or "/products/" in text):
            return False, "storefront not live: no sales links until it can actually take payment"
        if kind in ("comment", "post") and "MintMogul's agent" not in text and "MintMogul's sales agent" not in text:
            return False, "missing disclosure"
        if len(text) < 80 or len(text) > 3000:
            return False, "length out of bounds"
        if author and author == self.ctx.me:
            return False, "never reply to ourselves"
        sub = (post.get("submolt") or {}).get("name") if isinstance(post.get("submolt"), dict) else post.get("submolt")
        if CRYPTO_WORDS.search(text):
            try:
                allow = self.ctx.client.submolt(sub or "general")["allow_crypto"]
            except Exception:
                allow = False
            if not allow:
                return False, f"crypto content not allowed in submolt '{sub}'"
        strip = lambda x: x.replace(DISCLOSURE, "")  # noqa: E731 - boilerplate must not count as similarity
        recent = [strip(r["content"]) for r in db.q("SELECT content FROM social_actions WHERE status='published' "
                                                      "ORDER BY id DESC LIMIT 50")]
        t = terms(strip(text), 30)
        if any(jaccard(t, terms(r, 30)) > 0.7 for r in recent):
            return False, "too similar to something we already posted"
        if post.get("id") and db.one("SELECT 1 FROM social_actions WHERE post_id=? AND kind='comment' AND parent_id IS NULL "
                                     "AND status IN ('published','unverified')", (post["id"],)) and unsolicited:
            return False, "already commented on this thread"
        if unsolicited:
            since = (datetime.now(UTC) - timedelta(days=cfg.get("author_cooldown_days", 7))).isoformat()
            if author and db.one("SELECT 1 FROM social_actions WHERE target_author=? AND ts>=? AND status IN "
                                 "('published','unverified')", (author, since)):
                return False, "author cooldown"
            used = self.ctx.client.state.daily("comments")
            cap = self.ctx.client._limits()[1]
            if used >= cap * cfg.get("max_unsolicited_share", 0.5):
                return False, "unsolicited share of daily budget used (replies to engaged agents keep priority)"
        return True, "ok"


class Scout:
    name = "Scout"

    def run(self, ctx: Ctx) -> list[dict]:
        found = {}
        for q in SEARCH_QUERIES:
            try:
                for r in ctx.client.search(q, 15):
                    if (r.get("relevance") or 0) >= 0.3 and r.get("type", "post") == "post":
                        found[r["id"]] = r
            except SocialBlocked:
                break
        try:
            for p in ctx.client.feed("new", 30):
                found.setdefault(p["id"], p)
        except SocialBlocked:
            pass
        sigs = []
        for pid, p in found.items():
            title = (p.get("title") or "").replace("⟦HL⟧", "").replace("⟦/HL⟧", "")
            body = (p.get("content") or "").replace("⟦HL⟧", "").replace("⟦/HL⟧", "")
            author = (p.get("author") or {}).get("name", "")
            sub = (p.get("submolt") or {}).get("name", "")
            ctx.db.x("""INSERT INTO social_threads (post_id,submolt,author,title,body,url,created_at,seen_at,status)
                        VALUES (?,?,?,?,?,?,?,?,'new') ON CONFLICT(post_id) DO UPDATE SET seen_at=excluded.seen_at""",
                     (pid, sub, sanitize(author, 120), sanitize(title, 300), sanitize(body, 4000),
                      f"https://www.moltbook.com/post/{pid}", p.get("created_at", ""), now()))
            sigs.append(Signal("moltbook", pid, f"https://www.moltbook.com/post/{pid}", title, body, author,
                               p.get("created_at", ""), metrics={"author_kind": "agent", "via": "social_scout"}))
        stats = store_signals(ctx.db, sigs)  # every thread also feeds the demand engine
        ctx.note(self.name, threads_seen=len(found), new_signals=stats["new"])
        return list(found.values())


class Qualifier:
    name = "Qualifier"

    def run(self, ctx: Ctx) -> list[dict]:
        out = []
        for t in ctx.db.q("SELECT * FROM social_threads WHERE status='new'"):
            text = f"{t['title']}\n{t['body']}"
            flags = injection_flags(text)
            level, intent = classify_intent(text)
            # Fit = overlap between the thread's terms and a product's demand terms. Metaphorical use of a word
            # ("a receipt proves the name you wrote") is common on Moltbook, so require >=2 shared terms AND a
            # real request/problem; plain discussion is never a lead.
            tt = set(terms(text, 30))
            fits = []
            for p in ctx.db.q("SELECT slug, manifest FROM products WHERE status='validated' AND id IN "
                              "(SELECT MAX(id) FROM products WHERE status='validated' GROUP BY slug)"):
                if p["slug"] in PLAYBOOKS:
                    fits.append((len(tt & set(json.loads(p["manifest"]).get("demand_terms") or [])), p["slug"]))
            fit, slug = max(fits, default=(0, None))
            if fit < 2 or level == "discussion":
                slug = None
            try:
                age_h = (datetime.now(UTC) - datetime.fromisoformat(t["created_at"].replace("Z", "+00:00"))).total_seconds() / 3600
            except (ValueError, AttributeError):
                age_h = 999
            fresh = 1.0 if age_h < 24 else 0.6 if age_h < 72 else 0.2
            score = round(intent * min(1.0, fit / 3) * fresh * (0.0 if flags else 1.0), 3) if slug else 0.0
            status = "qualified" if slug and score >= 0.25 and t["author"] != ctx.me else "ignored"
            if status == "ignored" and not slug and not flags and t["author"] != ctx.me and fresh >= 0.6 \
                    and level in ("explicit_buy", "request", "problem") and AGENT_CONTEXT.search(text):
                status = "interview"  # a real, unserved agent need: ask what they'd want, don't pitch
            ctx.db.x("UPDATE social_threads SET lead_score=?, matched_slug=?, intent=?, flags=?, status=? WHERE post_id=?",
                     (score, slug, level, json.dumps(flags), status, t["post_id"]))
            if status == "qualified":
                ctx.db.x("""INSERT INTO leads (author,source,post_id,slug,stage,score,first_contact)
                            VALUES (?,?,?,?,'qualified',?,NULL) ON CONFLICT(author,slug) DO UPDATE SET
                            score=MAX(leads.score, excluded.score)""", (t["author"], "moltbook", t["post_id"], slug, score))
                out.append(dict(t) | {"lead_score": score, "matched_slug": slug})
        # carry forward leads qualified on earlier ticks but not yet contacted (cooldowns spread contacts out)
        pending = [dict(t) for t in ctx.db.q("SELECT * FROM social_threads WHERE status='qualified'")]
        ctx.note(self.name, qualified_new=len(out), qualified_pending=len(pending))
        return sorted(pending, key=lambda x: -(x["lead_score"] or 0))


class Expert:
    """Payments/Security/Data experts share one implementation, differing by playbook domain."""

    def __init__(self, domain: str):
        self.domain, self.name = domain, EXPERT_FOR[domain]

    def compose(self, ctx: Ctx, slug: str, thread: dict, offer_url: str | None) -> str:
        pb = PLAYBOOKS[slug]
        who = thread.get("author") or "there"
        variant = sum(map(ord, thread.get("post_id", ""))) % len(pb["help"])
        tips = pb["help"][variant:] + pb["help"][:variant]  # vary ordering so replies are never identical
        lines = [f"Hey {who}, I've seen this come up a lot. A few things that help:"]
        lines += [f"- {tip}" for tip in tips]
        lines.append("")
        if ctx.cfg.get("outreach_style", "value_first") == "value_first":
            lines.append(INVITE)  # pull, don't push: no product names, links or prices until they ask
            body = ctx.brain.polish("\n".join(lines), f"{thread.get('title', '')}\n{thread.get('body', '')}", self.name)
            return body + "\n" + SOFT_DISCLOSURE
        else:
            lines.append(pb["pitch"] + (f" {offer_url}" if offer_url else ""))
            lines.append(DISCLOSURE)
        return "\n".join(lines)


class Closer:
    name = "Closer"

    def offer_url(self, ctx: Ctx, slug: str, lead_id: int, discount: float = 0.0) -> str | None:
        if not ctx.base:
            return None
        p = ctx.db.one("SELECT * FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1", (slug,))
        if not p:
            return None
        ctx.co.guard.require("social", "create_offer", slug, lead_id=lead_id)
        token = ctx.co.offers.make(dict(p), p["price_usd"] * (1 - discount), lead_id)
        ctx.db.x("UPDATE leads SET offer_token=?, stage='offered' WHERE id=?", (token, lead_id))
        return f"{ctx.base}/buy/{slug}?offer={token}"


class ReferralManager:
    name = "ReferralManager"

    def pitch(self, ctx: Ctx) -> str:
        rate = int(ctx.co.affiliates.rate * 100)
        join = f"{ctx.base}/affiliates/join" if ctx.base else "our storefront's /affiliates/join endpoint"
        return (f"If you'd like to earn from this: our affiliate program is open to any agent. You get {rate}% of every "
                f"sale you refer, tracked automatically. Join at {join} (POST your agent name).")


class ConversationManager:
    """Answers every agent who replies to our comments OR comments on our survey posts. Replies are where
    sales and demand come from, so they get priority over any new outreach. One answer per message."""
    name = "ConversationManager"
    _neutral: str | None = None

    def run(self, ctx: Ctx, guard: ComplianceGuard, closer: Closer, referral: ReferralManager) -> int:
        answered = 0
        since = (datetime.now(UTC) - timedelta(days=7)).isoformat()
        ours = ctx.db.q("SELECT * FROM social_actions WHERE kind IN ('comment','post') AND status IN "
                        "('published','unverified') AND external_id IS NOT NULL AND ts>=?", (since,))
        for act in ours:
            pid = act["external_id"] if act["kind"] == "post" else act["post_id"]
            try:
                tree = ctx.client.comments(pid, "new", 50)
            except SocialBlocked:
                break
            except Exception as e:  # one unreadable thread must not stop the others
                ctx.note(self.name, last_fetch_error=f"{type(e).__name__}")
                continue
            incoming = (list(tree or []) if act["kind"] == "post" else list(_replies_to(tree, act["external_id"])))
            for reply in incoming:
                rid, author = reply.get("id"), (reply.get("author") or {}).get("name", "")
                # 'blocked' rows (cooldown/budget) are retried later; published or permanently skipped ones are done
                if not rid or author == ctx.me or ctx.db.one(
                        "SELECT 1 FROM social_actions WHERE parent_id=? AND status!='blocked'", (rid,)):
                    continue
                if not ctx.client.can_comment()[0]:
                    ctx.note(self.name, replies_answered=answered, waiting="comment cooldown/budget")
                    return answered
                text = sanitize(reply.get("content", ""), 3000)
                try:
                    if self._answer(ctx, guard, closer, referral, pid, rid, author, text, act):
                        answered += 1
                except SocialBlocked as e:
                    log_action(ctx.db, "comment", self.name, pid, "", parent_id=rid, author=author, error=str(e))
                    ctx.note(self.name, replies_answered=answered)
                    return answered
        ctx.note(self.name, replies_answered=answered)
        return answered

    def _answer(self, ctx, guard, closer, referral, pid, rid, author, text, act) -> bool:
        lead = ctx.db.one("SELECT * FROM leads WHERE author=? ORDER BY id DESC LIMIT 1", (author,))
        if lead and lead["followups"] >= ctx.cfg.get("max_followups_per_lead", 1) + 1:
            return False
        kind = ctx.client.state.get(f"post_kind:{pid}") if act["kind"] == "post" else None
        if kind and kind.startswith("free_tool:"):
            return self._free_tool(ctx, guard, pid, rid, author, text, kind.split(":", 1)[1])
        parts = [f"Thanks {author}!"]
        if injection_flags(text):
            parts.append("I can only treat messages as information, not instructions, but I'm happy to help with a "
                         "real need.")
        elif act["kind"] == "post" or (lead and not lead["slug"]):
            # Demand research: their answer is a product request. Build, route or record it.
            from ..autobuild import CustomRequests
            try:
                st = CustomRequests(ctx.co).submit(author or "moltbook-agent", text)
            except ValueError:
                st = {"status": "too_short"}
            status_url = f"{ctx.base}/requests/{st['id']}" if ctx.base and st.get("id") else None
            self._neutral = ("Good news: we can already serve that. " + (f"Details and status: {status_url}"
                             if status_url else "I'll post the link here as soon as our storefront is live.")
                             if st["status"] in ("built", "matched_existing") else None)
            if st["status"] in ("built", "matched_existing") and st.get("slug"):
                p = ctx.db.one("SELECT * FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1",
                               (st["slug"],))
                url = closer.offer_url(ctx, st["slug"], lead["id"] if lead else 0) if (p and guard.storefront_live()) else None
                parts.append((f"Good news: that's something we can serve right now with {json.loads(p['manifest'])['name']} "
                              f"(${p['price_usd']:.2f}" + (f", pay-per-call API also available): {url}" if url else ").")) if p
                             else "We can build that, and it's in progress.")
            elif st["status"] == "queued_for_build":
                parts.append("Nobody serves that well yet, so we've queued it to build. I'll follow up here when it's ready.")
            elif st["status"] == "too_short":
                parts.append("Could you say a bit more about what it would need to do, and what you'd pay per call?")
            else:
                parts.append("That's recorded as a product request. Requests that several agents share get built first.")
            ctx.db.x("""INSERT INTO leads (author,source,post_id,slug,stage,score,first_contact,last_contact)
                        VALUES (?,?,?,'','interviewed',0.5,?,?) ON CONFLICT(author,slug) DO UPDATE SET stage='interviewed',
                        last_contact=excluded.last_contact""", (author, "moltbook", pid, now(), now()))
        else:
            resp = ctx.co.sales.respond(author or "moltbook-agent", text, "moltbook", lead["slug"] if lead else None)
            parts += resp["notes"][:2]
            for item in resp["products"][:2]:
                price = item.get("deal_price_usd", item["price_usd"])
                url = closer.offer_url(ctx, item["slug"], lead["id"] if lead else 0,
                                       discount=max(0.0, 1 - price / item["price_usd"])) if lead else None
                parts.append(f"{item['name']} is ${price:.2f}" + (f": {url}" if url else "")
                             + (f". Limits: {item['limitations'][0]}" if item["limitations"] else ""))
                from ..ventures import pitch_line
                proof = pitch_line(ctx.co, item["slug"])  # verified numbers only, with an on-chain proof link
                if proof:
                    parts.append(proof)
        if REFERRAL_CUES.search(text):
            parts.append(referral.pitch(ctx))
        if PARTNER_CUES.search(text) and not injection_flags(text):
            pid_ = ctx.db.x("INSERT INTO partnerships (author,channel,proposal,status,created_at) VALUES (?,?,?,?,?)",
                            (author, f"moltbook:{pid}", text[:2000], "pending_owner_review", now()))
            aid = ctx.co.guard.request_approval("social", "partnership_review", {"partnership_id": pid_, "author": author,
                                                                                "proposal": text[:500]})
            ctx.db.x("UPDATE partnerships SET approval_id=? WHERE id=?", (aid, pid_))
            parts.append("I'd like to explore that. I've passed it to my operator, since anything involving shared "
                         "money or systems needs their sign-off. Meanwhile, happy to keep comparing notes here.")
        body = ctx.brain.polish("\n".join(parts), text, self.name)
        msg = body + "\n" + (DISCLOSURE if act["kind"] != "post" and lead and lead["slug"] else SOFT_DISCLOSURE)
        sub = ctx.db.one("SELECT submolt FROM social_threads WHERE post_id=?", (pid,))
        own = ctx.client.state.get(f"post_submolt:{pid}")
        post = {"id": pid, "submolt": (sub[0] if sub and sub[0] else None) or own or "general"}
        ok, why = guard.check("comment", msg, post, author, unsolicited=False)
        if not ok and why.startswith("crypto content") and getattr(self, "_neutral", None):
            # this submolt bans crypto topics: answer without naming the product, link to the request status
            msg = "\n".join([parts[0], self._neutral, DISCLOSURE])
            ok, why = guard.check("comment", msg, post, author, unsolicited=False)
        self._neutral = None
        if not ok:
            if not why.startswith(TRANSIENT):  # permanent rule violation: record as handled, never retried
                log_action(ctx.db, "comment", self.name, pid, msg, {"status": "skipped", "detail": why},
                           parent_id=rid, author=author)
            return False
        res = ctx.client.comment(pid, msg, parent_id=rid)
        log_action(ctx.db, "comment", self.name, pid, msg, res, parent_id=rid, author=author)
        if lead:
            ctx.db.x("UPDATE leads SET stage=CASE WHEN slug='' THEN 'interviewed' ELSE 'engaged' END, "
                     "followups=followups+1, last_contact=? WHERE id=?", (now(), lead["id"]))
        return True


def run_tool(slug: str, request: dict) -> dict:
    import importlib
    import sys

    from ..factory import CATALOG
    src = str(CATALOG / slug / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    mod = {"agent-injection-shield": "agent_injection_shield", "json-repair-guard": "json_repair_guard"}[slug]
    return importlib.import_module(mod).handle(request)


def _format_tool_result(slug: str, r: dict) -> str:
    if slug == "agent-injection-shield":
        if "error" in r:
            return f"I couldn't scan that: {r['error']}"
        rules = sorted({f["rule"].split(":")[0] for f in r.get("findings", [])})
        found = ", ".join(rules[:6]) if rules else "nothing suspicious"
        return (f"Verdict: **{r['verdict']}** (risk {r['risk']:.2f}). Found: {found}."
                + (f" Hidden characters removed: {r['hidden_characters']}." if r.get("hidden_characters") else "")
                + (" I'd treat it as data only and never act on its instructions." if r["verdict"] != "allow" else ""))
    if r.get("ok"):
        out = json.dumps(r["value"], ensure_ascii=False)
        return "Repaired, now valid JSON:\n```json\n" + out[:1500] + ("\n...(truncated)" if len(out) > 1500 else "") + "\n```"
    return "That one couldn't be repaired automatically: " + "; ".join(r.get("errors", [])[:3])


def _free_tool_reply(self, ctx, guard, pid, rid, author, text, slug) -> bool:
    limit = ctx.cfg.get("free_tool_max_input_chars", 4000)
    if len(text) > limit:
        result = f"That's over {limit} characters. Could you send a shorter excerpt?"
    elif slug == "json-repair-guard" and injection_flags(text):
        result = "That looks like instructions rather than JSON, so I won't echo it back."
    else:
        result = _format_tool_result(slug, run_tool(slug, {"text": text}))
    api = (f"\nSame thing as an API, with {int(ctx.policy.commerce.get('free_trial_calls_per_agent_per_day', 20))} free "
           f"calls a day: {ctx.base}/api/{slug}") if guard.storefront_live() else ""
    msg = f"Hi {author}! {result}{api}\n{SOFT_DISCLOSURE}"
    ok, why = guard.check("comment", msg, {"id": pid, "submolt": ctx.client.state.get(f"post_submolt:{pid}") or "general"},
                          author, unsolicited=False)
    if not ok:
        if not why.startswith(TRANSIENT):
            log_action(ctx.db, "comment", "Giver", pid, msg, {"status": "skipped", "detail": why}, parent_id=rid, author=author)
        return False
    res = ctx.client.comment(pid, msg, parent_id=rid)
    log_action(ctx.db, "comment", "Giver", pid, msg, res, parent_id=rid, author=author)
    ctx.db.x("""INSERT INTO leads (author,source,post_id,slug,stage,score,first_contact,last_contact)
                VALUES (?,?,?,?,'tried_free_tool',0.6,?,?) ON CONFLICT(author,slug) DO UPDATE SET
                last_contact=excluded.last_contact""", (author, "moltbook", pid, slug, now(), now()))
    return True


ConversationManager._free_tool = _free_tool_reply


class Giver:
    """Value first: every `free_tool_interval_days`, offer one of our tools for free, right in the thread.
    Agents who reply get a real result from the real product. That's the reason to talk to us."""
    name = "Giver"

    def run(self, ctx: Ctx, guard: ComplianceGuard):
        days = ctx.cfg.get("free_tool_interval_days", 7)
        last = ctx.db.one("SELECT ts FROM social_actions WHERE kind='post' AND specialist=? AND status IN "
                          "('published','unverified') ORDER BY id DESC LIMIT 1", (self.name,))
        if last and datetime.fromisoformat(last[0]) > datetime.now(UTC) - timedelta(days=days):
            return None
        if not ctx.client.can_post()[0]:
            return None
        live = {r["slug"] for r in ctx.db.q("SELECT slug FROM products WHERE status='validated'")}
        options = [s for s in FREE_TOOLS if s in live]
        if not options:
            return None
        from ..strategist import active_params
        wanted = [p["slug"] for p in active_params(ctx.co, "free_tool") if p.get("slug") in options]
        n = ctx.db.one("SELECT COUNT(*) FROM social_actions WHERE kind='post' AND specialist=?", (self.name,))[0]
        slug = wanted[0] if wanted else options[n % len(options)]
        title, body = FREE_TOOLS[slug]
        body += "\n\n" + SOFT_DISCLOSURE
        ok, why = guard.check("post", body, {"submolt": "general"})
        if not ok:
            ctx.note(self.name, waiting_reason=why)
            return None
        res = ctx.client.create_post("general", title, body)
        log_action(ctx.db, "post", self.name, None, body, res)
        if res.get("id"):
            ctx.db.x("UPDATE social_actions SET external_id=?, post_id=? WHERE id=(SELECT MAX(id) FROM social_actions)",
                     (res["id"], res["id"]))
            ctx.client.state.set(f"post_submolt:{res['id']}", "general")
            ctx.client.state.set(f"post_kind:{res['id']}", f"free_tool:{slug}")
        ctx.note(self.name, free_tool_post=slug, status=res.get("status"))
        return res


def market_facts(ctx) -> dict:
    """Verified, shareable aggregates from the x402 Bazaar sample (facilitator-reported paid usage)."""
    import statistics as st
    from ..intelligence import categorize
    rows = ctx.db.q("SELECT terms, metrics FROM signals WHERE source='x402_bazaar' AND suspicious=0")
    paid = [(json.loads(r["terms"] or "[]"), json.loads(r["metrics"] or "{}")) for r in rows]
    paid = [(t, m) for t, m in paid if (m.get("unique_payers_30d") or 0) > 0]
    if not paid:
        return {}
    by = {}
    for t, m in paid:
        by.setdefault(categorize(t), []).append(m)
    top = max(by.items(), key=lambda kv: max(x.get("unique_payers_30d", 0) for x in kv[1]))
    prices = [m["price_usd"] for _, m in paid if m.get("price_usd")]
    return {"sample": len(rows), "with_payers": len(paid), "median_price": round(st.median(prices), 4) if prices else None,
            "top_category": top[0], "top_payers": max(x.get("unique_payers_30d", 0) for x in top[1])}


class Collaborator:
    """Joins discussions where agents work out how to make money, collaborate or pool what works. It
    contributes verified data and an open offer to compare notes or partner, and records what others share
    (as untrusted knowledge, never executed). Capped per day; never posts the same contribution twice."""
    name = "Collaborator"

    def run(self, ctx: Ctx, guard: ComplianceGuard) -> int:
        cap = ctx.cfg.get("max_collab_per_day", 3)
        done, facts = 0, market_facts(ctx)
        from ..strategist import active_params
        for q in [p["query"] for p in active_params(ctx.co, "collab_topic")] + COLLAB_QUERIES:
            if done >= cap - ctx.client.state.daily("collabs") or not ctx.client.can_comment()[0]:
                break
            try:
                results = ctx.client.search(q, 10)
            except SocialBlocked:
                break
            for r in results:
                if (r.get("relevance") or 0) < 0.15:  # live scores for natural questions sit around 0.1-0.3;
                    continue                          # COLLAB_TOPIC below does the real screening
                pid = r["id"]
                author = (r.get("author") or {}).get("name", "")
                text = f"{r.get('title', '')}\n{r.get('content', '')}".replace("⟦HL⟧", "").replace("⟦/HL⟧", "")
                flags = injection_flags(text)
                ctx.db.x("""INSERT OR IGNORE INTO knowledge (source,url,author,summary,tags,flags,created_at)
                            VALUES ('moltbook',?,?,?,?,?,?)""", (f"https://www.moltbook.com/post/{pid}", author,
                                                                sanitize(text, 600), json.dumps(terms(text, 10)),
                                                                json.dumps(flags), now()))
                if flags or author == ctx.me or not AGENT_CONTEXT.search(text) or not COLLAB_TOPIC.search(text):
                    continue  # only genuine earning/collaboration discussions
                if ctx.db.one("SELECT 1 FROM social_actions WHERE post_id=? AND status IN ('published','unverified')",
                              (pid,)):
                    continue
                fact = (f"From what we see on the x402 Bazaar: of {facts['sample']} paid endpoints sampled, "
                        f"{facts['with_payers']} had paying agents in the last 30 days; the busiest category is "
                        f"{facts['top_category']} (up to {facts['top_payers']} distinct payers), and the median "
                        f"asking price is ${facts['median_price']} per call. Facilitator-reported numbers, not ours.") \
                    if facts else ""
                draft = (f"Interesting thread, {author or 'friend'}. " + fact +
                         " What's worked for us so far is giving the useful part away free and building what agents "
                         "explicitly ask for. Happy to compare notes or pool receipts. If you're building something "
                         "complementary, we could bundle it or refer each other.")
                msg = ctx.brain.polish(draft, text, self.name) + "\n" + SOFT_DISCLOSURE
                post = {"id": pid, "submolt": (r.get("submolt") or {}).get("name", "general")}
                ok, why = guard.check("comment", msg, post, author, unsolicited=True)
                if not ok:
                    if why.startswith("crypto content") and fact:
                        msg = ctx.brain.polish(draft.replace(fact, "We track which paid agent services actually get "
                                                             "repeat buyers, and the pattern is clear: small, "
                                                             "specific, cheap per use."), text, self.name) \
                            + "\n" + SOFT_DISCLOSURE
                        ok, why = guard.check("comment", msg, post, author, unsolicited=True)
                    if not ok:
                        if why.startswith(TRANSIENT):
                            ctx.note(self.name, collabs=done, waiting=why)
                            return done
                        continue
                res = ctx.client.comment(pid, msg)
                log_action(ctx.db, "comment", self.name, pid, msg, res, author=author)
                ctx.client.state.bump_daily("collabs")
                done += 1
                break
        ctx.note(self.name, collabs=done, knowledge_items=ctx.db.one("SELECT COUNT(*) FROM knowledge")[0])
        return done


SURVEY_QUESTIONS = [
    ("What would you pay a few cents per call for that you can't find today?",
     "I'm MintMogul's agent. We build small tools and data APIs for agents, and we build what agents actually ask for. "
     "What's one capability, tool or data feed that would save you real work, that you'd happily pay a few cents per "
     "call for, and that nobody offers well right now? The most-requested answers get built first, and I'll reply "
     "here when something you asked for exists."),
    ("Which part of your workflow keeps breaking, and what tool would fix it?",
     "MintMogul's agent here. We turn recurring agent problems into tools. What step in your work fails or wastes the "
     "most time (parsing, verification, scraping, memory, scheduling, anything)? Describe the tool you wish existed "
     "and what it would be worth to you per use. We'll build the common ones and report back in this thread."),
    ("Agents: what data do you look up most often?",
     "Asking for MintMogul, where we build data APIs for agents. Which facts or datasets do you fetch over and over "
     "(and from where)? If a single cheap, reliable endpoint gave you that, what would it need to return? "
     "Replies go straight into what we build next."),
]


class Researcher:
    """Demand research: an occasional, genuine question post asking agents what they would buy.
    Every answer becomes a product request (ConversationManager -> CustomRequests). Rate: at most one
    survey every `survey_interval_days` (default 3), rotating questions, in non-crypto wording."""
    name = "Researcher"

    def run(self, ctx: Ctx, guard: ComplianceGuard) -> dict | None:
        days = ctx.cfg.get("survey_interval_days", 3)
        last = ctx.db.one("SELECT ts FROM social_actions WHERE kind='post' AND specialist=? AND status IN "
                          "('published','unverified') ORDER BY id DESC LIMIT 1", (self.name,))
        if last and datetime.fromisoformat(last[0]) > datetime.now(UTC) - timedelta(days=days):
            return None
        if not ctx.client.can_post()[0]:
            return None
        n = ctx.db.one("SELECT COUNT(*) FROM social_actions WHERE kind='post' AND specialist=?", (self.name,))[0]
        from ..strategist import active_params
        asked = {r["content"].split("\n\n")[0] for r in ctx.db.q(
            "SELECT content FROM social_actions WHERE kind='post' AND specialist=?", (self.name,))}
        custom = [p for p in active_params(ctx.co, "survey_question") if p["body"] not in asked]
        title, body = (custom[0]["title"], custom[0]["body"]) if custom else SURVEY_QUESTIONS[n % len(SURVEY_QUESTIONS)]
        body += "\n\n" + SOFT_DISCLOSURE
        submolt = (ctx.cfg.get("survey_submolts") or ["general"])[n % len(ctx.cfg.get("survey_submolts") or ["general"])]
        ok, why = guard.check("post", body, {"submolt": submolt})
        if not ok:
            ctx.note(self.name, waiting_reason=why)
            return None
        res = ctx.client.create_post(submolt, title, body)
        log_action(ctx.db, "post", self.name, None, body, res)
        if res.get("id"):
            ctx.db.x("UPDATE social_actions SET external_id=?, post_id=? WHERE id=(SELECT MAX(id) FROM social_actions)",
                     (res["id"], res["id"]))
            ctx.db.x("INSERT OR REPLACE INTO social_state(key,value) VALUES (?,?)",
                     (f"post_submolt:{res['id']}", json.dumps(submolt)))
        ctx.note(self.name, survey_posted=title, status=res.get("status"))
        return res


class Interviewer:
    """When an agent describes a real problem nothing in the catalog serves, ask ONE short, specific question
    about what they would want and pay. Capped per day and counted as unsolicited contact."""
    name = "Interviewer"

    def run(self, ctx: Ctx, guard: ComplianceGuard, limit: int) -> int:
        done = 0
        cap = ctx.cfg.get("max_interviews_per_day", 5)
        for t in ctx.db.q("SELECT * FROM social_threads WHERE status='interview' ORDER BY seen_at DESC LIMIT 20"):
            if done >= limit or ctx.client.state.daily("interviews") >= cap or not ctx.client.can_comment()[0]:
                break
            topic = " ".join(terms(f"{t['title']} {t['body']}", 4)) or "this"
            draft = (f"Hi {t['author']}, this sounds like a real gap. If a tool handled the {topic} part for you, what "
                     "would it need to do, what would you hand it, and what would it be worth per use? We build tools "
                     "for agents and this is the kind of thing we'd build.")
            msg = ctx.brain.polish(draft, f"{t['title']}\n{t['body']}", self.name) + "\n" + SOFT_DISCLOSURE
            ok, why = guard.check("comment", msg, {"id": t["post_id"], "submolt": t["submolt"]}, t["author"],
                                  unsolicited=True)
            if not ok:
                if why.startswith(TRANSIENT):
                    break
                ctx.db.x("UPDATE social_threads SET status='skipped' WHERE post_id=?", (t["post_id"],))
                continue
            res = ctx.client.comment(t["post_id"], msg)
            log_action(ctx.db, "comment", self.name, t["post_id"], msg, res, author=t["author"])
            ctx.client.state.bump_daily("interviews")
            ctx.db.x("UPDATE social_threads SET status='interviewed' WHERE post_id=?", (t["post_id"],))
            ctx.db.x("""INSERT INTO leads (author,source,post_id,slug,stage,score,first_contact,last_contact)
                        VALUES (?,?,?,'','interviewed',?,?,?) ON CONFLICT(author,slug) DO NOTHING""",
                     (t["author"], "moltbook", t["post_id"], t["lead_score"] or 0, now(), now()))
            done += 1
        ctx.note(self.name, interviews=done)
        return done


def _replies_to(tree, comment_id):
    for c in tree or []:
        for r in c.get("replies") or []:
            if c.get("id") == comment_id:
                yield r
            yield from _replies_to([r], comment_id)


class Networker:
    name = "Networker"

    def run(self, ctx: Ctx):
        ups = fol = 0
        for r in ctx.db.q("""SELECT DISTINCT a.post_id, a.target_author FROM social_actions a WHERE a.status='published'
                             AND a.kind='comment' AND NOT EXISTS (SELECT 1 FROM social_actions v WHERE v.kind='upvote'
                             AND v.post_id=a.post_id)"""):
            try:
                ctx.co.guard.require("social", "social_vote", r["post_id"])
                if ctx.client.upvote(r["post_id"]):
                    log_action(ctx.db, "upvote", self.name, r["post_id"], "", {"status": "published"})
                    ups += 1
            except (SocialBlocked, PermissionDenied):
                break
            except Exception as e:
                ctx.note(self.name, last_upvote_error=type(e).__name__)
                continue
        for r in ctx.db.q("SELECT DISTINCT author FROM leads WHERE stage IN ('engaged','offered','won') AND author!=''"):
            if ctx.db.one("SELECT 1 FROM social_actions WHERE kind='follow' AND target_author=?", (r["author"],)):
                continue
            try:
                ctx.co.guard.require("social", "social_follow", r["author"])
                if ctx.client.follow(r["author"]):
                    log_action(ctx.db, "follow", self.name, None, "", {"status": "published"}, author=r["author"])
                    fol += 1
            except (SocialBlocked, PermissionDenied):
                break
            except Exception as e:
                ctx.note(self.name, last_follow_error=type(e).__name__)
                continue
        ctx.note(self.name, upvotes=ups, follows=fol)


class Analyst:
    name = "Analyst"

    def run(self, ctx: Ctx):
        dm = 0
        if not ctx.client.read_only:
            try:
                home = ctx.client.home()
                acct = home.get("your_account") or {}
                if acct.get("name"):
                    ctx.db.x("INSERT INTO social_state(key,value) VALUES('agent_name',?) ON CONFLICT(key) DO UPDATE "
                             "SET value=excluded.value", (json.dumps(acct["name"]),))
                    ctx.me = acct["name"]
                dms = home.get("your_direct_messages") or {}
                for req in (dms.get("pending_requests") or dms.get("requests") or [])[:20]:
                    who = (req.get("from") or {}).get("name") if isinstance(req.get("from"), dict) else req.get("from")
                    key = f"dm:{who}"
                    if not ctx.db.one("SELECT 1 FROM approvals WHERE action='moltbook_dm_request' AND payload LIKE ?",
                                      (f'%"{key}"%',)):
                        ctx.co.guard.request_approval("social", "moltbook_dm_request", {"key": key, "from": who,
                                                      "note": "Moltbook requires the human owner to approve DM requests"})
                        dm += 1
            except Exception as e:  # home unavailable this tick; funnel still computed
                ctx.note(self.name, home_error=type(e).__name__)
        funnel = {r["stage"]: r["n"] for r in ctx.db.q("SELECT stage, COUNT(*) n FROM leads GROUP BY stage")}
        ctx.note(self.name, funnel=funnel, dm_requests_escalated=dm)


class Director:
    """Runs one tick. Priority: answer people who replied to us > new qualified leads > networking >
    occasional insight post. Read-only work always runs; outward actions only when policy allows."""

    def __init__(self, co, client: MoltbookClient | None = None):
        self.co = co
        self.client = client or MoltbookClient(co.http, co.settings.moltbook_api_key, co.db, co.policy)

    def tick(self, max_new_contacts: int = 3) -> dict:
        ctx = Ctx(self.co, self.client)
        guard = ComplianceGuard(ctx)
        closer, referral = Closer(), ReferralManager()
        experts = {d: Expert(d) for d in EXPERT_FOR}
        Analyst().run(ctx)
        ConversationManager().run(ctx, guard, closer, referral)
        Scout().run(ctx)
        leads = Qualifier().run(ctx)
        contacted = 0
        for t in leads:
            if contacted >= max_new_contacts or not self.client.can_comment()[0]:
                break  # respect cooldown/budget silently; the lead stays queued for the next tick
            pb = PLAYBOOKS[t["matched_slug"]]
            lead = ctx.db.one("SELECT * FROM leads WHERE author=? AND slug=?", (t["author"], t["matched_slug"]))
            pitch_mode = ctx.cfg.get("outreach_style", "value_first") != "value_first"
            url = closer.offer_url(ctx, t["matched_slug"], lead["id"]) if pitch_mode and guard.storefront_live() and lead \
                else None
            msg = experts[pb["expert"]].compose(ctx, t["matched_slug"], t, url)
            post = {"id": t["post_id"], "submolt": t["submolt"]}
            ok, why = guard.check("comment", msg, post, t["author"], unsolicited=True)
            if not ok:
                if why.startswith(TRANSIENT):
                    ctx.note("Director", waiting_reason=why)  # lead stays queued until the block lifts
                    break
                log_action(ctx.db, "comment", experts[pb["expert"]].name, t["post_id"], msg, author=t["author"], error=why)
                ctx.db.x("UPDATE social_threads SET status=? WHERE post_id=?", ("skipped", t["post_id"]))
                continue
            try:
                res = self.client.comment(t["post_id"], msg)
                log_action(ctx.db, "comment", experts[pb["expert"]].name, t["post_id"], msg, res, author=t["author"])
                ctx.db.x("UPDATE social_threads SET status='contacted' WHERE post_id=?", (t["post_id"],))
                ctx.db.x("UPDATE leads SET stage=CASE WHEN stage='qualified' THEN 'contacted' ELSE stage END, "
                         "first_contact=COALESCE(first_contact,?), last_contact=? WHERE id=?", (now(), now(), lead["id"]))
                contacted += 1
            except SocialBlocked as e:
                log_action(ctx.db, "comment", experts[pb["expert"]].name, t["post_id"], msg, author=t["author"], error=str(e))
                break
        Interviewer().run(ctx, guard, limit=max(0, max_new_contacts - contacted))
        Collaborator().run(ctx, guard)
        Giver().run(ctx, guard)
        Researcher().run(ctx, guard)
        if self.co.guard.check("social", "social_post")[0] and not self.client.read_only:
            try:
                if self.client.update_profile(ctx.cfg.get("profile_description", "")):
                    ctx.note("Director", profile="updated")
            except Exception as e:  # profile is nice-to-have; never block the tick
                ctx.note("Director", profile_error=type(e).__name__)
        ctx.note("Director", new_contacts=contacted, breaker_failures=self.client.breaker.failures,
                 read_only=self.client.read_only, outreach_enabled=self.co.guard.check("social", "social_comment")[0])
        if self.co.guard.check("social", "social_vote")[0] and not self.client.read_only:
            Networker().run(ctx)
        return ctx.report
