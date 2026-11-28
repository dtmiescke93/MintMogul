"""MIDAS faith storybooks: short, illustrated children's books retelling real stories from the Christian Bible,
the Hebrew Bible (Tanakh) and the Quran, each under its own imprint and invented pen names.

Care built in:
  - Retold faithfully from a named source passage, in simple words for the age; no invented miracles, words or
    events; a source page tells families where to read the full story. No scripture is copied (retold in our
    own words), so there are no translation-copyright issues.
  - Art rules per tradition: God is never pictured. Islamic books never picture prophets, angels or the Prophet's
    family and companions: the scene is shown instead (the ark, the sea, the whale, the web over the cave). Jewish
    and Christian books show people as gentle storybook figures. No text inside pictures.
  - Its own AUDITOR checks every book before it can be published: accuracy against the source, the art rules,
    reading level for the age (simplified if too hard), and "sounds like AI" (rewritten with the open-source
    humanizer if needed); the report is saved as audit.json. EVERY faith book waits for the owner's yes. Pen names are invented and never imitate real authors.
  - Books are labeled as retellings; KDP's AI-content questions are answered truthfully in the listing.
Ages: little (2-4) 10 pages, one short line each; young (4-6) 12 pages, two sentences; older (6-9) 14 pages, a short
paragraph + "what we learn" + "talk together" questions.
"""
import json
import random
import re
import time
from pathlib import Path

from . import config

IMPRINTS = {
    "christianity": {"imprint": "Little Lamp Books", "pen_names": ["Hollis Brightwater", "Ada Wrenfield", "Clement Oakhollow"],
                     "source_name": "the Bible", "category": "Children's Books > Religions > Christianity > Bible Stories"},
    "judaism": {"imprint": "Olive Branch Tales", "pen_names": ["Tova Lindenfield", "Ari Bellmont", "Shira Wexbrook"],
                "source_name": "the Torah and the Hebrew Bible", "category": "Children's Books > Religions > Judaism"},
    "islam": {"imprint": "Crescent Garden Books", "pen_names": ["Amina Rosedale", "Yusuf Halden", "Layla Brookmere"],
              "source_name": "the Quran", "category": "Children's Books > Religions > Islam"},
}
STORIES = {
    "christianity": [
        ("creation", "God Made Everything", "Genesis 1-2", "garden, sky, sea, animals, stars"),
        ("noah", "Noah and the Big Boat", "Genesis 6-9", "the ark, animals two by two, rain, rainbow"),
        ("joseph", "Joseph and His Colorful Coat", "Genesis 37-45", "desert, coat, Egypt, family hug"),
        ("baby-moses", "Baby Moses in the Basket", "Exodus 2", "river reeds, basket, princess"),
        ("david", "David and the Giant", "1 Samuel 17", "shepherd boy, sheep, sling, stones"),
        ("daniel", "Daniel and the Lions", "Daniel 6", "lions resting, den, sunrise"),
        ("jonah", "Jonah and the Great Fish", "Jonah 1-4", "stormy sea, great fish, city of Nineveh"),
        ("nativity", "The First Christmas", "Luke 2; Matthew 2", "stable, manger, star, shepherds, sheep"),
        ("lost-sheep", "The Lost Sheep", "Luke 15:3-7", "hills, one lost sheep, shepherd"),
        ("good-samaritan", "The Kind Traveler", "Luke 10:25-37", "road, donkey, helping hands"),
        ("five-loaves", "Five Loaves and Two Fish", "John 6:1-14", "hillside crowd, basket of bread and fish"),
        ("zacchaeus", "Zacchaeus in the Tree", "Luke 19:1-10", "sycamore tree, crowd, dinner table"),
    ],
    "judaism": [
        ("creation", "In the Beginning", "Genesis 1-2", "light, sky, sea, garden, animals, Shabbat rest"),
        ("noah", "Noah's Ark", "Genesis 6-9", "the ark, animals, dove with olive branch, rainbow"),
        ("abraham-tent", "Abraham's Open Tent", "Genesis 18:1-8", "desert tent, guests, bread, welcome"),
        ("joseph", "Joseph and His Brothers", "Genesis 37-45", "coat, dreams, Egypt, family"),
        ("baby-moses", "Moses in the Basket", "Exodus 2", "Nile reeds, basket, Miriam watching"),
        ("exodus", "Crossing the Sea", "Exodus 12-15", "matzah, the sea parting, Miriam's song"),
        ("ruth", "Ruth's Kindness", "Book of Ruth", "wheat fields, harvest, two women walking"),
        ("david", "David and Goliath", "1 Samuel 17", "shepherd, sling, valley"),
        ("jonah", "Jonah's Big Lesson", "Book of Jonah", "ship, great fish, city, gourd plant"),
        ("esther", "Brave Queen Esther", "Book of Esther", "palace, crown, feast, Purim joy"),
        ("daniel", "Daniel and the Lions", "Daniel 6", "lions, den, window facing Jerusalem"),
        ("hanukkah", "The Little Jar of Oil", "Talmud, Shabbat 21b; 1 Maccabees 4", "Temple menorah, small jar, eight lights"),
    ],
    "islam": [
        ("nuh", "Prophet Nuh and the Ark", "Quran 11:25-49; 71", "the ark on waves, animals in pairs, a mountain"),
        ("yunus", "Prophet Yunus and the Whale", "Quran 21:87-88; 37:139-148", "dark sea, a great whale, a gourd plant on the shore"),
        ("baby-musa", "Baby Musa on the River", "Quran 28:7-13", "river, a basket among reeds, a palace by the water"),
        ("musa-sea", "The Sea Opens", "Quran 26:52-68", "the sea parting into a dry path"),
        ("yusuf", "Prophet Yusuf's Patience", "Quran, Surah Yusuf (12)", "a well, stars and moon from his dream, Egypt's grain stores"),
        ("ibrahim-fire", "The Fire That Was Cool", "Quran 21:51-70", "idols broken, a fire made cool and safe"),
        ("ants", "Prophet Sulayman and the Ants", "Quran 27:15-19", "a valley of ants, marching army far away"),
        ("elephant", "The Year of the Elephant", "Quran, Surah Al-Fil (105)", "Kaaba in the distance, an elephant, flocks of birds"),
        ("cave", "The Spider and the Cave", "Quran 9:40", "a cave mouth, a spider's web, a dove's nest"),
        ("maryam-palm", "Maryam and the Date Palm", "Quran 19:22-26", "a date palm, fresh dates, a stream"),
        ("kahf", "The Sleepers in the Cave", "Quran 18:9-26", "a cave, a dog resting at the entrance, sunlight moving"),
    ],
}
AGES = {"little": {"ages": "2-4", "pages": 10, "words": "one short sentence (max 12 words)", "age_n": 3},
        "young": {"ages": "4-6", "pages": 12, "words": "two short sentences (max 30 words)", "age_n": 5},
        "older": {"ages": "6-9", "pages": 14, "words": "a short paragraph (40-60 words)", "age_n": 7}}
ART_RULES = {
    "christianity": "Never picture God. People appear as gentle, simple storybook figures in clothing of the time.",
    "judaism": "Never picture God. People appear as gentle, simple storybook figures in clothing of the time.",
    "islam": ("Show NO people at all: no prophets, no angels, no faces or figures of any person. Picture only the "
              "setting, nature, animals and objects (the ark, the sea, the whale, the web, the palm). Never picture God."),
}
STYLE = ("soft watercolor children's picture book illustration, warm gentle colors, simple shapes, calm and respectful, "
         "no text, no letters, no words in the picture")


def _out(slug):
    d = Path(config.SECRETS_PATH).parent / "books" / "faith" / slug
    d.mkdir(parents=True, exist_ok=True)
    return d


def queue(db):
    return db.get_setting("faith_queue") or []


# ------------------------------------------------------------------------------------------------ writing
def write(tradition, story, age, brain):
    key, title, source, scenes = story
    a = AGES[age]
    imp = IMPRINTS[tradition]
    ask = (f"Retell the story '{title}' from {imp['source_name']} ({source}) as a children's picture book for ages "
           f"{a['ages']}. Stay faithful to the source: no invented miracles, speeches or events; you may only add gentle "
           f"framing (feelings, simple descriptions). Use respectful wording that families of this faith use (for "
           f"example 'Prophet' and the names used in {imp['source_name']}). Exactly {a['pages']} story pages, each with "
           f"{a['words']} and a picture description that follows this rule: {ART_RULES[tradition]} Scenes to draw from: "
           f"{scenes}. Do not copy scripture word for word; retell in your own simple words.\n"
           'JSON {"title": "...", "subtitle": "A ... Story for Kids", "pages": [{"text": "...", "picture": "..."}], '
           '"lesson": "one sentence: what we learn", "questions": ["3 short talk-together questions"], '
           '"description": "store description, 60-90 words, for parents"}')
    book = brain(ask) or {}
    pages = [p for p in (book.get("pages") or []) if isinstance(p, dict) and p.get("text")][:a["pages"]]
    if len(pages) < a["pages"] - 2:
        return None
    book["pages"] = pages
    return book


def review(tradition, story, book, brain):
    """Accuracy + respect check against the source. Returns (ok, problems)."""
    key, title, source, _ = story
    v = brain(f"You are a careful reviewer for a {tradition} children's book retelling '{title}' ({source}). Check: "
              f"1) every event matches the source as this faith's tradition tells it, nothing invented; 2) wording is "
              f"respectful and suitable for children; 3) picture descriptions follow: {ART_RULES[tradition]} "
              'JSON {"ok": true/false, "problems": ["..."]}\n\nBOOK:\n' + json.dumps(book)[:9000]) or {}
    probs = [str(p) for p in (v.get("problems") or [])][:8]
    pics = " ".join(p.get("picture", "") for p in book["pages"]).lower()
    pics = re.sub(r"\b(no|without|not showing any)\s+(people|persons?|figures?|faces?|humans?)\b", "", pics)
    if re.search(r"\bgod\b|\ballah\b(?! ?'s)|\bhashem\b", pics) and re.search(r"\b(face|figure|shown|depict|portrait)\b", pics):
        probs.append("a picture description may depict God")
    if tradition == "islam" and re.search(r"\b(prophet|angel|man|woman|boy|girl|person|people|face|figure|he |she )\b", pics):
        probs.append("Islamic book picture descriptions must show no people")
    return (bool(v.get("ok", False)) and not probs), probs


# ------------------------------------------------------------------------------------------------ auditor
GRADE_MAX = {"little": 2.0, "young": 3.0, "older": 5.0}


def _hq():
    import sys
    sys.path.append(str(Path(__file__).resolve().parents[2]))


def audit(tradition, story, book, age, brain):
    """The faith books' own auditor: accuracy vs the source, reading level for the age, 'sounds like AI' (humanized
    if needed), art rules, disclosure. Returns a report; the book only reaches the owner's yes queue with it."""
    _hq()
    from hq import humanizer
    rep = {"checks": {}, "fixed": []}
    ok, probs = review(tradition, story, book, brain)
    rep["checks"]["accuracy_and_art"] = {"pass": ok, "notes": probs}
    for i, pg in enumerate(book["pages"]):                       # humanize page text that reads like AI
        sc, _ = humanizer.ai_score(pg["text"])
        if sc >= 25:
            new, b, a = humanizer.humanize(pg["text"], f"children's book page for ages {AGES[age]['ages']}",
                                           "Keep it simple, gentle and true to the story.")
            if a < b:
                pg["text"] = new
                rep["fixed"].append(f"page {i + 1}: AI-sounding text rewritten ({b} -> {a})")
    all_text = " ".join(p["text"] for p in book["pages"])
    score, why = humanizer.ai_score(all_text)
    rep["checks"]["sounds_human"] = {"pass": score < 25, "score": score, "notes": why}
    grade = humanizer.reading_grade(all_text)
    rep["checks"]["reading_level"] = {"pass": grade <= GRADE_MAX[age], "grade": grade, "max": GRADE_MAX[age]}
    if grade > GRADE_MAX[age]:                                   # simplify once if too hard for the age
        easier = brain(f"Make these page texts simpler for ages {AGES[age]['ages']} (grade {GRADE_MAX[age]} or lower). Keep "
                       f"every event. JSON {{\"pages\": [\"text\", ...]}} with the same number of pages.\n\n"
                       + json.dumps([p["text"] for p in book["pages"]])) or {}
        texts = easier.get("pages") or []
        if len(texts) == len(book["pages"]):
            for pg, t in zip(book["pages"], texts):
                pg["text"] = str(t)
            grade = humanizer.reading_grade(" ".join(p["text"] for p in book["pages"]))
            rep["checks"]["reading_level"] = {"pass": grade <= GRADE_MAX[age], "grade": grade, "max": GRADE_MAX[age]}
            rep["fixed"].append(f"simplified for the age (grade now {grade})")
    rep["pass"] = all(c["pass"] for c in rep["checks"].values())
    return rep


# ------------------------------------------------------------------------------------------------ pictures
def _fit(path, ratio):
    """Center-crop a picture to the page's picture box (no stretching)."""
    from PIL import Image
    im = Image.open(path)
    w, h = im.size
    if w / h > ratio:
        nw = int(h * ratio)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w / ratio)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im.convert("RGB").save(path, "JPEG", quality=88)


def picture(tradition, desc, out_jpg, seed, db=None):
    """Full-color picture from the free AI image engines; drawn-scene fallback if none answers."""
    from PIL import Image
    prompt = f"{STYLE}. {desc}. Rule: {ART_RULES[tradition]}"
    try:
        from .studio import forge
        for eng in forge.chain(db):
            try:
                raw = forge.generate(prompt, seed, eng)
                if raw:
                    import io
                    Image.open(io.BytesIO(raw)).convert("RGB").save(out_jpg, "JPEG", quality=88)
                    return "ai"
            except Exception:
                continue
    except Exception:
        pass
    from .channels import scene_image
    d = desc.lower()
    kind = ("sea" if re.search(r"sea|ark|whale|fish|boat|river|wave|ship", d) else "dusk" if re.search(r"palm|date|desert|tent|sand", d)
            else "night" if re.search(r"star|night|moon|cave", d) else "forest" if re.search(r"garden|tree|field|wheat|valley|hill", d) else "dusk")
    im = scene_image(kind, seed, (1200, 900))
    props(im, d)
    im.save(out_jpg, "JPEG", quality=88)
    return "drawn"


def props(im, d):
    """Simple storybook props drawn on the fallback scene, chosen from the picture description (no people)."""
    from PIL import ImageDraw
    g = ImageDraw.Draw(im)
    W, H = im.size
    if re.search(r"rainbow", d):
        for i, c in enumerate([(230, 80, 80), (240, 160, 60), (240, 220, 80), (90, 190, 110), (80, 140, 220), (150, 100, 200)]):
            g.arc((W * .15 + i * 14, H * .2 + i * 14, W * .85 - i * 14, H * 1.1 - i * 14), 180, 360, fill=c, width=14)
    if re.search(r"\bsun|sunrise|morning", d):
        g.ellipse((W * .75, H * .1, W * .9, H * .3), fill=(250, 210, 90))
    if re.search(r"\bark\b", d):
        g.polygon([(W * .2, H * .62), (W * .8, H * .62), (W * .7, H * .78), (W * .3, H * .78)], fill=(130, 85, 50))
        g.rectangle((W * .35, H * .48, W * .65, H * .62), fill=(160, 110, 70))
        g.polygon([(W * .33, H * .48), (W * .5, H * .38), (W * .67, H * .48)], fill=(110, 70, 40))
        for i in range(4):
            g.ellipse((W * (.38 + i * .07), H * .52, W * (.42 + i * .07), H * .56), fill=(250, 235, 200))
    elif re.search(r"ship|boat", d):
        g.polygon([(W * .35, H * .62), (W * .65, H * .62), (W * .58, H * .72), (W * .42, H * .72)], fill=(120, 80, 45))
        g.line((W * .5, H * .62, W * .5, H * .35), fill=(90, 60, 35), width=8)
        g.polygon([(W * .5, H * .37), (W * .62, H * .58), (W * .5, H * .58)], fill=(245, 240, 225))
    if re.search(r"whale|great fish", d):
        g.ellipse((W * .25, H * .7, W * .7, H * .9), fill=(70, 100, 150))
        g.polygon([(W * .68, H * .8), (W * .82, H * .7), (W * .8, H * .9)], fill=(70, 100, 150))
        g.ellipse((W * .32, H * .76, W * .34, H * .785), fill=(20, 20, 30))
    if re.search(r"palm|date", d):
        g.line((W * .2, H, W * .24, H * .45), fill=(110, 80, 50), width=22)
        for a in range(6):
            import math
            x2, y2 = W * .24 + math.cos(a) * W * .14, H * .45 + math.sin(a) * H * .1 - H * .02
            g.line((W * .24, H * .45, x2, y2), fill=(60, 130, 70), width=16)
    if re.search(r"gourd|plant|leaf|leafy", d) and not re.search(r"palm", d):
        g.ellipse((W * .6, H * .7, W * .85, H * .85), fill=(70, 150, 80))
    if re.search(r"city|palace|nineveh|egypt|temple", d):
        for i in range(6):
            x = W * (.1 + i * .13)
            h = H * (.18 + (i % 3) * .06)
            g.rectangle((x, H * .62 - h, x + W * .1, H * .62), fill=(215, 190, 150))
            g.rectangle((x + W * .035, H * .62 - h * .45, x + W * .065, H * .62), fill=(150, 110, 80))
    if re.search(r"\btent\b", d):
        g.polygon([(W * .3, H * .75), (W * .5, H * .45), (W * .7, H * .75)], fill=(190, 140, 90))
    if re.search(r"basket", d):
        g.ellipse((W * .4, H * .7, W * .6, H * .8), fill=(190, 150, 80))
    if re.search(r"star|moon", d) and kind_is_dark(im):
        g.ellipse((W * .8, H * .08, W * .9, H * .2), fill=(245, 240, 215))


def kind_is_dark(im):
    return sum(im.getpixel((10, 10))) < 250


# ------------------------------------------------------------------------------------------------ build
def build(db, tradition, story_key=None, age="young", brain=None, seed=None):
    """Write, review, illustrate and lay out one book. Returns the queue item (status 'needs_yes')."""
    from .studio import draw
    if brain is None:
        from . import llm
        brain = lambda p: llm.ask_json(p, system="Answer with one JSON object only.")   # noqa: E731
    stories = STORIES[tradition]
    story = next((s for s in stories if s[0] == story_key), None) or random.Random(seed).choice(stories)
    book = write(tradition, story, age, brain)
    if not book:
        return None
    rep = audit(tradition, story, book, age, brain)
    if not rep["checks"]["accuracy_and_art"]["pass"]:           # one rewrite with the auditor's notes
        notes = rep["checks"]["accuracy_and_art"]["notes"]
        book2 = write(tradition, story, age, lambda p: brain(p + "\n\nFix these problems: " + "; ".join(notes)))
        if book2:
            book, rep = book2, audit(tradition, story, book2, age, brain)
    ok = rep["pass"]
    probs = [n for c in rep["checks"].values() for n in (c.get("notes") or [])]
    imp = IMPRINTS[tradition]
    seed = seed or int(time.time()) % 100000
    pen = random.Random(f"{tradition}{story[0]}").choice(imp["pen_names"])
    title = str(book.get("title") or story[1])[:80]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{tradition}-{story[0]}-{age}").strip("-")
    d = _out(slug)
    W, H = 612, 612                                              # 8.5 x 8.5 in square picture book
    pages, used_ai = [], False
    cover_img = d / "cover_front.jpg"
    used_ai |= picture(tradition, f"{story[3]}, cover picture", cover_img, seed, db) == "ai"
    _fit(cover_img, (W - 72) / (H - 220))
    c = draw.Page(W, H, bg=(252, 248, 240))
    c.image(str(cover_img), 36, 150, W - 72, H - 220)
    c.label(W / 2, 90, 26, title, bold=True, center=True)
    c.label(W / 2, 120, 13, str(book.get("subtitle") or "")[:70], center=True)
    c.label(W / 2, H - 40, 12, f"by {pen}  ·  {imp['imprint']}", center=True)
    pages.append(c)
    for i, pg in enumerate(book["pages"]):
        img = d / f"page_{i + 1:02d}.jpg"
        used_ai |= picture(tradition, pg.get("picture") or story[3], img, seed + i + 1, db) == "ai"
        _fit(img, (W - 72) / int(H * .62))
        p = draw.Page(W, H, bg=(255, 255, 255))
        p.image(str(img), 36, 36, W - 72, int(H * .62))
        y = int(H * .62) + 70
        for ln in _wrap(pg["text"], 58 if age != "little" else 40):
            p.label(W / 2, y, 15 if age != "little" else 20, ln, center=True)
            y += 22 if age != "little" else 28
        p.label(W / 2, H - 22, 9, str(i + 1), center=True)
        pages.append(p)
    end = draw.Page(W, H, bg=(252, 248, 240))
    y = 90
    end.label(W / 2, y, 18, "What we learn", bold=True, center=True)
    for ln in _wrap(str(book.get("lesson", "")), 60):
        y += 24
        end.label(W / 2, y, 14, ln, center=True)
    if age == "older" and book.get("questions"):
        y += 50
        end.label(W / 2, y, 16, "Talk together", bold=True, center=True)
        for q in book["questions"][:3]:
            for ln in _wrap(f"- {q}", 64):
                y += 22
                end.label(W / 2, y, 12, ln, center=True)
    y += 60
    for ln in _wrap(f"This story is retold for children from {imp['source_name']} ({story[2]}). "
                    f"Read the full story together with your family.", 70):
        end.label(W / 2, y, 11, ln, center=True)
        y += 18
    end.label(W / 2, H - 50, 9, f"© {time.strftime('%Y')} {imp['imprint']}. Written by {pen} (pen name).", center=True)
    end.label(W / 2, H - 36, 9, "Created with the help of AI tools and reviewed before publishing.", center=True)
    pages.append(end)
    draw.write_pdf(pages, str(d / "interior.pdf"), title=title, author=pen)
    listing = {"title": title, "subtitle": book.get("subtitle", ""), "author": pen, "imprint": imp["imprint"],
               "description": book.get("description", ""), "reading_age": AGES[age]["ages"], "category": imp["category"],
               "keywords": [f"{story[1].lower()} for kids", f"{tradition} children's books", "bible stories for kids"
                            if tradition == "christianity" else f"{tradition} stories for kids", f"ages {AGES[age]['ages']}"],
               "trim": "8.5 x 8.5 in, premium color", "pages": len(pages),
               "ai_content_disclosure": {"text": "AI-generated, reviewed and edited", "images": "AI-generated" if used_ai else "none (drawn by MIDAS)"}}
    (d / "listing.json").write_text(json.dumps(listing, indent=1))
    (d / "audit.json").write_text(json.dumps(rep, indent=1))
    (d / "pages.json").write_text(json.dumps([p["text"] for p in book["pages"]]))     # for read-along videos
    item = {"id": slug + f"-{seed}", "tradition": tradition, "story": story[0], "age": age, "title": title, "author": pen,
            "imprint": imp["imprint"], "dir": str(d), "review_ok": ok, "review_notes": probs, "audit": {
                k: v.get("pass") for k, v in rep["checks"].items()}, "fixed": rep["fixed"], "status": "needs_yes",
            "ts": time.time()}
    q = queue(db)
    q.append(item)
    db.set_setting("faith_queue", q[-200:])
    db.log("info", "faith", f"{tradition} book ready for your yes: {title} by {pen} (review {'passed' if ok else 'has notes'})")
    return item


def _wrap(s, n):
    out, cur = [], ""
    for w in str(s).split():
        if len(cur) + len(w) + 1 > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return out + ([cur] if cur else [])


SEASON_STORIES = {"Christmas": ("christianity", "nativity"), "Easter": ("christianity", "creation"),
                  "Ramadan": ("islam", "nuh"), "Eid al-Fitr": ("islam", "yunus"),
                  "Hanukkah": ("judaism", "hanukkah"), "Passover": ("judaism", "exodus"), "Purim": ("judaism", "esther")}


def run(db, brain=None, now=None):
    """Every 2 days: one new book, rotating faiths, ages and stories (the season's story first). Owner approves each."""
    if str(config.secret("FAITH_BOOKS", "on")).lower() in ("0", "off", "false"):
        return None
    now = now or time.time()
    last = float(db.get_setting("faith_last") or 0)
    if now - last < 2 * 86400 or len([i for i in queue(db) if i["status"] == "needs_yes"]) >= 6:
        return None
    done = {(i["tradition"], i["story"], i["age"]) for i in queue(db)}
    n = int(now // (2 * 86400))
    tradition = list(IMPRINTS)[n % 3]
    age = list(AGES)[(n // 3) % 3]
    pick = None
    try:
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from hq import seasons
        for e in seasons.phase():
            s = SEASON_STORIES.get(e["event"])
            if s and e["phase"] in ("prepare", "promote") and (s[0], s[1], age) not in done:
                tradition, pick = s
                break
    except Exception:
        pass
    if not pick:
        pick = next((s[0] for s in STORIES[tradition] if (tradition, s[0], age) not in done), None)
    if not pick:
        return None
    item = build(db, tradition, pick, age, brain)
    db.set_setting("faith_last", now)
    return item


def decide(db, item_id, approve):
    """Owner's yes makes it a MIDAS product (KDP upload task with the files); no deletes it."""
    q = queue(db)
    for i in q:
        if i["id"] == item_id and i["status"] == "needs_yes":
            i["status"] = "approved" if approve else "rejected"
            if approve:
                pid = db.insert("products", name=i["title"], avenue="kdp_books", niche=f"faith:{i['tradition']}",
                                status="testing", data={"faith": True, "dir": i["dir"], "author": i["author"], "imprint": i["imprint"]})
                i["product_id"] = pid
                tasks = db.get_setting("_human_tasks") or []
                tasks.append({"title": f"Upload '{i['title']}' to KDP (files + listing in {i['dir']})", "done": False, "ts": time.time()})
                db.set_setting("_human_tasks", tasks[-100:])
    db.set_setting("faith_queue", q)
    return [i for i in q if i["id"] == item_id]
