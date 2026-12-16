"""Top 10 lists: the bot picks a topic people are shopping for ("Top 10 Wireless Earbuds Under $50"), finds the best
items through official APIs (topsources: eBay now, Amazon and Walmart when their keys exist), and turns each list into
posts shaped for every platform by that platform's strategy. Every link carries the owner's affiliate tag; the buyer
pays on eBay / Amazon / Walmart and the owner earns a commission. Nothing is stocked or shipped.

The strategy maker (plan()) writes the week's plan: topics from the season and real search demand, each platform's
format, cadence and timing. Posts stay drafts until the owner switches a platform on (dashboard Top lists page).
"""
import json
import re
import time

from . import topsources

STRATEGY = {   # what each platform rewards (owner-facing, also used to shape every post)
    "pinterest": {"name": "Pinterest", "format": "One pin per product, each linking straight to it; a vertical photo and a "
                  "keyword title", "cadence": "3 pins per list, a list every 2 hours (~36 a day)", "best_time": "8-11 pm",
                  "why": "People search Pinterest to shop and save gift ideas; pins keep bringing clicks for months",
                  "disclosure": "#affiliate in every pin description"},
    "facebook": {"name": "Facebook Page", "format": "One list post: a photo of the #1 pick, the numbered list with a link "
                 "for each", "cadence": "A list every 2 hours (12 a day)", "best_time": "12-1 pm or 7-9 pm",
                 "why": "Lists get saved and shared; links in the post are clickable",
                 "disclosure": "#ad at the end and 'we earn a commission' line"},
    "instagram": {"name": "Instagram", "format": "The #1 pick's photo with the full list in the caption; links live on "
                  "Facebook and Pinterest", "cadence": "A list every 2 hours (12 a day)", "best_time": "11 am-1 pm",
                  "why": "Reach and follows; Instagram captions can't hold clickable links",
                  "disclosure": "#ad in the caption"},
}
# One product TYPE per list, rotating through every category (used when the AI planner is unavailable).
# (title, eBay search, max price or None, board)
SEASONAL = [
    ("Top 10 Comforter Sets", "comforter set queen", 120, "Bedding & Bath"),
    ("Top 10 Air Fryers", "air fryer", 150, "Kitchen Finds"),
    ("Top 10 Wireless Earbuds Under $50", "wireless earbuds", 50, "Tech & Gadgets"),
    ("Top 10 Throw Blankets", "sherpa throw blanket", 60, "Cozy Home Decor"),
    ("Top 10 STEM Toys", "stem toy kids", 60, "Toys & Games"),
    ("Top 10 Dog Beds", "orthopedic dog bed", 90, "Pet Lover Gifts"),
    ("Top 10 Coffee Makers", "coffee maker", 150, "Kitchen Finds"),
    ("Top 10 Car Phone Mounts", "car phone mount", 30, "Car & Garage"),
    ("Top 10 Desk Organizers", "desk organizer", 40, "Office & Desk"),
    ("Top 10 Bath Towel Sets", "bath towel set", 60, "Bedding & Bath"),
    ("Top 10 Board Games for Families", "family board game", 50, "Toys & Games"),
    ("Top 10 Camping Lanterns", "camping lantern", 40, "Outdoor & Fitness"),
    ("Top 10 Closet Organizers", "closet organizer", 60, "Home Organization"),
    ("Top 10 Insulated Tumblers", "insulated tumbler", 40, "Mugs & Tumblers"),
    ("Top 10 Bluetooth Speakers", "bluetooth speaker", 80, "Tech & Gadgets"),
    ("Top 10 Resistance Band Sets", "resistance bands set", 35, "Outdoor & Fitness"),
]
CTA = [   # sales calls to action (owner: advertise, don't ask questions)
    "Shop all 10 below 👇",
    "Tap any pick to shop it 👇",
    "Grab yours before prices change 👇",
]
BOARDS = {   # Northvale Supply Co boards (created Dec 6, 2026); owner setting pinterest_boards overrides
    "Kids Coloring Books": "261701497036301675", "Printable Activities for Kids": "261701497036301674",
    "Planners & Printables": "261701497036301673", "Gift Ideas": "261701497036301672",
    "Teacher Gifts": "261701497036301676", "T-Shirts & Hoodies": "261701497036301679",
    "Kids & Baby Clothes": "261701497036301678", "Mugs & Tumblers": "261701497036301677",
    "Wall Art & Posters": "261701497036301680", "Cozy Home Decor": "261701497036301683",
    "Stickers & Notebooks": "261701497036301681", "Pet Lover Gifts": "261701497036301682",
    "Phone Cases & Accessories": "261701497036301684", "Bedding & Bath": "261701497036301726",
    "Kitchen Finds": "261701497036301725", "Tech & Gadgets": "261701497036301727", "Toys & Games": "261701497036301728",
    "Outdoor & Fitness": "261701497036301729", "Car & Garage": "261701497036301732", "Office & Desk": "261701497036301730",
    "Home Organization": "261701497036301731"}
WEEK = 7 * 86400


def _ask():
    from . import llm
    return lambda p: llm.ask_json(p, default={})


def _humane(text, what):
    try:
        from . import voice
        return voice.public(text, what, limit=len(text) + 40)
    except Exception:  # noqa: BLE001
        return text


def plan(db, ask=None, force=False):
    """The week's strategy: 8 list topics (season + real searches) and each platform's playbook."""
    cur = db.get_setting("_toplist_plan") or {}
    if not force and cur.get("ts", 0) > time.time() - WEEK and cur.get("topics"):
        return cur
    demand = []
    try:                                               # real searches the demand miner saw (if any yet)
        demand = [r["phrase"] for r in db.q("SELECT phrase FROM demand_signals ORDER BY score DESC LIMIT 25")]
    except Exception:  # noqa: BLE001
        demand = []
    recent = db.get_setting("_toplist_types") or []
    topics = []
    try:
        r = (ask or _ask())(
            f"Plan 24 'Top 10' product lists for a US shopping page this week ({time.strftime('%B %Y')}). Each list is ONE "
            "product type (e.g. comforter sets, air fryers, dog beds), and the 24 types span many categories: home, "
            "bedding, kitchen, tech, toys, pets, outdoor, car, office, organization. Pick what people are buying right now "
            "(season, holidays, trends). Don't repeat these recent types: " + "; ".join(recent[:40]) + ". Recent searches: "
            + "; ".join(demand[:25]) + ". "
            "For each: {\"title\": \"Top 10 ...\" (under 60 characters), \"query\": a 2-4 word eBay search for new items, "
            "\"max_price\": number, \"board\": one of " + json.dumps(list(BOARDS)) + "}. No weapons, adult items, "
            "medicine, supplements, alcohol, tobacco or anything age-restricted. Reply JSON {\"topics\": [...]}.") or {}
        for t in r.get("topics") or []:
            if isinstance(t, dict) and str(t.get("title", "")).lower().startswith("top") and t.get("query"):
                topics.append({"title": str(t["title"])[:70], "query": str(t["query"])[:40],
                               "max_price": float(t.get("max_price") or 0) or None,
                               "board": t.get("board") if t.get("board") in BOARDS else "Gift Ideas"})
    except Exception:  # noqa: BLE001
        topics = []
    if len(topics) < 4:
        topics = [{"title": a, "query": b, "max_price": c, "board": d} for a, b, c, d in SEASONAL
                  if b not in recent[-8:]] or [{"title": a, "query": b, "max_price": c, "board": d} for a, b, c, d in SEASONAL]
    from . import guardrails
    topics = [t for t in topics if guardrails.check_product(t["title"] + " " + t["query"], "", avenue="affiliate")[0]][:24]
    out = {"ts": time.time(), "week": time.strftime("%Y-%m-%d"), "topics": topics, "strategy": STRATEGY,
           "sources": topsources.status()}
    db.set_setting("_toplist_plan", out)
    return out


def _labels(title, items, ask=None):
    """Short, plain product names (marketplace titles are keyword soup) and a one-line intro."""
    fallback = [re.sub(r"\s+", " ", re.sub(r"[|,/]+.*$", "", i["title"]))[:60].strip() for i in items]
    try:
        r = (ask or _ask())("Rewrite each marketplace listing title as a short, plain product name a person would say "
                            "(3-8 words, keep the brand if there is one, no hype, no claims). Also write a one-sentence, "
                            f"friendly intro for a list called {title!r}. Titles: " + json.dumps([i["title"] for i in items]) +
                            ". Reply JSON {\"intro\": \"...\", \"names\": [...same order...]}.") or {}
        names = [str(n).strip()[:70] for n in (r.get("names") or [])]
        intro = str(r.get("intro") or "").strip()[:200]
        if len(names) == len(items) and all(2 <= len(n.split()) <= 10 for n in names):
            return intro or f"Our picks for {title[7:]}.", names
    except Exception:  # noqa: BLE001
        pass
    return f"Our picks for {title[7:].lower()}, from top-rated US sellers.", fallback


def _price(i, fmt):
    """Price text, or Amazon's rule: no price unless it came from Amazon's API, so a nudge to check it instead."""
    if i.get("price"):
        return fmt.format(i["price"])
    return "Tap to see today's price and reviews." if fmt.startswith("About") else ""


def build(db, topic, find=None, ask=None, picks=None):
    """Make one list: find items, name them, save it, and create every platform's post (drafts until switched on)."""
    from . import social_composio as sc
    items, dropped = (find or topsources.find)(topic["query"], 10, None, topic.get("max_price"))
    if len(items) < 5:
        errs = "; ".join(f"{k}: {v}" for k, v in topsources.LAST_ERRORS.items())
        db.log("warn" if errs else "info", "toplists", f"'{topic['title']}': only {len(items)} items passed the quality bar; "
               f"skipped ({len(dropped)} dropped{'; ' + errs if errs else ''})")
        return {"ok": False, "why": "not enough items passed the quality bar", "dropped": dropped[:10]}
    if picks is None:
        picks = [] if find else topsources.amazon_picks(db, topic["query"])   # the owner's Amazon picks of this type lead
    items = (picks + items)[:10]
    amazon = any(i["source"] == "Amazon" for i in items)
    intro, names = _labels(topic["title"], items, ask)
    intro = _humane(intro, "social media intro")
    for i, n in zip(items, names):
        i["name"] = n
    lists = db.get_setting("_toplists") or []
    lid = (max([x["id"] for x in lists]) + 1) if lists else 1
    rec = {"id": lid, "ts": time.time(), "title": topic["title"], "topic": topic, "intro": intro,
           "items": [{k: i[k] for k in ("name", "price", "image", "url", "source")} for i in items], "posts": {}}
    c = {"id": f"toplist-{lid}", "title": topic["title"]}
    board = (db.get_setting("pinterest_boards") or BOARDS).get(topic.get("board") or "Gift Ideas") or BOARDS["Gift Ideas"]
    pins = 0
    for n, i in [(n, i) for n, i in enumerate(items, 1) if i["image"]][:3]:  # 3 pins a list (~36 a day), photos only
        kind = topic["title"][7:].split(" Under")[0]
        desc = (f"{i['name']}: #{n} on our list of the {kind.lower()} worth buying right now, from a top-rated US seller "
                f"on {i['source']}. {_price(i, 'About ${:.0f} when we checked; tap')} to see today's price and reviews. "
                f"More {kind.lower()} ideas on this board. #affiliate")
        sc.pin(db, board, i["image"], f"{i['name']} | {topic['title'][7:]}", desc, i["url"], c)
        pins += 1
    lines = "\n".join(f"{n}. {i['name']}{_price(i, ' (${:.0f})')}: {i['url']}" for n, i in enumerate(items, 1))
    photo = next(i["image"] for i in items if i["image"])
    assoc = "\nAs an Amazon Associate I earn from qualifying purchases." if amazon else ""
    cta = CTA[lid % len(CTA)]
    fb_cta = CTA[lid % len(CTA)]
    fb = (f"{topic['title']}\n\n{intro}\n\n{fb_cta}\n\n{lines}\n\nPrices change; check the listing. We earn a "
          "commission on purchases." + assoc + " #ad")
    fbr = sc.facebook_photo(db, photo, fb, c)
    ig_lines = "\n".join(f"{n}. {i['name']}" for n, i in enumerate(items, 1))
    tags = " ".join("#" + re.sub(r"[^a-z0-9]", "", w.lower()) for w in topic["title"][7:].split(" Under")[0].split()[:3])
    board_tag = "#" + re.sub(r"[^a-z0-9]", "", (topic.get("board") or "finds").lower().split("&")[0])
    ig = (f"{topic['title']}\n\n{intro}\n\n{ig_lines}\n\nShop all 10: link in bio 🛍️\n\n#ad {tags} {board_tag} #toplist "
          f"#founditon{items[0]['source'].lower()}" + assoc)
    igr = sc.instagram_image(db, photo, ig, c)
    rec["posts"] = {"pinterest": pins, "facebook": 1, "instagram": 1}
    if isinstance(fbr, dict):                          # live post ids: the comment helper answers on them
        rec["fb_post_id"] = str(fbr.get("post_id") or fbr.get("id") or "")
    if isinstance(igr, dict) and igr.get("id"):
        rec["ig_media_id"] = str(igr["id"])
    if picks:
        posted = db.get_setting("_amazon_picks_posted") or {}
        posted.update({i["url"]: time.time() for i in picks})
        db.set_setting("_amazon_picks_posted", dict(sorted(posted.items(), key=lambda kv: kv[1])[-300:]))
    db.set_setting("_toplist_types", ((db.get_setting("_toplist_types") or []) + [topic["query"]])[-60:])
    db.set_setting("_toplists", (lists + [rec])[-30:])
    db.log("info", "toplists", f"built '{topic['title']}' ({len(items)} items, {len(dropped)} dropped by the quality bar)")
    return {"ok": True, "list": rec, "dropped": dropped[:10]}


OWNER_GO = "2026-12-06"   # the owner said in chat to post affiliate lists everywhere ("post all, go crazy")


def _owner_go(db):
    """Once: switch on the platforms the owner approved in chat. He can still turn any of them off on Top lists,
    and a platform he turned off stays off (this only runs once)."""
    from . import social_composio as sc
    if db.get_setting("_toplists_go") == OWNER_GO:
        return
    for p in ("facebook", "instagram", "pinterest"):
        sc.set_live(db, p, True)
    db.set_setting("_toplists_go", OWNER_GO)
    db.log("info", "toplists", "posting switched on for Facebook, Instagram and Pinterest (owner approved in chat)")


def tick(db, find=None, ask=None):
    """Every 2 hours: build the next list in the plan (a fresh plan of new product types when it runs out)."""
    if find is None:
        _owner_go(db)
    if not any(topsources.status().values()) and find is None:
        return {"skipped": "no product source connected yet (eBay keys, or Amazon / Walmart API keys)"}
    p = plan(db, ask)
    done = {x["title"] for x in (db.get_setting("_toplists") or []) if x["ts"] >= p["ts"]}
    nxt = next((t for t in p["topics"] if t["title"] not in done), None)
    if not nxt:                                        # the plan ran out: make a fresh one (new product types)
        p = plan(db, ask, force=True)
        nxt = next((t for t in p["topics"] if t["title"] not in done), p["topics"][0] if p["topics"] else None)
    if not nxt:
        return {"skipped": "no topic available"}
    return build(db, nxt, find, ask)


def summary(db):
    p = db.get_setting("_toplist_plan") or {}
    from . import social_composio as sc
    drafts = db.get_setting("social_drafts") or []
    return {"strategy": STRATEGY, "plan": p.get("topics") or [], "week": p.get("week"), "sources": topsources.status(),
            "lists": list(reversed(db.get_setting("_toplists") or []))[:10],
            "platforms": {k: {"live": sc.live(db, k), "drafts": sum(1 for d in drafts if d.get("platform") == k)}
                          for k in ("pinterest", "facebook", "instagram")}}
