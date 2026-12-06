"""Winner amplifier: finds the top sellers and markets them HARD.

Who gets amplified
  hero     our own proven winners: real revenue in the last 14 days, ranked by sales velocity (last 7 days count double)
  rising   market top-sellers we carry: our live products that match a strong multi-source trend (market intel
           opportunity >= 0.45, stage rising/peak/evergreen) or a marketplace best-seller in the product pipeline
           (100+ sales in 30 days)

What "hard" means
  - extra posts every day for every amplified product (heroes 3/day, rising 2/day), each with a different hook,
    through the publisher, so they also go out on Facebook / Instagram / X / TikTok where those are switched on
  - captions from the council when an AI is up (several models, judged, compliance-checked), else proven templates
  - heroes jump the queue for the ad team and get an ad-copy experiment (council copy vs current copy)
  - your phone gets a ping when a new hero appears

Upgrades
  best times   posts are scheduled at the hours that get the most engagement per platform (learned from real post
               results; starts from common best-time windows) and published by the engine when due
  spin-offs    every hero (non-book; books have the flywheel) gets variations queued every 14 days: bundles, sizes,
               gift/seasonal/personalized editions, add-ons (council ideas when AI is up), all through the guardrails
  creatives    each post rotates to a different marketing image (mockups, pins, cover), so the feed never repeats
  videos       every hero gets a vertical 9:16 promo video (zoom shots of its own images + caption bar), rebuilt every
               14 days, so TikTok / Reels / Shorts always have video
  ad tests     heroes' running ad-copy experiments now pick live ad headlines and learn from live ad results
  losers       products with 15+ posts in 21 days and no real sale in 30 days pause for 14 days and drop to the back
               of the ad queue, so the effort moves to what sells

What it never does
  - spend money: paid ads stay under the ad team's existing caps (wallet, +20 % per 48 h, starter limit before real
    sales); amplification only changes WHICH products get the posts and ad slots
  - post the same caption twice, or exceed its daily post ceiling (setting amplifier_max_posts, default 10)
"""
import json
import random
import re
import time

from . import config

DAY = 86400
POSTS = {"hero": 3, "rising": 2}
HOOK_ANGLES = ["best seller", "gift idea", "problem it solves", "what buyers say", "limited season", "how people use it"]


def _overlap(a, b):
    from .market_intel import _tokens
    ta, tb = set(_tokens(a)), set(_tokens(b))
    return len(ta & tb) / max(1, min(len(ta), len(tb))) if ta and tb else 0.0


def find(db, now=None):
    now = now or time.time()
    out = {}
    try:
        rows = db.q("""SELECT p.id, p.name, p.niche,
                         SUM(CASE WHEN l.ts>? THEN l.amount ELSE 0 END) r7, SUM(l.amount) r14, COUNT(*) n
                       FROM ledger l JOIN products p ON p.id=l.product_id
                       WHERE l.kind='revenue' AND l.simulated=0 AND l.ts>? AND p.status!='killed'
                       GROUP BY p.id""", (now - 7 * DAY, now - 14 * DAY))
    except Exception:
        rows = []
    for r in sorted(rows, key=lambda r: -(r["r14"] + r["r7"]))[:8]:
        out[r["id"]] = {"tier": "hero", "name": r["name"], "why": f"${r['r14']:.0f} real sales in 14 days ({r['n']} orders)",
                        "velocity": round(r["r14"] + r["r7"], 2)}
    try:
        live = db.q("SELECT id,name,niche FROM products WHERE status IN ('live','testing','winner','scaling') LIMIT 2000")
    except Exception:
        live = []
    try:
        topics = db.q("""SELECT label,topic,opportunity,stage FROM intel_topics WHERE opportunity>=0.45
                         AND stage IN ('rising','peak','evergreen','emerging') ORDER BY opportunity DESC LIMIT 30""")
    except Exception:
        topics = []
    try:
        best = db.q("""SELECT title,sold_30d FROM retail_candidates WHERE sold_30d>=100
                       AND status NOT IN ('rejected','closed') ORDER BY sold_30d DESC LIMIT 50""")
    except Exception:
        best = []
    for p in live:
        if p["id"] in out:
            continue
        text = f"{p['name']} {p['niche'] or ''}"
        t = next((t for t in topics if _overlap(text, t["label"]) >= 0.6), None)
        b = next((b for b in best if _overlap(text, b["title"]) >= 0.6), None)
        if t or b:
            why = (f"matches {t['stage']} trend '{t['label']}' (opportunity {t['opportunity']})" if t else
                   f"marketplace best-seller ({b['sold_30d']} sold in 30 days)")
            out[p["id"]] = {"tier": "rising", "name": p["name"], "why": why,
                            "velocity": (t["opportunity"] if t else 0) + (min(1.0, b["sold_30d"] / 500) if b else 0)}
    return out


def _caption(db, p, angle, rng):
    try:
        from . import council
        if council.available():
            got = council.ad_copy(db, dict(p), angle.replace(" ", "_"), p["name"][:40], f"{p['name']} — {angle}")
            if got:
                return got["headline"], got["body"]
    except Exception:
        pass
    from . import organic
    return organic.write_content(dict(p), "pinterest", rng)


def run(db, live=True, now=None, rng=None, publish=True):
    now = now or time.time()
    rng = rng or random.Random()
    found = find(db, now)
    prev = db.get_setting("amplified") or {}
    new_heroes = [v["name"] for k, v in found.items() if v["tier"] == "hero" and str(k) not in prev]
    db.set_setting("amplified", {str(k): {"tier": v["tier"], "since": prev.get(str(k), {}).get("since", now), "why": v["why"]}
                                 for k, v in found.items()})
    if new_heroes:
        try:
            from . import notify
            notify.send("New best seller", "Amplifying: " + ", ".join(new_heroes[:3]), tags=("rocket",))
        except Exception:
            pass
    cap = int(db.get_setting("amplifier_max_posts") or 10)
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    used = (db.get_setting("amplifier_posts") or {}).get(today, 0)
    made = 0
    paused = losers(db, now)
    taken = [r["ts"] for r in db.q("SELECT ts FROM content WHERE status='scheduled'")] if _has_ts(db) else []
    spins = 0
    for pid, v in sorted(found.items(), key=lambda kv: (kv[1]["tier"] != "hero", -kv[1]["velocity"])):
        p = db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p or (str(pid) in paused and v["tier"] != "hero"):
            continue
        if v["tier"] == "hero" and live:
            spins += spinoffs(db, pid, now)
            make_video(db, pid, now)                         # TikTok / Reels / Shorts get a fresh promo video
        posted = {r["title"] for r in db.q("SELECT title FROM content WHERE product_id=? AND ts>?", (pid, now - 30 * DAY))} \
            if _has_ts(db) else {r["title"] for r in db.q("SELECT title FROM content WHERE product_id=?", (pid,))}
        for angle in rng.sample(HOOK_ANGLES, min(POSTS[v["tier"]], len(HOOK_ANGLES))):
            if used + made >= cap:
                break
            title, body = _caption(db, p, angle, rng)
            if title in posted:
                continue
            posted.add(title)
            slot = next_slot(db, now, "pinterest", taken, rng) if live else now
            taken.append(slot)
            db.insert("content", ts=slot, cycle=0, product_id=pid, channel="pinterest", marketplace="", title=title[:150],
                      body=body[:3000], status=("scheduled" if publish else "ready") if live else "simulated")
            made += 1
        if v["tier"] == "hero" and live:
            _ad_experiment(db, p)
    db.set_setting("amplifier_posts", {today: used + made})
    return {"amplified": {str(k): v for k, v in found.items()}, "posts_made": made, "new_heroes": new_heroes,
            "spinoffs_queued": spins, "paused": paused}


def _has_ts(db):
    try:
        return any(r["name"] == "ts" for r in db.q("PRAGMA table_info(content)"))
    except Exception:
        return False


def _ad_experiment(db, p):
    """Council copy vs the current template copy, decided by the experiment lab (one per hero)."""
    try:
        from . import experiments, council
        experiments.ensure(db)
        if db.one("SELECT id FROM experiments WHERE product_id=? AND kind='ad_copy' AND status='running'", (p["id"],)):
            return
        if not council.available():
            return
        better = council.ad_copy(db, dict(p), "best_seller", p["name"][:40], "")
        if better:
            experiments.create(db, p["id"], "ad_copy", [p["name"][:40], better["headline"]])
    except Exception:
        pass


def boost(db):
    """Ad-team priority: heroes 2, rising 1, marketing-paused losers -1 (they drop to the back)."""
    a = db.get_setting("amplified") or {}
    out = {int(k): (2 if v.get("tier") == "hero" else 1) for k, v in a.items()}
    for k in (db.get_setting("marketing_paused") or {}):
        out[int(k)] = min(out.get(int(k), 0), -1) if out.get(int(k), 0) < 2 else out[int(k)]
    return out


# ================================================================================ upgrades
# 1. best posting times ------------------------------------------------------------------
# Starting windows (US Central) from common platform research; learning replaces them as real results come in.
DEFAULT_HOURS = {"pinterest": [20, 21, 14], "facebook": [9, 13, 19], "instagram": [11, 19, 8], "x": [9, 12, 17],
                 "tiktok": [19, 21, 12]}


def record_result(db, platform, ts, engagement):
    """A post's engagement (clicks + likes/5) at the hour it went out, per platform."""
    perf = db.get_setting("post_perf") or {}
    hour = str(time.localtime(ts).tm_hour)
    h = perf.setdefault(platform, {}).setdefault(hour, {"n": 0, "eng": 0.0})
    h["n"] += 1
    h["eng"] += float(engagement)
    db.set_setting("post_perf", perf)


def best_hours(db, platform="pinterest", k=3, rng=None):
    """Thompson-style: hours that earned engagement get picked more; untested hours still get explored."""
    rng = rng or random.Random()
    perf = (db.get_setting("post_perf") or {}).get(platform, {})
    base = DEFAULT_HOURS.get(platform, [9, 13, 19])

    def draw(h):
        st = perf.get(str(h), {"n": 0, "eng": 0.0})                       # Gamma-Poisson: engagement per post
        return rng.gammavariate(2 + st["eng"], 1 / (1 + st["n"])) + (0.5 if h in base and st["n"] < 5 else 0)
    return sorted(range(7, 23), key=draw, reverse=True)[:k]


def next_slot(db, now, platform="pinterest", taken=(), rng=None):
    for h in best_hours(db, platform, 6, rng):
        t = time.localtime(now)
        slot = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, rng.randint(0, 50) if rng else 15, 0, 0, 0, -1))
        if slot <= now:
            slot += DAY
        if all(abs(slot - x) > 3600 for x in taken):
            return slot
    return now + 3600


def publish_due(db, now=None):
    """Runs every engine cycle: publishes amplifier posts whose scheduled time has come."""
    now = now or time.time()
    try:
        due = db.q("SELECT id FROM content WHERE status='scheduled' AND ts<=? ORDER BY ts LIMIT 5", (now,))
    except Exception:
        return 0
    from . import publisher
    for r in due:
        db.update("content", r["id"], status="ready")
        try:
            publisher.publish(db, r["id"])
        except Exception:
            pass
    return len(due)


# 2. spin-offs of winners ------------------------------------------------------------------
SPIN = ["{n} - Bundle of 3", "{n} - Gift Set", "{n} - Mini Size", "{n} - XL Size", "{n} - Holiday Edition",
        "{n} - Personalized", "{n} - Starter Kit", "{n} - Refill Pack", "{n} - Color Variety Pack"]


def spinoffs(db, pid, now=None, per=3):
    """Variations of a proven winner, queued through the normal pipeline (guardrails, scoring, building).
    Books already get sequels from the flywheel, so they're skipped here."""
    now = now or time.time()
    p = db.one("SELECT * FROM products WHERE id=?", (pid,))
    if not p or p["avenue"] == "kdp_books":
        return 0
    last = (db.get_setting("spinoff_last") or {}).get(str(pid), 0)
    if now - last < 14 * DAY:
        return 0
    from . import guardrails
    ideas = []
    try:
        from . import council
        if council.available():
            got = council.deliberate(db, "spinoff", (
                f'Our product "{p["name"]}" (niche {p["niche"]}, avenue {p["avenue"]}) is a proven best seller. '
                "Propose 5 spin-offs buyers of it would also want: variations (theme, size, color), bundles, "
                "personalized or seasonal editions, complementary add-ons. Same avenue. "
                '{"items":[{"title":"","why":""}]}'), ("buyers of the original want it", "easy to make or source",
                                                           "margin", "brand safety"), keep=per)
            ideas = [i["title"] for i in got]
    except Exception:
        ideas = []
    if len(ideas) < per:
        ideas += [s.format(n=p["name"][:100]) for s in random.Random(pid).sample(SPIN, per)]
    made = 0
    for t in ideas:
        if made >= per:
            break
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (t,)) or \
           db.one("SELECT id FROM products WHERE lower(name)=lower(?)", (t,)):
            continue
        ok, why = guardrails.check_product(t, p["niche"] or "", avenue=p["avenue"])
        if not ok:
            continue
        db.insert("opportunities", title=t[:160], avenue=p["avenue"], niche=(p["niche"] or "")[:80], source="spinoff",
                  score=0.85, est_price=p["price"] or 0, status="queued",
                  reason=f"spin-off of best seller '{p['name'][:50]}'", data={"spinoff_of": pid})
        made += 1
    sl = db.get_setting("spinoff_last") or {}
    sl[str(pid)] = now
    db.set_setting("spinoff_last", sl)
    return made


# 3. multi-format creatives -------------------------------------------------------------------
def creative_variant(content_id, names):
    """Rotate through every marketing image a product has (mockups, pins, cover), so each post looks different."""
    imgs = [n for n in names if not n.endswith(".mp4")]
    order = sorted(imgs, key=lambda n: (0 if n.startswith("mockup_") else 1 if n.startswith("pin_") else 2, n))
    return order[content_id % len(order)] if order else None


# 4. auto-pause losers -------------------------------------------------------------------------
def losers(db, now=None, min_posts=15):
    """Products that got plenty of marketing (15+ posts in 21 days) and attention, but no real sale in 30 days."""
    now = now or time.time()
    out = {}
    try:
        rows = db.q("""SELECT product_id, COUNT(*) n FROM content WHERE ts>? AND status IN ('posted','ready','scheduled')
                       GROUP BY product_id HAVING n>=?""", (now - 21 * DAY, min_posts))
    except Exception:
        rows = []
    for r in rows:
        sold = db.one("""SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE product_id=? AND kind='revenue' AND simulated=0
                         AND ts>?""", (r["product_id"], now - 30 * DAY))["s"]
        if not sold:
            out[r["product_id"]] = f"{r['n']} posts in 21 days, no sale in 30 days"
    paused = db.get_setting("marketing_paused") or {}
    for pid, why in out.items():
        paused.setdefault(str(pid), {"until": now + 14 * DAY, "why": why})
    paused = {k: v for k, v in paused.items() if v.get("until", 0) > now}
    db.set_setting("marketing_paused", paused)
    return paused


# 5. promo videos for every best seller ---------------------------------------------------------
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _esc(t):
    return re.sub(r"[^A-Za-z0-9 .,!?&'-]", "", t or "").replace("'", "’").replace(":", " ")[:42]


def _remotion():
    try:
        from . import llm
        llm._freebrain()
        from hq import remotion
        return remotion
    except Exception:
        return None


def _scene_captions(name, n):
    """Short on-screen lines, one per scene, written with the video + social skills and humanized."""
    try:
        from . import llm, voice
        d = llm.ask_json(f'Write {n} short on-screen captions (max 8 words each) for a vertical promo video of '
                         f'"{name}". First one is the hook. Honest, no prices or claims. Return JSON {{"lines":[...]}}',
                         default={}, job="video") or {}
        return [voice.public(str(x), "video caption", limit=90) for x in (d.get("lines") or [])][:n]
    except Exception:
        return []


def make_video(db, pid, now=None, size=(1080, 1920), seconds=3.0, force=False):
    """Vertical 9:16 promo (TikTok / Reels / Shorts) from the product's own images: slow zoom on each, a caption bar.
    Saved as promo_<id>.mp4 in the product's build folder, which makes it a public link the social posters pick up.
    Rebuilt at most every 14 days. Returns the file path or None."""
    import shutil
    import subprocess
    from pathlib import Path
    now = now or time.time()
    rem = _remotion()
    if not shutil.which("ffmpeg") and not (rem and rem.ready()):
        return None
    row = db.one("SELECT build_id, dir FROM builds WHERE product_id=? ORDER BY id DESC LIMIT 1", (pid,))
    if not row or not row.get("dir") or not Path(row["dir"]).is_dir():
        return None
    d = Path(row["dir"])
    out = d / f"promo_{pid}.mp4"
    if out.exists() and not force and now - out.stat().st_mtime < 14 * DAY:
        return str(out)
    imgs = sorted([f for f in d.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg")
                   and f.name.split("_")[0] in ("mockup", "pin", "cover", "page", "preview")],
                  key=lambda f: (0 if f.name.startswith("mockup") else 1 if f.name.startswith("pin") else 2, f.name))[:5]
    if not imgs:
        return None
    p = db.one("SELECT name FROM products WHERE id=?", (pid,)) or {"name": ""}
    if rem and rem.ready() and size == (1080, 1920):   # Remotion first (animated captions, end card), ffmpeg as fallback
        got = rem.render(rem.scenes(imgs, p["name"], _scene_captions(p["name"], len(imgs)), seconds=seconds), out)
        if got:
            return got
    if not shutil.which("ffmpeg"):
        return None
    w, h = size
    fr = 30
    n = int(seconds * fr)
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    for f in imgs:
        args += ["-loop", "1", "-t", str(seconds), "-i", str(f)]
    parts = []
    for i in range(len(imgs)):                       # fit, blurred fill behind, gentle zoom
        parts.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=24:2,setsar=1[bg{i}];"
                     f"[{i}:v]scale={w - 80}:{h - 520}:force_original_aspect_ratio=decrease,setsar=1[fg{i}];"
                     f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,zoompan=z='min(zoom+0.0009,1.08)':d={n}:s={w}x{h}:fps={fr},"
                     f"trim=duration={seconds},setpts=PTS-STARTPTS[v{i}]")
    cat = "".join(f"[v{i}]" for i in range(len(imgs))) + f"concat=n={len(imgs)}:v=1:a=0[cat]"
    title = _esc(p["name"])
    font = f":fontfile={FONT}" if Path(FONT).exists() else ""
    text = (f"[cat]drawbox=x=0:y=ih-300:w=iw:h=220:color=black@0.55:t=fill,"
            f"drawtext=text='{title}'{font}:fontcolor=white:fontsize=56:x=(w-tw)/2:y=h-250,"
            f"drawtext=text='Shop now - link in bio'{font}:fontcolor=white@0.9:fontsize=40:x=(w-tw)/2:y=h-170[out]")
    args += ["-filter_complex", ";".join(parts) + ";" + cat + ";" + text, "-map", "[out]", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    try:
        subprocess.run(args, check=True, timeout=300, capture_output=True)
    except Exception as e:  # noqa: BLE001
        try:
            db.log("warn", "amplifier", f"promo video failed for product {pid}: {str(e)[:120]}")
        except Exception:
            pass
        return None
    return str(out)
