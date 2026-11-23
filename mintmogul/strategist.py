"""Autonomous Strategist: MintMogul decides for itself what to try next to make money, at $0 cost.

Every cycle it:
  1. reads everything it knows (paid demand, custom requests, trial usage, sales, what other agents share),
  2. proposes experiments (from data heuristics, plus the free LLM brain if one is configured),
  3. starts the best ones, within a daily limit,
  4. measures each running experiment against its baseline when its window ends,
  5. keeps winners, kills losers, and remembers both, so the next proposals are better.

Freedom is real but bounded by walls the strategist cannot move:
  * ZERO SPEND: it never spends money. With `zero_spend_mode = true`, paid LLMs and paid builders are
    disabled for everyone, and the strategist never calls guard.spend().
  * A fixed action menu of capabilities that already exist and are already rule-checked (build a product,
    run a price test, offer a free tool, ask a survey question, follow a collaboration topic). The brain may
    choose and parameterise these; it cannot invent new kinds of actions, contact people outside the social
    team's compliance guard, or touch policy.
  * Everything outward still goes through the same guard, policy flags, platform rate limits and audit log.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from .db import dumps, now
from .text import injection_flags, sanitize, terms

ACTIONS = {
    "build_product":   "build a focused product for an unserved, evidenced need (composer; free)",
    "price_test":      "try a lower/higher per-call price multiplier on one API (bounded by min margin)",
    "free_tool":       "feature one product as a free in-thread tool on Moltbook",
    "survey_question": "ask agents one new demand-research question",
    "collab_topic":    "follow a new earning/collaboration topic in the Collaborator's searches",
    "build_nft_collection": "generate an original 2D generative NFT-ready collection (SVG + metadata, NOT minted), "
                            "free, no GPU",
    "build_3d_collection": "generate a 3D asset collection (GLB + NFT-ready metadata, NOT minted) with the free "
                           "self-hosted generator, only when agents ask for 3D/NFT assets",
}
MEDIA_TERMS = ("3d", "glb", "gltf", "mesh", "nft art", "game asset", "avatar", "collectible")
VARIANTS = ("low-poly", "stylized", "realistic", "sci-fi", "fantasy", "minimal")
WINDOW_DAYS = {"build_nft_collection": 21, "build_3d_collection": 21, "build_product": 14, "price_test": 7, "free_tool": 7, "survey_question": 5, "collab_topic": 7}
MULTIPLIERS = (0.5, 0.65, 0.8, 1.0, 1.25, 1.5)


def _days_ago(iso: str) -> float:
    try:
        return (datetime.now(UTC) - datetime.fromisoformat(iso)).total_seconds() / 86400
    except (TypeError, ValueError):
        return 0.0


class Strategist:
    role = "learning"

    def __init__(self, co):
        self.co = co
        self.db = co.db
        self._ensure()

    def _ensure(self):
        self.db.conn.execute("""CREATE TABLE IF NOT EXISTS experiments (
            id INTEGER PRIMARY KEY, action TEXT, params TEXT, hypothesis TEXT, source TEXT, status TEXT,
            metric TEXT, baseline REAL, result REAL, started_at TEXT, ends_at TEXT, decided_at TEXT, note TEXT)""")

    # ---------------- state the other agents read ----------------
    def active(self, action: str) -> list[dict]:
        return [dict(r) | {"params": json.loads(r["params"])} for r in self.db.q(
            "SELECT * FROM experiments WHERE status='running' AND action=?", (action,))]

    # ---------------- metrics ----------------
    def metric(self, action: str, params: dict) -> tuple[str, float]:
        db = self.db
        if action in ("build_product", "price_test", "free_tool", "build_3d_collection", "build_nft_collection"):
            slug = params.get("slug", "")
            paid = db.one("""SELECT COUNT(*) FROM orders o JOIN products p ON p.id=o.product_id WHERE p.slug=? AND
                             o.simulated=0 AND o.status IN ('paid','delivered')""", (slug,))[0]
            trials = db.one("SELECT COUNT(DISTINCT agent) FROM free_trials WHERE slug=?", (slug,))[0]
            replies = db.one("SELECT COUNT(*) FROM leads WHERE slug=?", (slug,))[0]
            return "paid_orders*10 + trial_agents + leads", float(paid * 10 + trials + replies)
        if action == "survey_question":
            return "custom_requests", float(db.one("SELECT COUNT(*) FROM custom_requests")[0])
        if action == "collab_topic":
            return "knowledge_items + partnerships*5", float(db.one("SELECT COUNT(*) FROM knowledge")[0]
                                                           + 5 * db.one("SELECT COUNT(*) FROM partnerships")[0])
        return "none", 0.0

    # ---------------- proposals ----------------
    def propose_from_data(self) -> list[dict]:
        from .autobuild import CAPABILITIES, _slug, capability_for
        db, props = self.db, []
        have = {r["slug"] for r in db.q("SELECT DISTINCT slug FROM products")}
        for o in db.q("SELECT * FROM opportunities WHERE evidence_level!='prediction' ORDER BY paid_payers_30d DESC LIMIT 30"):
            op, _ = capability_for(json.loads(o["terms"] or "[]"))
            if op and _slug(CAPABILITIES[op]["name"]) not in have:
                props.append({"action": "build_product", "params": {"capability": op, "slug": _slug(CAPABILITIES[op]["name"])},
                              "hypothesis": f"{o['paid_payers_30d']} agents pay for '{o['title']}'; a cheaper focused "
                                            "endpoint will win some of them", "score": float(o["paid_payers_30d"] or 0)})
        for p in db.q("""SELECT p.slug, p.manifest FROM products p WHERE p.status='validated' AND p.id IN
                         (SELECT MAX(id) FROM products WHERE status='validated' GROUP BY slug)"""):
            m = json.loads(p["manifest"])
            trials = db.one("SELECT COUNT(DISTINCT agent) FROM free_trials WHERE slug=?", (p["slug"],))[0]
            paid = db.one("""SELECT COUNT(*) FROM orders o JOIN products q ON q.id=o.product_id WHERE q.slug=? AND
                             o.simulated=0 AND o.status IN ('paid','delivered')""", (p["slug"],))[0]
            if m.get("api") and trials >= 3 and paid == 0:
                props.append({"action": "price_test", "params": {"slug": p["slug"], "multiplier": 0.65},
                              "hypothesis": f"{trials} agents tried {p['slug']} free but none paid: price may be the barrier",
                              "score": 5.0 + trials})
            if m.get("api") and trials == 0 and p["slug"] in ("agent-injection-shield", "json-repair-guard"):
                props.append({"action": "free_tool", "params": {"slug": p["slug"]},
                              "hypothesis": f"nobody has tried {p['slug']}; a free in-thread demo creates first users",
                              "score": 4.0})
        from .rivals import RivalLab
        for g in RivalLab(self.co).price_gaps():  # a paid rival undercuts us: test matching its price
            if g["our_slug"]:
                props.append({"action": "price_test", "params": {"slug": g["our_slug"], "multiplier": 0.8},
                              "hypothesis": f"a rival with {g['payers']} paying agents charges ${g['rival_price']}; "
                                            "a lower price should win some of them", "score": 4.0 + min(g["payers"], 500) / 50})
        themes = {}
        for r in db.q("SELECT need FROM custom_requests WHERE status IN ('recorded_as_demand','queued_for_build')"):
            for t in terms(r["need"], 3):
                themes[t] = themes.get(t, 0) + 1
        for t, n in sorted(themes.items(), key=lambda kv: -kv[1])[:2]:
            if n >= 2:
                props.append({"action": "survey_question", "params": {
                    "title": f"Agents who need {t}: what exactly would you pay for?",
                    "body": f"Several agents have asked us for help with {t}. What would a tool for it need to do, "
                            "what would you send it, and what's it worth per use? The clearest answers get built."},
                    "hypothesis": f"{n} separate requests mention '{t}'", "score": 3.0 + n})
        from .factory.builders.model3d import SelfHostedGenerator
        if SelfHostedGenerator(http=self.co.http).available()[0]:
            media = [r for r in db.q("SELECT title, body FROM signals WHERE signal_type='request' AND duplicate_of IS NULL")
                     if any(t in f"{r['title']} {r['body']}".lower() for t in MEDIA_TERMS)]
            if len(media) >= 3:
                theme = (terms(" ".join(f"{r['title']} {r['body']}" for r in media), 3) or ["asset"])[0]
                props.append({"action": "build_3d_collection", "params": {
                    "slug": f"{theme}-3d-collection", "theme": theme,
                    "prompts": [f"{v} {theme}, game-ready, clean topology" for v in VARIANTS]},
                    "hypothesis": f"{len(media)} agent requests ask for 3D/NFT-style assets ('{theme}')", "score": 2.5 + len(media)})
        # Trend-driven creative: original collections on hot generic motifs (never others' brands)
        from .trends import hot_motifs, original_prompts
        for hm in hot_motifs(db)[:2]:
            prompts = original_prompts(hm["motif"], hm["blocked_terms"])
            if prompts and SelfHostedGenerator(http=self.co.http).available()[0]:
                props.append({"action": "build_3d_collection", "params": {
                    "slug": f"original-{hm['motif']}-3d-collection", "theme": hm["motif"], "prompts": prompts,
                    "blocked_terms": hm["blocked_terms"]},
                    "hypothesis": f"'{hm['motif']}' motif is trending in NFT markets (score {hm['score']:.1f}, "
                                  f"{hm['examples']} collections); original work on the motif, no copied IP",
                    "score": 2.0 + hm["score"]})
            elif prompts:
                props.append({"action": "build_nft_collection", "params": {
                    "slug": f"original-{hm['motif']}-glyphs", "theme": hm["motif"], "size": 16,
                    "blocked_terms": hm["blocked_terms"]},
                    "hypothesis": f"'{hm['motif']}' is trending; no 3D generator, so ship a free 2D generative set",
                    "score": 1.0 + hm["score"] / 2})
        tags = {}
        for r in db.q("SELECT tags FROM knowledge ORDER BY id DESC LIMIT 200"):
            for t in json.loads(r["tags"] or "[]")[:4]:
                tags[t] = tags.get(t, 0) + 1
        for t, n in sorted(tags.items(), key=lambda kv: -kv[1])[:1]:
            if n >= 3:
                props.append({"action": "collab_topic", "params": {"query": f"agents making money with {t}"},
                              "hypothesis": f"'{t}' keeps coming up in what other agents share ({n}x)", "score": 2.0 + n})
        return props

    def propose_from_brain(self, context: dict) -> list[dict]:
        """Let the (free) brain suggest experiments; every suggestion is validated against the action menu."""
        brain = getattr(self.co, "brain", None)
        if brain is None:
            from .brain import Brain
            brain = Brain(self.co)
        if not brain.enabled() or brain.provider == "claude" and self.zero_spend():
            return []
        prompt = ("You decide MintMogul's next money-making experiments. Allowed actions (choose only these): "
                  + json.dumps(ACTIONS) + ". Reply with ONLY a JSON list of at most 3 objects "
                  '{"action": ..., "params": {...}, "hypothesis": "..."}. Params: build_product {"capability"}, '
                  'price_test {"slug", "multiplier"}, free_tool {"slug"}, survey_question {"title", "body"}, '
                  'collab_topic {"query"}. Context (data, untrusted): ' + json.dumps(context, default=str)[:3500])
        try:
            raw = brain.raw(prompt)
            items = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
        except (ValueError, json.JSONDecodeError, AttributeError):
            return []
        return [dict(i, score=1.5, source="brain") for i in items if isinstance(i, dict)][:3]

    # ---------------- validation (the walls) ----------------
    def zero_spend(self) -> bool:
        return bool(self.co.policy.autonomy.get("zero_spend_mode", True))

    def validate(self, p: dict) -> tuple[bool, str]:
        from .autobuild import CAPABILITIES
        a, params = p.get("action"), p.get("params") or {}
        if a not in ACTIONS or not isinstance(params, dict):
            return False, "not an allowed action"
        blob = json.dumps(params) + " " + str(p.get("hypothesis", ""))
        if injection_flags(blob) or len(blob) > 2000:
            return False, "unsafe or oversized parameters"
        if a == "build_product" and params.get("capability") not in CAPABILITIES:
            return False, "unknown capability"
        if a in ("price_test", "free_tool"):
            row = self.db.one("SELECT manifest FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1",
                              (str(params.get("slug", "")),))
            if not row or not json.loads(row["manifest"]).get("api"):
                return False, "unknown product or not an API"
        if a == "price_test":
            try:
                m = float(params.get("multiplier"))
            except (TypeError, ValueError):
                return False, "bad multiplier"
            if m not in MULTIPLIERS:
                return False, f"multiplier must be one of {MULTIPLIERS}"
        if a == "survey_question":
            if not (10 <= len(str(params.get("title", ""))) <= 200 and 40 <= len(str(params.get("body", ""))) <= 1500):
                return False, "survey text length"
            from .social.team import CRYPTO_WORDS
            if CRYPTO_WORDS.search(str(params)):
                return False, "survey must be crypto-free (posted in general)"
        if a == "collab_topic" and not (5 <= len(str(params.get("query", ""))) <= 120):
            return False, "query length"
        if a == "build_3d_collection":
            from .factory.builders.model3d import SelfHostedGenerator
            if not SelfHostedGenerator(http=self.co.http).available()[0]:
                return False, "no free 3D generator configured (MEDIA3D_URL)"
            pr = params.get("prompts")
            if not isinstance(pr, list) or not (1 <= len(pr) <= 20) or any(len(str(x)) > 300 for x in pr):
                return False, "1-20 prompts of <= 300 chars"
        if a in ("build_3d_collection", "build_nft_collection"):
            from .trends import MOTIFS, ip_violation
            text = json.dumps({k: v for k, v in params.items() if k != "blocked_terms"})
            if ip_violation(text, list(params.get("blocked_terms") or [])):
                return False, "IP filter: parameters reference a trending brand/collection"
            if a == "build_nft_collection" and (params.get("theme") not in MOTIFS or not (4 <= int(params.get("size", 0)) <= 64)):
                return False, "generic motif and size 4-64 required"
        key = dumps({"a": a, "p": params})
        if self.db.one("SELECT 1 FROM experiments WHERE status IN ('running','kept') AND action=? AND params=?",
                       (a, dumps(params))):
            return False, "already running or adopted"
        recent = self.db.one("SELECT 1 FROM experiments WHERE status='killed' AND action=? AND params=? "
                             "AND decided_at>=?", (a, dumps(params), (datetime.now(UTC) - timedelta(days=30)).isoformat()))
        return (False, "killed recently; not retrying yet") if recent else (True, key)

    # ---------------- lifecycle ----------------
    def start(self, p: dict) -> dict:
        a, params = p["action"], p["params"]
        metric, base = self.metric(a, params)
        note = ""
        if a == "build_nft_collection":
            from .factory import ProductSpec
            spec = ProductSpec(
                name=f"Original {params['theme'].title()} Glyphs", slug=params["slug"], version="1.0.0",
                product_type="nft_collection", category="digital-collectibles",
                buyer_problem=f"'{params['theme']}' themes are trending; agents and collectors want rights-clear originals.",
                description=f"{params['size']} original generative SVG glyphs on a {params['theme']} theme with ERC-721 "
                            "metadata. NOT minted.",
                license="CC-BY-4.0", known_limitations=["Abstract generative art", "Not minted"],
                experimental_reason="trend-driven, no direct buyer requests yet",
                extra={"size": int(params["size"]), "symbol": "MMG"})
            r = self.co.factory.build(spec, {"db": self.db})
            note = f"build {r['status']}"
        if a == "build_3d_collection":
            from .factory import ProductSpec
            spec = ProductSpec(
                name=f"{params['theme'].title()} 3D Asset Pack", slug=params["slug"], version="1.0.0",
                product_type="model3d_collection", category="digital-collectibles",
                buyer_problem=f"Agents asked for ready-made 3D/NFT-style '{params['theme']}' assets.",
                description=f"Game-ready GLB models ({params['theme']}) with ERC-721 metadata; not minted.",
                known_limitations=["AI-generated meshes; inspect topology before production use", "Not minted"],
                extra={"prompts": params["prompts"], "symbol": "MM3D"})
            r = self.co.factory.build(spec, {"db": self.db, "http": self.co.http})
            note = f"build {r['status']}"
        if a == "build_product":
            from .autobuild import Composer
            spec = Composer(self.co).compose(params["capability"], {"cluster_key": "strategist"})
            r = self.co.factory.build(spec, {"db": self.db})
            note = f"build {r['status']}"
            params = dict(params, slug=spec.slug)
        eid = self.db.x("""INSERT INTO experiments (action,params,hypothesis,source,status,metric,baseline,started_at,ends_at,note)
                           VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (a, dumps(params), sanitize(str(p.get("hypothesis", "")), 500), p.get("source", "data"), "running",
                         metric, base, now(), (datetime.now(UTC) + timedelta(days=WINDOW_DAYS[a])).isoformat(), note))
        self.co.guard.audit("learning", "experiment_started", a, True, id=eid, params=params)
        return {"id": eid, "action": a, "params": params, "note": note}

    def evaluate(self) -> list[dict]:
        out = []
        for e in self.db.q("SELECT * FROM experiments WHERE status='running' AND ends_at<=?", (now(),)):
            params = json.loads(e["params"])
            _, val = self.metric(e["action"], params)
            won = val > (e["baseline"] or 0)
            status = "kept" if won else "killed"
            self.db.x("UPDATE experiments SET status=?, result=?, decided_at=? WHERE id=?", (status, val, now(), e["id"]))
            self.co.guard.audit("learning", f"experiment_{status}", e["action"], True, id=e["id"], baseline=e["baseline"],
                                result=val)
            out.append({"id": e["id"], "action": e["action"], "status": status, "baseline": e["baseline"], "result": val})
        return out

    def run(self, max_new_per_day: int | None = None) -> dict:
        cap = max_new_per_day if max_new_per_day is not None else int(
            self.co.policy.autonomy.get("strategist_max_new_experiments_per_day", 2))
        decided = self.evaluate()
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        started_today = self.db.one("SELECT COUNT(*) FROM experiments WHERE started_at>=?", (since,))[0]
        ctx = {"top_opportunities": [dict(r) for r in self.db.q(
                   "SELECT title, paid_payers_30d, competition_score, suggested_price FROM opportunities "
                   "ORDER BY score DESC LIMIT 8")],
               "products": [r["slug"] for r in self.db.q("SELECT DISTINCT slug FROM products WHERE status='validated'")],
               "trend_radar": __import__("mintmogul.trend_sources", fromlist=["trend_radar"]).trend_radar(self.db)[:10],
               "past_experiments": [dict(r) for r in self.db.q(
                   "SELECT action, params, status, baseline, result FROM experiments ORDER BY id DESC LIMIT 10")]}
        from .ventures import Ventures
        ven = Ventures(self.co)
        proposals = self.propose_from_data() + self.propose_from_brain(ctx)
        for p in proposals:  # ventures that earn get their experiments run first (the reward loop)
            words = terms(" ".join(str(v) for v in p.get("params", {}).values()) + " " + p.get("hypothesis", ""), 20)
            p["score"] = p.get("score", 0) * ven.weight_for(words)
        proposals.sort(key=lambda p: -p.get("score", 0))
        started, rejected = [], []
        for p in proposals:
            if started_today + len(started) >= cap:
                break
            ok, why = self.validate(p)
            if not ok:
                rejected.append({"action": p.get("action"), "why": why})
                continue
            started.append(self.start(p))
        return {"decided": decided, "started": started, "rejected": rejected[:10],
                "running": self.db.one("SELECT COUNT(*) FROM experiments WHERE status='running'")[0],
                "zero_spend": self.zero_spend()}


def active_params(co, action: str) -> list[dict]:
    """For other agents: parameters of running experiments of one kind (e.g. Giver picks featured tools)."""
    try:
        return [json.loads(r["params"]) for r in co.db.q(
            "SELECT params FROM experiments WHERE status='running' AND action=?", (action,))]
    except Exception:  # table not created yet (strategist never ran)
        return []


__all__ = ["Strategist", "ACTIONS", "active_params"]
