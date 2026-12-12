"""The council: product and marketing decisions made by several AI models, grounded in the business's own data,
judged, critiqued and graded by real results.

  1. Grounding     every model gets the same context pack: what has won (brain), the top live trends (market intel),
                   grow/drop niches (scorecard), recent real sales and the house rules.
  2. Diversity     up to 3 DIFFERENT model providers answer in parallel (different models make different mistakes).
  3. Agreement     ideas that several models reach independently get extra weight.
  4. Judge         the strongest available model scores every candidate against a rubric.
  5. Critic        the top picks are attacked for flaws; each is kept, fixed or dropped.
  6. Guardrails    nothing branded, trademarked, health-claiming or income-claiming survives.
  7. Learning      every decision is logged; 30 days later real revenue grades which providers proposed winners,
                   and their votes count more (or less) from then on.

When fewer than one AI provider is available, everything returns None/[] and callers fall back to their old path.
"""
import concurrent.futures as cf
import json
import re
import time

MAX_MODELS = 3
DAY = 86400

PRODUCT_RUBRIC = ("demand evidence (real signals, not hype)", "profit margin after fees and shipping",
                  "competition / saturation (lower is better)", "fit with what has already won for us",
                  "speed and ease to launch with no inventory", "brand safety (original, no trademarks or claims)")
AD_RUBRIC = ("scroll-stopping hook in the first words", "clear, specific benefit for the buyer",
             "fits the product and audience", "natural, human tone (not salesy AI)",
             "compliance: no income, health or exaggerated claims")
BANNED_AD = re.compile(r"\b(guarantee[sd]?|get rich|cure[sd]?|heal|lose \d+ ?(lbs|pounds)|risk[- ]free|miracle|"
                       r"#1 best|doctor recommended|make \$?\d)", re.I)


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS council_decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task TEXT,
            fp TEXT, title TEXT, proposers TEXT, score REAL, graded INTEGER DEFAULT 0)""")


# ------------------------------------------------------------------------------------------------ models
def _fb():
    try:
        from hq import freebrain
        return freebrain
    except Exception:
        try:
            from . import llm
            llm._freebrain()
            from hq import freebrain
            return freebrain
        except Exception:
            return None


def providers():
    fb = _fb()
    try:
        return fb.configured() if fb else []
    except Exception:
        return []


def available():
    return len(providers()) >= 1


def _default_ask(provider, system, prompt, temperature=0.7):
    fb = _fb()
    if not fb:
        return None
    try:
        txt, _ = fb.chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}], task="smart",
                         temperature=temperature, max_tokens=2500, json_mode=True, providers=[provider] if provider else None)
        return fb.extract_json(txt, None)
    except Exception:
        return None


def weights(db):
    """Learned vote weight per provider from graded decisions (Beta(1,1) prior, 0.5x - 1.5x)."""
    st = db.get_setting("council_provider_stats") or {}
    return {p: max(0.5, min(1.5, 2 * (1 + v.get("hit", 0)) / (2 + v.get("hit", 0) + v.get("miss", 0)))) for p, v in st.items()}


def fingerprint(text):
    words = sorted({w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2} -
                   {"the", "and", "for", "with", "kids", "set", "pack"})
    return " ".join(words[:6])


# ----------------------------------------------------------------------------------------------- context
def context_pack(db, chars=3000):
    parts = []
    try:
        from . import brain
        s = brain.summary(db)
        for dim in ("ptype", "niche", "price_band", "avenue"):
            top = [f"{t['key']} (x{t['lift']:.2f})" for t in (s.get(dim) or [])[:5] if t.get("lift", 1) > 1.05]
            if top:
                parts.append(f"Winning {dim}: " + ", ".join(top))
    except Exception:
        pass
    try:
        from . import market_intel
        tops = market_intel.brief(db, 6)
        if tops:
            parts.append("Live multi-source trends: " + "; ".join(
                f"{t['topic']} ({t['stage']}, opportunity {t['opportunity']}, sat {t['saturation']})" for t in tops))
    except Exception:
        pass
    try:
        from . import scorecard
        sc = scorecard.build(db)
        if sc.get("grow"):
            parts.append("Grow these niches (real sales): " + ", ".join(sc["grow"][:6]))
        if sc.get("drop"):
            parts.append("Drop these niches (no sales in 21+ days): " + ", ".join(sc["drop"][:6]))
    except Exception:
        pass
    try:
        rows = db.q("""SELECT p.name, SUM(l.amount) rev FROM ledger l JOIN products p ON p.id=l.product_id
                       WHERE l.kind='revenue' AND l.simulated=0 AND l.ts>? GROUP BY p.id ORDER BY rev DESC LIMIT 5""",
                    (time.time() - 30 * DAY,))
        if rows:
            parts.append("Top real sellers (30d): " + ", ".join(f"{r['name']} (${r['rev']:.0f})" for r in rows))
    except Exception:
        pass
    try:
        from . import customer_voice
        v = customer_voice.report(db, 30)
        if v["requests"]:
            parts.append("Customers asked for: " + ", ".join(f"{k} (x{n})" for k, n in v["requests"][:6]))
        if v["pains"]:
            parts.append("Customer complaints: " + ", ".join(f"{p['theme']} (x{p['count']})" for p in v["pains"][:4]))
    except Exception:
        pass
    try:
        from . import launch_calendar
        up = launch_calendar.upcoming(horizon=75)[:4]
        if up:
            parts.append("Coming up (build before the POD/digital deadlines): " + "; ".join(
                f"{e['event']} in {e['days_away']}d (POD by {e['build_by']['print_on_demand']}, digital by {e['build_by']['digital_products']})"
                for e in up))
    except Exception:
        pass
    parts.append("House rules: original designs only (no brands, characters, teams, celebrities); genuine goods from "
                 "verified US suppliers only; no health or income claims; no regulated products; prefer no-inventory, "
                 "fast-to-launch, high-margin items in specific niches.")
    return "\n".join(parts)[:chars]


# -------------------------------------------------------------------------------------------------- core
def deliberate(db, task, prompt, rubric, items_key="items", title_key="title", n_models=MAX_MODELS, ask=None,
               keep=None, check=None, critic=True):
    """Run the full council on a task whose answer is a JSON list of candidates under `items_key`.
    Returns ranked candidates [{..., 'votes', 'proposers', 'council_score'}] or [] if no model answered."""
    ensure(db)
    ask = ask or _default_ask
    provs = providers() if ask is _default_ask else [f"m{i}" for i in range(n_models)]
    provs = provs[:n_models] or ([None] if ask is not _default_ask else [])
    if not provs:
        return []
    system = ("You are a world-class e-commerce strategist. Reason from the business data given, be specific, "
              "and answer with ONE JSON object only.\n\nBUSINESS DATA:\n" + context_pack(db))
    with cf.ThreadPoolExecutor(max(1, len(provs))) as ex:
        answers = list(ex.map(lambda p: (p, ask(p, system, prompt, 0.8)), provs))
    pool, w = {}, weights(db)
    for p, ans in answers:
        for it in ((ans or {}).get(items_key) or []) if isinstance(ans, dict) else []:
            if not isinstance(it, dict) or not str(it.get(title_key) or "").strip():
                continue
            if check and not check(it):
                continue
            fp = fingerprint(it[title_key])
            slot = pool.setdefault(fp, {**it, "votes": 0.0, "proposers": []})
            if p not in slot["proposers"]:
                slot["proposers"].append(p)
                slot["votes"] += w.get(str(p), 1.0)
    if not pool:
        return []
    cands = sorted(pool.values(), key=lambda c: -c["votes"])[:20]
    # judge: strongest model scores every candidate 0-10 on the rubric
    listing = "\n".join(f"{i}. {json.dumps({k: v for k, v in c.items() if k not in ('votes', 'proposers')})[:300]}"
                        for i, c in enumerate(cands))
    jprompt = (f"Score each candidate 0-10 on each criterion: {'; '.join(rubric)}. Be harsh; most ideas are average.\n"
               f"Candidates:\n{listing}\n"
               'Return {"scores":[{"i":<index>,"total":<0-10 overall>,"fatal":"<reason or empty>"}]}')
    judged = ask(provs[0], system, jprompt, 0.2) or {}
    jmap = {}
    for s in (judged.get("scores") or []) if isinstance(judged, dict) else []:
        try:
            jmap[int(s.get("i"))] = s
        except (TypeError, ValueError):
            continue
    max_votes = max(c["votes"] for c in cands) or 1
    for i, c in enumerate(cands):
        j = jmap.get(i, {})
        if j.get("fatal"):
            c["council_score"] = 0.0
            c["fatal"] = str(j["fatal"])[:200]
            continue
        total = float(j.get("total", 5) or 5)
        c["council_score"] = round(0.6 * min(10, max(0, total)) / 10 + 0.4 * c["votes"] / max_votes, 3)
    ranked = [c for c in sorted(cands, key=lambda c: -c["council_score"]) if c["council_score"] > 0]
    # critic: attack the top picks, keep / fix / drop
    if critic and ranked:
        top = ranked[:5]
        cprompt = ("Act as a ruthless critic. For each candidate find the biggest real-world flaw (weak demand, "
                   "thin margin, saturated, legal/IP risk, vague). Then decide keep, fix (give an improved version with "
                   "the same fields) or drop.\n" + "\n".join(
                       f"{i}. {json.dumps({k: v for k, v in c.items() if k not in ('votes', 'proposers', 'council_score')})[:300]}"
                       for i, c in enumerate(top)) +
                   '\nReturn {"verdicts":[{"i":<index>,"decision":"keep|fix|drop","flaw":"","fixed":{}}]}')
        crit = ask(provs[-1], system, cprompt, 0.3) or {}
        for v in (crit.get("verdicts") or []) if isinstance(crit, dict) else []:
            try:
                c = top[int(v.get("i"))]
            except (TypeError, ValueError, IndexError):
                continue
            d = str(v.get("decision") or "keep").lower()
            c["critic"] = str(v.get("flaw") or "")[:200]
            if d == "drop":
                c["council_score"] = 0.0
            elif d == "fix" and isinstance(v.get("fixed"), dict) and v["fixed"].get(title_key):
                fixed = {k: v["fixed"].get(k, c.get(k)) for k in c if k not in ("votes", "proposers", "council_score")}
                if not check or check(fixed):
                    c.update(fixed)
        ranked = [c for c in sorted(ranked, key=lambda c: -c["council_score"]) if c["council_score"] > 0]
    ranked = ranked[:keep] if keep else ranked
    now = time.time()
    for c in ranked:
        db.x("INSERT INTO council_decisions(ts,task,fp,title,proposers,score) VALUES(?,?,?,?,?,?)",
             (now, task, fingerprint(c[title_key]), str(c[title_key])[:160], json.dumps([str(p) for p in c["proposers"]]),
              c["council_score"]))
    return ranked


# --------------------------------------------------------------------------------------------- products
def _product_ok(it):
    try:
        from . import guardrails
        ok, why = guardrails.check_product(str(it.get("title")), str(it.get("niche") or ""),
                                           avenue=str(it.get("avenue") or "print_on_demand"))
        return ok and "brand goods:" not in (why or "")
    except Exception:
        return True


def ideate(db, signals, enabled, n, hint="", ask=None):
    """Council version of the product hunter's ideation. Same output shape as scanner.ideate_llm."""
    sig = "\n".join(f"- [{s['source']}] {s['term']}" for s in signals[:40]) or "- (no live signals)"
    prompt = (f"Propose {n} products to sell online with zero upfront money and no inventory. Allowed avenues: "
              f"{', '.join(enabled)}.\nLive demand signals:\n{sig}\n{hint}\n"
              'Return {"items":[{"title":"","avenue":"<allowed>","niche":"","price":<usd>,"unit_cost":<usd>,'
              '"competition":<0-1>,"why":"demand evidence in one sentence"}]}')
    ranked = deliberate(db, "product", prompt, PRODUCT_RUBRIC, ask=ask, keep=n,
                        check=lambda it: it.get("avenue") in enabled and _product_ok(it))
    out = []
    for i in ranked:
        def num(v, d=0.0):
            try:
                return float(v)
            except (TypeError, ValueError):
                return d
        out.append({"title": str(i["title"]).strip()[:150], "avenue": i["avenue"], "niche": str(i.get("niche") or "")[:60],
                    "price": num(i.get("price")), "unit_cost": num(i.get("unit_cost")),
                    "competition": max(0.0, min(1.0, num(i.get("competition"), 0.5))),
                    "why": (str(i.get("why") or "") + f" [council {i['council_score']}, {len(i['proposers'])} models]")[:200],
                    "source": "council"})
    return out


def concepts(db, topic, ask=None):
    """Product concepts + counter products for one market-intel topic."""
    prompt = (f'Trend topic: "{topic["label"]}" (stage {topic["stage"]}, momentum {topic["momentum"]}, saturation '
              f'{topic["saturation"]}, seen on {topic["sources"]}). Propose up to 5 items: original products for it AND '
              "counter products (complements, bundles, accessories, or a differentiated take on what already sells). "
              'Return {"items":[{"title":"","avenue":"","kind":"concept|counter","why":""}]}')
    return deliberate(db, "concept", prompt, PRODUCT_RUBRIC, ask=ask, keep=6, check=_product_ok)


# -------------------------------------------------------------------------------------------- marketing
def _ad_ok(it, max_head=40, max_body=200):
    h, b = str(it.get("headline") or ""), str(it.get("body") or "")
    if not h or len(h) > max_head or len(b) > max_body or BANNED_AD.search(h + " " + b):
        return False
    try:
        from . import guardrails
        return guardrails.check_product(h, "", avenue="digital_products")[0]
    except Exception:
        return True


def ad_copy(db, product, angle, base_head, base_body, ask=None):
    """Best headline/body for one product + angle, or None (caller keeps its template)."""
    prompt = (f'Product: "{product.get("name") or product.get("title")}" (niche {product.get("niche") or "n/a"}). '
              f'Ad angle: {angle}. Current copy: headline "{base_head}" / body "{base_body}".\n'
              "Write 4 better Facebook/Instagram ad variants that beat it. Headline max 40 characters, body max 200. "
              "Speak to the buyer (parents, gift-givers or hobbyists as fits). No income, health or exaggerated claims, "
              "no brand names. Return {\"items\":[{\"title\":\"<headline>\",\"headline\":\"\",\"body\":\"\"}]}")
    items = deliberate(db, "ad", prompt, AD_RUBRIC, ask=ask, keep=1,
                       check=lambda it: _ad_ok({"headline": it.get("headline") or it.get("title"), "body": it.get("body")}))
    if not items:
        return None
    best = items[0]
    return {"headline": str(best.get("headline") or best["title"])[:40], "body": str(best.get("body") or "")[:200],
            "council_score": best["council_score"]}


# ----------------------------------------------------------------------------------------------- learning
def learn(db, now=None):
    """30+ days after a product decision: did anything we launched with that idea earn real money?"""
    ensure(db)
    now = now or time.time()
    stats = db.get_setting("council_provider_stats") or {}
    graded = 0
    for d in db.q("SELECT * FROM council_decisions WHERE graded=0 AND task IN ('product','concept') AND ts<?",
                  (now - 30 * DAY,)):
        fpw = set(d["fp"].split())
        try:
            prods = [p for p in db.q("SELECT id,name FROM products WHERE created>?", (d["ts"],))
                     if fpw and len(fpw & set(fingerprint(p["name"]).split())) >= max(1, len(fpw) - 1)]
        except Exception:
            prods = []
        if prods:
            ids = ",".join(str(int(p["id"])) for p in prods)
            rev = db.one(f"SELECT COALESCE(SUM(amount),0) r FROM ledger WHERE kind='revenue' AND simulated=0 "
                         f"AND product_id IN ({ids})")["r"]
            outcome = "hit" if rev > 0 else "miss"
            for p in json.loads(d["proposers"] or "[]"):
                st = stats.setdefault(p, {"hit": 0, "miss": 0})
                st[outcome] += 1
            graded += 1
        db.x("UPDATE council_decisions SET graded=1 WHERE id=?", (d["id"],))
    db.set_setting("council_provider_stats", stats)
    return graded
