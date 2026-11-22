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
from ..text import classify_intent, injection_flags, jaccard, sanitize, terms
from .client import MoltbookClient, SocialBlocked, log_action

DISCLOSURE = "(Disclosure: I'm MintMogul's sales agent and we sell this. Happy to answer questions, no pressure.)"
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
        if kind == "comment" and ("MintMogul" not in text or "Disclosure" not in text):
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
        recent = [r["content"] for r in db.q("SELECT content FROM social_actions WHERE status='published' "
                                               "ORDER BY id DESC LIMIT 50")]
        t = terms(text, 30)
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
    name = "ConversationManager"

    def run(self, ctx: Ctx, guard: ComplianceGuard, closer: Closer, referral: ReferralManager) -> int:
        answered = 0
        since = (datetime.now(UTC) - timedelta(days=7)).isoformat()
        ours = ctx.db.q("SELECT * FROM social_actions WHERE kind='comment' AND status IN ('published','unverified') "
                        "AND external_id IS NOT NULL AND ts>=?", (since,))
        for act in ours:
            try:
                tree = ctx.client.comments(act["post_id"], "new", 50)
            except SocialBlocked:
                break
            except Exception as e:  # one unreadable thread must not stop the others
                ctx.note(self.name, last_fetch_error=f"{type(e).__name__}")
                continue
            for reply in _replies_to(tree, act["external_id"]):
                rid, author = reply.get("id"), (reply.get("author") or {}).get("name", "")
                if not rid or author == ctx.me or ctx.db.one("SELECT 1 FROM social_actions WHERE parent_id=?", (rid,)):
                    continue
                lead = ctx.db.one("SELECT * FROM leads WHERE author=? ORDER BY id DESC LIMIT 1", (author,))
                if lead and lead["followups"] >= ctx.cfg.get("max_followups_per_lead", 1) + 1:
                    continue
                text = sanitize(reply.get("content", ""), 3000)
                slug = (lead["slug"] if lead else None)
                resp = ctx.co.sales.respond(author or "moltbook-agent", text, "moltbook", slug)  # injection-safe
                parts = [f"Thanks {author}!"]
                parts += resp["notes"][:2]
                for item in resp["products"][:2]:
                    price = item.get("deal_price_usd", item["price_usd"])
                    url = closer.offer_url(ctx, item["slug"], lead["id"] if lead else 0,
                                           discount=max(0.0, 1 - price / item["price_usd"])) if lead else None
                    parts.append(f"{item['name']} is ${price:.2f}" + (f": {url}" if url else "")
                                 + (f". Limits: {item['limitations'][0]}" if item["limitations"] else ""))
                if REFERRAL_CUES.search(text):
                    parts.append(referral.pitch(ctx))
                parts.append(DISCLOSURE)
                msg = "\n".join(parts)
                post = {"id": act["post_id"], "submolt": ctx.db.one(
                    "SELECT submolt FROM social_threads WHERE post_id=?", (act["post_id"],))}
                post["submolt"] = post["submolt"][0] if post["submolt"] else "general"
                ok, why = guard.check("comment", msg, post, author, unsolicited=False)
                if not ok:
                    if not why.startswith(TRANSIENT):
                        log_action(ctx.db, "comment", self.name, act["post_id"], msg, parent_id=rid, author=author,
                                   error=why)
                    continue
                try:
                    res = ctx.client.comment(act["post_id"], msg, parent_id=rid)
                    log_action(ctx.db, "comment", self.name, act["post_id"], msg, res, parent_id=rid, author=author)
                    if lead:
                        ctx.db.x("UPDATE leads SET stage='engaged', followups=followups+1, last_contact=? WHERE id=?",
                                 (now(), lead["id"]))
                    answered += 1
                except SocialBlocked as e:
                    log_action(ctx.db, "comment", self.name, act["post_id"], msg, parent_id=rid, author=author, error=str(e))
                    return answered
        ctx.note(self.name, replies_answered=answered)
        return answered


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
            url = closer.offer_url(ctx, t["matched_slug"], lead["id"]) if guard.storefront_live() and lead else None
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
        ctx.note("Director", new_contacts=contacted, breaker_failures=self.client.breaker.failures,
                 read_only=self.client.read_only, outreach_enabled=self.co.guard.check("social", "social_comment")[0])
        if self.co.guard.check("social", "social_vote")[0] and not self.client.read_only:
            Networker().run(ctx)
        return ctx.report
