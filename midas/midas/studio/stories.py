"""Story engine: turns a theme into a real coloring-book story.

A named hero (always the same character design on every page) and friends go through
a storyline across themed scenes, one captioned illustration per page, ending with goodnight.
All characters and stories are original; the fairy tales are public-domain stories retold in our own words.
"""
import math
import random

from . import boldeasy, refine, characters as C, dedupe, dress, people, quality, scenes as S
from .draw import Page


def compose(scene, actors, caption, seed, age=6):
    """Build one page the way published kids' books are built for this age (see quality.PROFILES):
    line weight, how much background, how many spaces to color and how big they must be.
    Every allowed variant is measured; the first that meets all rules wins, else the closest one."""
    pname, pr = quality.profile(age)
    if scene in S.SLOTS and not any(a.get("fixed") for a in actors):
        one, two = S.SLOTS[scene]
        if len(actors) == 1:
            actors = [dict(actors[0], x=one)]
        elif len(actors) == 2:
            actors = [dict(actors[0], x=two[0], H=actors[0].get("H", 270) * .92), dict(actors[1], x=two[1], H=actors[1].get("H", 225) * .92)]
    if pname == "toddler" and not any(a.get("fixed") for a in actors):
        actors = actors[:1]                                                      # toddlers: one big subject per page
    best = None
    for level in pr["levels"]:
        C.DETAIL = 2 if level == 0 else 1 if level in (1, 2) else 0
        S.LEVEL = min(level, 3)
        bg = Page()
        portrait = level == 4
        g = 600 if portrait else (S.SCENES[scene](bg, random.Random(seed)) if scene else 600)
        early_fixes = refine.fix_frame(bg)[0] if not portrait else []   # scenery inside the frame before anything is placed
        if portrait:      # a gentle hill edge-to-edge closes the floor into one big space
            bg.poly([(32, g + 4)] + [(x, g - 10 * math.sin((x - 32) / 552 * math.pi)) for x in range(40, 581, 20)] + [(580, g + 4)], 4)
        if len(actors) == 1 and (portrait or level == 3):
            cast_here = [dict(actors[0], x=306)]
        elif portrait and len(actors) == 2:      # keep everyone the caption names, just side by side
            cast_here = [dict(actors[0], x=215), dict(actors[1], x=410, flip=True)]
        else:
            cast_here = actors
        want = boldeasy.props_for(caption, [a.get("hold") for a in cast_here])
        scale = pr["H"] * (1.15 if portrait else 1.0) * {1: (1.15 if pname == "toddler" else .98), 2: .86}.get(len(cast_here), .76)   # cast ~half the page, room for scenery
        if want:              # leave real room for the thing the caption talks about
            scale *= .8 if len(cast_here) == 1 else .86
            if len(cast_here) == 1:
                cast_here = [dict(cast_here[0], x=205)]
            else:
                cast_here = [dict(a, x=a["x"] - 45 - 20 * k) for k, a in enumerate(cast_here)]
        for attempt in range(5):     # everything (incl. held kites/balloons) must sit inside the frame
            fg = Page()
            spans = []
            for a in cast_here:
                H = min(520, a.get("H", 280) * scale * (1.0 if len(cast_here) == 1 else .95))
                st = len(fg.ops)
                C.critter(fg, a["species"], a["x"], g + 6, H, pose=a.get("pose", "idle"), expr=a.get("expr", "happy"),
                          flip=a.get("flip", False), acc=a.get("acc", ()), hold=a.get("hold"))
                spans.append(fg.bbox(st, len(fg.ops)))
            # the critic's rule for the cast: friends stand side by side, never drawn on top of each other
            order = sorted(range(len(spans)), key=lambda i: cast_here[i]["x"])
            clash = max([spans[order[k]][2] - spans[order[k + 1]][0] for k in range(len(order) - 1)
                         if spans[order[k]] and spans[order[k + 1]]] or [0])
            if clash > 6 and attempt < 4:
                need = clash + 10
                span = max(b[2] for b in spans if b) - min(b[0] for b in spans if b)
                if span + need <= 515:                   # room: spread them apart around the middle
                    mid = (len(order) - 1) / 2
                    step = need / max(1, len(order) - 1)
                    cast_here = [dict(a, x=a["x"] + (order.index(i) - mid) * step) for i, a in enumerate(cast_here)]
                else:
                    scale *= .88
                continue
            bb = fg.bbox()
            if not bb or (bb[0] >= 45 and bb[2] <= 567 and bb[1] >= 45):
                break
            if bb[2] > 567 or bb[0] < 45:   # slide the cast sideways first, then shrink
                shift = (567 - bb[2]) if bb[2] > 567 else (45 - bb[0])
                if bb[2] - bb[0] < 515:
                    cast_here = [dict(a, x=a["x"] + shift) for a in cast_here]
                    continue
            scale *= .9
        keep = [b for b in (fg.bbox(i, i + 1) for i in range(len(fg.ops))) if b]
        S.clear_around(bg, keep)
        if True:                                                            # big scenery standing behind the cast
            dress.backdrop(bg, scene, g, keep, pname, random.Random(seed * 13 + level), line_w=4.5)
        cs = len(bg.ops)
        bg.ops += fg.ops
        if fg.ops:
            bg.groups.append((cs, len(bg.ops), "cast"))
        quality.thicken(bg, pr["lw"])
        page_frame(bg, caption)
        prng = random.Random(seed * 7 + level)
        cast_h = max(60, g - min(b[1] for b in keep)) if keep else 250             # everything is sized against the cast
        min_obj = {"toddler": 45, "preschool": 34, "early": 27}.get(pname, 22)
        for kw, fn in want:   # the thing the caption talks about: right place, right size
            flying = kw in boldeasy.FLYING
            size = max(min_obj, boldeasy.PROP_SCALE.get(kw, .35) * cast_h * .5 * (1.25 if pname == "toddler" else 1))
            boldeasy.place_prop(bg, fn, size, g, prng, 4.5 * pr["lw"], flying=flying, min_size=min_obj)
        night = any(w in caption.lower() for w in ("goodnight", "night", "dream", "bedtime"))
        dress.dress(bg, scene, g, pname, prng, line_w=4.5 * pr["lw"], level=level, cast_h=cast_h, night=night)
        fsize, fmax = boldeasy.FILL[pname]
        boldeasy.fill_space(bg, "night" if night and scene != "bedroom" else scene, g, min(fsize, cast_h * .16), fmax, prng,
                            line_w=4.5 * pr["lw"])
        rep = refine.refine(bg, scene, caption, age)        # the critic: slide/shrink/remove, story fit, trim safety
        rep["actions"] = early_fixes + rep["actions"]
        q = dict(bg.quality)
        if not rep["ok"]:
            q.update(ok=False, penalty=q.get("penalty", 0) + 100)
        bg.quality = {**q, "level": level}
        # keep the RICHEST page that passes (most to color), else the one closest to passing
        if best is None or (q["ok"] and (not best.quality["ok"] or q["regions"] > best.quality["regions"])) or \
                (not q["ok"] and not best.quality["ok"] and q["penalty"] < best.quality["penalty"]):
            best = bg
        if q["ok"] and len([1 for _ in range(1)]) and level >= 1 and best.quality["ok"]:
            break                                       # a passing full scene (level 0/1) is as rich as it gets
    C.DETAIL, S.LEVEL = 2, 0
    best.meta = {**(getattr(best, "meta", None) or {}), "species": [a["species"] for a in actors], "hold": actors[0].get("hold"), "caption": caption, "scene": scene,
                 "fixed_layout": any(a.get("fixed") for a in actors)}
    return best


NAMES = {
    "dino": ["Dotty", "Dexter", "Dino Dan", "Daisy"], "unicorn": ["Luna", "Sparkle", "Twinkle", "Star"],
    "bear": ["Benny", "Bella", "Bruno"], "bunny": ["Bonnie", "Hopper", "Pip"], "cat": ["Kiki", "Milo", "Mittens"],
    "puppy": ["Pepper", "Biscuit", "Max"], "fox": ["Finn", "Fifi"], "pig": ["Penny", "Peanut"], "mouse": ["Momo", "Minnie Mo"],
    "panda": ["Ping", "Bao"], "lion": ["Leo", "Lulu"], "owl": ["Olive", "Oscar"], "penguin": ["Pippa", "Pablo"],
    "frog": ["Freddie", "Fern"], "elephant": ["Ellie", "Elmo Jr"], "dragon": ["Ember", "Drake"], "monkey": ["Momo", "Mango"],
    "capybara": ["Cappy", "Coco"], "axolotl": ["Axel", "Lottie"], "sheep": ["Sunny", "Woolly"], "cow": ["Clover", "Moo-Moo"],
    "octopus": ["Ollie", "Inky"], "whale": ["Wally", "Wendy"], "robot": ["Bolt", "Beep"], "alien": ["Zip", "Zara"],
    "wolf": ["Wolfie"], "turtle": ["Tilly", "Toby"], "duck": ["Daisy Duck", "Dash"],
}
NAMES["mouse"] = ["Momo", "Nibbles"]
NAMES["elephant"] = ["Ellie", "Peanut"]
HERO_NAMES = ["Captain Paws", "Thunder Pup", "Super Sprinkles", "Rocket Rex", "Mighty Muffin", "Star Spark", "Captain Comet", "Zoom Zoom"]

# caption bank per scene: (text, pose, hold, with_friend, expr)
BANK = {
    "bedroom": [("Good morning! {hero} wakes up ready for a big adventure.", "cheer", None, False, "grin"),
                ("{hero} reads a favorite book before bed.", "hold", "book", False, "happy")],
    "park": [("{hero} flies a kite high in the sky.", "hold", "kite", False, "grin"),
             ("{hero} and {friend} play together in the park.", "wave", None, True, "happy"),
             ("{hero} smells the flowers in the park.", "idle", None, False, "happy")],
    "beach": [("{hero} builds a sandcastle at the beach.", "hold", "shovel", False, "happy"),
              ("A cold ice cream on a sunny day. Yum!", "hold", "ice_cream", False, "grin"),
              ("{hero} and {friend} wave at a little boat.", "wave", None, True, "happy")],
    "space": [("{hero} zooms into space!", "cheer", None, False, "grin"),
              ("{hero} meets a friendly alien named {friend}.", "wave", None, True, "surprised"),
              ("So many stars! {hero} makes a wish.", "hold", "star_wand", False, "happy")],
    "farm": [("{hero} visits the farm to say hello.", "wave", None, True, "happy"),
             ("{hero} helps {friend} with the farm chores.", "idle", None, True, "grin")],
    "forest": [("{hero} explores the quiet forest.", "idle", None, False, "surprised"),
               ("{hero} and {friend} find tiny mushrooms.", "wave", None, True, "happy")],
    "underwater": [("{hero} swims down under the sea.", "cheer", None, False, "grin"),
                   ("{hero} finds a shiny treasure!", "hold", "present", False, "surprised"),
                   ("{hero} meets {friend} near the coral.", "wave", None, True, "happy")],
    "castle": [("{hero} arrives at a magical castle.", "wave", None, False, "surprised"),
               ("{hero} and {friend} have a royal tea party.", "hold", "present", True, "grin"),
               ("{hero} is crowned for being so kind!", "cheer", None, False, "grin"),
               ("{hero} waves a sparkly star wand.", "hold", "star_wand", False, "happy")],
    "party": [("Surprise! It's a party for {hero}!", "cheer", None, True, "grin"),
              ("{hero} gives {friend} a special present.", "hold", "present", True, "happy")],
    "garden": [("{hero} picks a pretty flower in the garden.", "hold", "flower", False, "happy"),
               ("{hero} says hi to a little snail.", "wave", None, False, "happy")],
    "winter": [("{hero} builds a snowman with {friend}.", "wave", None, True, "grin"),
               ("Snowflakes everywhere! {hero} loves winter.", "cheer", None, False, "grin")],
    "town": [("{hero} walks through town to meet friends.", "wave", None, True, "happy"),
             ("{hero} helps {friend} find the way home.", "idle", None, True, "happy")],
    "jungle": [("{hero} stomps through the jungle. Stomp, stomp!", "run", None, False, "grin"),
               ("{hero} finds a mysterious egg!", "idle", None, False, "surprised"),
               ("{hero} and {friend} spot a smoky volcano.", "wave", None, True, "surprised")],
    "hero_city": [("{hero} flies over the city to help!", "fly", None, False, "grin"),
                  ("{hero} and {friend} team up to save the day.", "cheer", None, True, "grin"),
                  ("Every hero needs a friend. Thank you, {friend}!", "wave", None, True, "happy")],
}

THEMES = {
    "dinosaurs":     dict(hero=["dino"], friends=["dino", "dragon", "turtle"], scenes=["jungle", "beach", "forest", "park", "party"], acc=[]),
    "unicorns":      dict(hero=["unicorn"], friends=["bunny", "cat", "unicorn"], scenes=["castle", "garden", "park", "party"], acc=["bow"]),
    "superheroes":   dict(hero=["puppy", "cat", "bear", "fox", "panda"], friends=["bunny", "robot", "owl"], scenes=["hero_city", "town", "park", "space"],
                          acc=["cape", "mask", "emblem:star"], hero_names=True),
    "under the sea": dict(hero=["octopus"], friends=["whale", "axolotl", "turtle"], scenes=["underwater", "beach"], acc=[]),
    "space":         dict(hero=["bunny", "bear", "robot"], friends=["alien", "robot"], scenes=["space", "town", "park"], acc=["helmet"]),
    "farm friends":  dict(hero=["pig", "sheep", "cow"], friends=["duck", "sheep", "cow", "pig"], scenes=["farm", "garden", "park"], acc=["scarf"]),
    "forest friends": dict(hero=["fox", "bear", "owl"], friends=["bunny", "owl", "mouse"], scenes=["forest", "garden", "park"], acc=[]),
    "pets":          dict(hero=["puppy", "cat"], friends=["cat", "puppy", "bunny", "mouse"], scenes=["town", "park", "garden", "party"], acc=["bow"]),
    "winter fun":    dict(hero=["penguin", "bear"], friends=["penguin", "bunny"], scenes=["winter", "town", "party"], acc=["scarf"]),
    "birthday party": dict(hero=["bear", "bunny", "cat"], friends=["panda", "puppy", "mouse"], scenes=["party", "park", "garden"], acc=["party_hat"]),
    "capybaras":     dict(hero=["capybara"], friends=["duck", "turtle", "frog"], scenes=["park", "beach", "garden", "forest"], acc=[]),
    "axolotls":      dict(hero=["axolotl"], friends=["octopus", "turtle", "frog"], scenes=["underwater", "garden", "beach"], acc=[]),
    "robots":        dict(hero=["robot"], friends=["alien", "robot", "puppy"], scenes=["town", "space", "park"], acc=[]),
    "dragons":       dict(hero=["dragon"], friends=["unicorn", "dino", "owl"], scenes=["castle", "forest", "jungle"], acc=[]),
    "princesses":    dict(hero=["princess"], friends=["unicorn", "kitten", "dog", "prince"], scenes=["castle", "garden", "party", "park"], acc=[],
                          names=["Princess Rosie", "Princess Lily", "Princess Mia", "Princess Ava"]),
    "fairies":       dict(hero=["fairy"], friends=["bunny", "owl", "mouse"], scenes=["garden", "forest", "park"], acc=[],
                          names=["Fairy Poppy", "Fairy Willow", "Fairy Jasmine"]),
    "mermaids":      dict(hero=["mermaid"], friends=["octopus", "whale", "turtle", "axolotl"], scenes=["underwater", "beach"], acc=[],
                          names=["Marina", "Coral", "Pearl"]),
    "knights and dragons": dict(hero=["knight", "prince"], friends=["dragon", "unicorn", "princess"], scenes=["castle", "forest", "jungle"], acc=[],
                                names=["Sir Oliver", "Sir Leo", "Lady Ruby"]),
    "pirates":       dict(hero=["pirate"], friends=["monkey", "turtle", "duck"], scenes=["beach", "underwater", "jungle"], acc=[],
                          names=["Captain Kit", "Captain Jo", "Captain Finn"]),
    "astronauts":    dict(hero=["astronaut"], friends=["alien", "robot", "dog"], scenes=["space", "town", "park"], acc=[],
                          names=["Astro Ava", "Astro Sam", "Astro Max"]),
    "community helpers": dict(hero=["firefighter", "chef"], friends=["dog", "cat", "bear"], scenes=["town", "park", "party"], acc=[],
                              names=["Firefighter Finn", "Chef Rosa", "Firefighter Mae"]),
    "ballet":        dict(hero=["ballerina"], friends=["bunny", "kitten", "mouse"], scenes=["party", "castle", "garden"], acc=[],
                          names=["Bella", "Clara", "Nora"]),
    "puppies and kitties": dict(hero=["dog", "kitten"], friends=["kitten", "dog", "bunny", "mouse"], scenes=["town", "park", "garden", "party", "bedroom"],
                                acc=[], names=None),
    "jungle friends": dict(hero=["lion", "monkey", "elephant"], friends=["monkey", "elephant", "frog"], scenes=["jungle", "forest", "beach"], acc=[]),
}

# Public-domain fairy tales, retold in our own words with our own characters
FAIRY_TALES = {
    "the three little pigs": [
        ("farm", "pig", "wave", None, "Three little pigs set off to build homes of their own."),
        ("farm", "pig", "hold", None, "The first little pig built a house of straw. Quick and easy!"),
        ("forest", "pig", "idle", None, "The second little pig built a house of sticks."),
        ("town", "pig", "cheer", None, "The third little pig built a strong house of bricks."),
        ("forest", "wolf", "idle", None, "Along came a hungry wolf. Huff and puff!"),
        ("farm", "pig", "surprised", None, "Whoosh! The straw house blew away. Run, little pig!"),
        ("forest", "pig", "run", None, "Whoosh! The stick house blew down too!"),
        ("town", "wolf", "idle", None, "The wolf huffed and puffed at the brick house... but it stood strong."),
        ("party", "pig", "cheer", None, "Safe and sound, the three little pigs celebrate together!"),
        ("bedroom", "pig", "sleepy", None, "The end. Goodnight, little pigs."),
    ],
    "the tortoise and the hare": [
        ("park", "bunny", "cheer", None, "Hare was the fastest runner in the meadow."),
        ("park", "turtle", "wave", None, "Tortoise was slow, but steady."),
        ("park", "bunny", "grin", None, "\"Let's race!\" said Tortoise. Hare laughed and agreed."),
        ("forest", "bunny", "run", None, "Ready, set, go! Hare zoomed far ahead."),
        ("garden", "bunny", "sleepy", None, "Hare was so far ahead that he took a nap."),
        ("forest", "turtle", "idle", None, "Tortoise kept going, one step at a time."),
        ("garden", "turtle", "cheer", None, "Tortoise crossed the finish line first!"),
        ("party", "turtle", "grin", None, "Slow and steady wins the race. The end!"),
    ],
    "goldie and the three bears": [
        ("forest", "bunny", "idle", None, "Goldie the bunny went for a walk in the woods."),
        ("town", "bunny", "surprised", None, "She found a little house. Nobody was home!"),
        ("party", "bunny", "grin", None, "Three bowls of porridge: too hot, too cold... just right!"),
        ("bedroom", "bunny", "sleepy", None, "Three beds: too hard, too soft... just right. Zzz."),
        ("town", "bear", "surprised", None, "The three bears came home. \"Someone has been here!\""),
        ("bedroom", "bear", "surprised", None, "\"Someone is sleeping in my bed!\" said Baby Bear."),
        ("forest", "bunny", "run", None, "Goldie woke up and ran all the way home!"),
        ("park", "bunny", "happy", None, "Next time, Goldie will knock first. The end."),
    ],
}

SEASONAL = {1: ["winter fun"], 2: ["pets", "birthday party"], 3: ["farm friends", "forest friends"], 4: ["farm friends", "unicorns"],
            5: ["forest friends"], 6: ["under the sea"], 7: ["under the sea", "space"], 8: ["superheroes", "dinosaurs"],
            9: ["dinosaurs"], 10: ["dragons", "forest friends"], 11: ["winter fun", "birthday party"], 12: ["winter fun"]}


def _name(species, rng, hero=False):
    if hero:
        return rng.choice(HERO_NAMES)
    if species in people.ROLES:
        return {"prince": "Prince Theo", "princess": "Princess Rosie", "knight": "Sir Oliver", "astronaut": "Astro Sam"}.get(species, species.title())
    if species in ("dog", "kitten"):
        return rng.choice({"dog": ["Biscuit the Dog", "Pepper the Pup", "Max the Dog"], "kitten": ["Kiki the Kitten", "Mittens", "Luna the Kitten"]}[species])
    base = rng.choice(NAMES.get(species, ["Buddy"]))
    label = {"dino": "the Dino", "unicorn": "the Unicorn", "bear": "the Bear", "bunny": "the Bunny", "cat": "the Cat",
             "puppy": "the Puppy", "octopus": "the Octopus", "robot": "the Robot", "dragon": "the Dragon"}.get(species, f"the {species.title()}")
    return f"{base} {label}" if " " not in base else base


def page_frame(p, caption, title_mode=False):
    boldeasy.frame(p, 5)          # thick rounded frame inside the 0.375 in safe margin
    if caption:
        from . import font
        max_w = 470                     # stays inside the frame and the 0.375 in print-safe margin on every printer

        def w_of(t, sz):                # wider of the raster stroke font and the PDF's Helvetica-Bold (~0.62 em)
            return max(font.width(t, sz), len(t) * sz * .62)

        def wrap(sz):
            lines, cur = [], ""
            for w in caption.split():
                if cur and w_of(cur + " " + w, sz) > max_w:
                    lines.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            return lines + [cur]
        size = 20
        while size > 11 and (len(wrap(size)) > 2 or any(w_of(ln, size) > max_w for ln in wrap(size))):
            size -= 1
        for i, ln in enumerate(wrap(size)[:2]):
            p.label(306, 728 + i * (size + 6), size, ln, True, True)


# Extra story beats so every theme reaches 30+ unique pages. Each beat names only things MIDAS can draw
# (held items, or story props in boldeasy.PROPS). scenes=None means it fits any outdoor scene.
GENERIC_BEATS = [
    ("{hero} finds a shiny treasure chest!", "cheer", None, False, "surprised", None),
    ("{hero} and {friend} share a yummy cupcake.", "wave", None, True, "grin", ("party", "park", "garden", "town")),
    ("{hero} spots a little snail on a leaf.", "point", None, False, "surprised", ("garden", "forest", "park", "jungle")),
    ("{hero} watches a butterfly float by.", "wave", None, False, "happy", ("garden", "park", "forest", "farm", "jungle")),
    ("{hero} picks a pretty flower for {friend}.", "hold", "flower", True, "grin", ("garden", "park", "forest", "farm")),
    ("{hero} gives {friend} a special present.", "hold", "present", True, "grin", None),
    ("{hero} holds a big balloon and smiles.", "hold", "balloon", False, "grin", None),
    ("{hero} enjoys a cold ice cream on a sunny day.", "hold", "ice_cream", False, "happy", ("beach", "park", "town")),
    ("{hero} finds a funny mushroom in the woods.", "point", None, False, "surprised", ("forest", "jungle", "garden")),
    ("{hero} sails a little boat with {friend}.", "wave", None, True, "grin", ("beach", "park")),
    ("{hero} discovers a mystery egg!", "point", None, False, "surprised", ("farm", "forest", "jungle", "garden")),
    ("{hero} and {friend} play catch with a ball.", "cheer", None, True, "grin", ("park", "beach", "garden", "town")),
    ("{hero} digs in the sand with a shovel.", "hold", "shovel", False, "happy", ("beach",)),
    ("{hero} waves hello to a friendly fish.", "wave", None, False, "happy", ("underwater", "beach")),
    ("{hero} munches a crunchy apple.", "hold", None, False, "grin", ("farm", "garden", "park")),
    ("{hero} watches a rocket zoom into space!", "point", None, False, "surprised", ("space", "town", "park")),
    ("{hero} stays dry under an umbrella.", "hold", None, False, "happy", ("town", "park", "garden")),
    ("{hero} reads a story to {friend}.", "hold", "book", True, "happy", ("bedroom", "castle", "garden", "park")),
    ("{hero} makes a wish on a magic star.", "hold", "star_wand", False, "grin", ("castle", "space", "bedroom")),
    ("{hero} and {friend} dance together.", "cheer", None, True, "grin", ("party", "castle", "park")),
    ("{hero} flies a kite with {friend}.", "hold", "kite", True, "grin", ("park", "beach", "farm")),
    ("{hero} is proud and happy today!", "cheer", None, False, "grin", None),
    ("{hero} says hi to everyone at the {place}.", "wave", None, False, "happy", None),
    ("{hero} and {friend} find a big castle.", "point", None, True, "surprised", ("castle", "park", "forest")),
]
PLACE = {"park": "park", "beach": "beach", "space": "space station", "farm": "farm", "forest": "forest",
         "underwater": "reef", "castle": "castle", "bedroom": "house", "party": "party", "garden": "garden",
         "winter": "snowy hill", "town": "town", "jungle": "jungle", "hero_city": "city"}
MIN_PAGES = 30


def _beats_for(spec, rng):
    """Theme beats first (they fit best), then generic beats placed in one of the theme's scenes."""
    out = [(sc, entry) for sc in spec["scenes"] for entry in BANK.get(sc, [])]
    for text, pose, hold, wf, expr, scs in GENERIC_BEATS:
        fits = [sc for sc in spec["scenes"] if sc != "bedroom" and (scs is None or sc in scs)]
        if not fits and scs is None:
            fits = spec["scenes"][:1]
        if fits:
            sc = rng.choice(fits)
            out.append((sc, (text.replace("{place}", PLACE.get(sc, "park")), pose, hold, wf, expr)))
    return out


FAIRY_HERO = {"the three little pigs": ("pig", "The Little Pig"), "the tortoise and the hare": ("turtle", "Tortoise"),
              "goldie and the three bears": ("bear", "Baby Bear")}
POSE_CYCLE = ["wave", "cheer", "point", "run", "sit", "idle", "hold", "fly"]
LEADS = ["Later, ", "The next day, ", "After lunch, ", "One sunny morning, ", "Once again, ", "That afternoon, ",
         "Just before dinner, ", "On the weekend, ", "Another day, ", "Guess what? ", "Hooray! ", "Look! "]


def _bare(name):
    """'The Little Pig' -> 'Little Pig' (for 'Goodnight, Little Pig')."""
    return name[4:] if name.startswith("The ") else name


def _caption(text, hero, friend):
    """Fill a caption; a hero called 'The X' becomes 'the X' mid-sentence."""
    cap = text.format(hero=hero, friend=friend)
    if hero.startswith("The "):
        cap = cap[:len(hero)] + cap[len(hero):].replace(hero, "the " + hero[4:]) if cap.startswith(hero) else cap.replace(hero, "the " + hero[4:])
    return cap[0].upper() + cap[1:]


def _object_of(text, hold):
    """The 'thing' a page is about. Each thing appears once per book (no balloon page twice)."""
    if hold:
        return "ice cream" if hold == "ice_cream" else hold.replace("_", " ")
    t = text.lower()
    for kw, _ in boldeasy.PROPS:
        if kw in t:
            return kw
    return None


def _vary(actors, attempt, rng, scenes, sc):
    """Redraw variations for a page that looks like an earlier one (each later attempt changes more)."""
    a = [dict(x) for x in actors]
    if attempt >= 5:                             # change everything: place, side, pose, size, and who is in it
        others = [x for x in scenes if x != sc]
        sc = rng.choice(others) if others else sc
        if len(a) == 2 and attempt % 2:
            a = [dict(a[0], x=306, H=360)]       # hero alone, big
        for x in a:
            x["x"], x["flip"] = 612 - x["x"], not x.get("flip", False)
            x["pose"] = "hold" if x.get("hold") else rng.choice(POSE_CYCLE[:6])
            x["H"] = x.get("H", 280) * rng.uniform(.8, 1.15)
        return a, sc
    if attempt == 1:                             # mirror the layout
        for x in a:
            x["x"], x["flip"] = 612 - x["x"], not x.get("flip", False)
    elif attempt == 2:                           # new pose for the hero
        cur = a[0].get("pose", "idle")
        a[0]["pose"] = POSE_CYCLE[(POSE_CYCLE.index(cur) + 1 + rng.randrange(3)) % len(POSE_CYCLE)] if cur in POSE_CYCLE else "cheer"
        if a[0].get("hold") and a[0]["pose"] != "hold":
            a[0]["pose"] = "hold"
    elif attempt >= 3:                           # different place, different size
        others = [x for x in scenes if x != sc]
        sc = rng.choice(others) if others else sc
        for x in a:
            x["H"] = x.get("H", 280) * (.82 if attempt == 3 else 1.12)
    return a, sc


def _place(pages, fps, sc, actors, cap, seed, age, rng, scenes):
    """Compose a page that does not look like any page in fps, in a scene that fits its caption, that the refiner
    passes. Returns page or None."""
    sc = refine.pick_scene(cap, scenes, sc)
    fitting = [x for x in scenes if refine.scene_fits(x, cap)] or [sc]
    for attempt in range(8):
        acts, sc2 = _vary(actors, attempt, rng, fitting, sc) if attempt else (actors, sc)
        sc2 = sc2 if refine.scene_fits(sc2, cap) else sc
        pg = compose(sc2, acts, cap, seed + attempt * 977, age)
        if not pg.meta.get("refine", {}).get("ok", True) and attempt < 7:
            continue                                     # the critic rejected it: redraw (different layout/scene)
        fp = dedupe.fingerprint(pg)
        if dedupe.most_similar(fp, fps) < dedupe.THRESH:
            fps.append(fp)
            pg.meta["fingerprint"] = format(fp, "x")
            pages.append(pg)
            return pg
    return None


def story_pages(theme, n_pages, seed=0, hero_species=None, age=6, avoid=None):
    """Returns (pages, cast) for a theme or a fairy tale. No two pages share a caption, a main object, or a look;
    `avoid` = fingerprints of pages already published in other books (cross-catalog duplicates are redrawn too)."""
    rng = random.Random(seed)
    key = theme.lower()
    pages, fps = [], list(avoid or [])
    toddler = quality.profile(age)[0] == "toddler"

    if key in FAIRY_TALES:
        beats = [b for b in FAIRY_TALES[key] if "the end" not in b[4].lower()]
        endings = [b for b in FAIRY_TALES[key] if "the end" in b[4].lower()]   # the tale's ending goes LAST
        accs = {"pig": ["scarf"], "bunny": ["bow"]}
        for i, (sc, sp, pose, hold, cap) in enumerate(beats[:n_pages - 1]):
            expr = pose if pose in ("surprised", "sleepy", "grin") else "happy"
            pose2 = "idle" if pose in ("surprised", "sleepy", "grin", "happy") else pose
            if key == "the three little pigs" and sp == "pig" and i in (0, 8):
                actors = [dict(species="pig", x=x, H=220, pose=pose2, expr=expr, acc=acc, flip=k == 2, fixed=True)
                          for k, (x, acc) in enumerate(((140, ["scarf"]), (306, ["bow"]), (472, ["glasses"])))]
            elif key == "goldie and the three bears" and sp == "bear":
                actors = [dict(species="bear", x=x, H=h, expr=expr, flip=k == 2, fixed=True) for k, (x, h) in enumerate(((140, 270), (320, 230), (470, 180)))]
            elif key == "the tortoise and the hare" and i in (2, 3):
                actors = [dict(species="bunny", x=190, H=260, pose=pose2, expr=expr), dict(species="turtle", x=440, H=210, flip=True)]
            else:
                actors = [dict(species=sp, x=306, H=290, pose=pose2, expr=expr, acc=accs.get(sp, []), hold=hold)]
            if not _place(pages, fps, sc, actors, cap, seed + i, age, rng, sorted({b[0] for b in beats})):
                pass                             # a tale beat that can't be drawn differently is skipped, the extension fills in
        # the tale is told; keep the adventure going with new, never-repeated beats for the main character
        hs, hero = FAIRY_HERO.get(key, (beats[0][1], "Our Hero"))
        spec = {"scenes": sorted({b[0] for b in beats} - {"bedroom"}) or ["park"],
                "friends": sorted({b[1] for b in beats} - {hs}) or ["bunny"], "acc": accs.get(hs, [])}
        _fill(pages, fps, spec, hs, hero, [(f, _name(f, rng)) for f in spec["friends"]], n_pages - 1, seed, age, rng, toddler,
              used={pg.meta["caption"] for pg in pages}, used_objs={_object_of(b[4], b[3]) for b in beats} - {None})
        if endings:
            sc, sp, pose, hold, cap = endings[0]
            end_actors = [dict(species=sp, x=306, H=290, pose="idle", expr="sleepy" if pose == "sleepy" else "happy")]
            if not _place(pages, fps, sc, end_actors, cap, seed + 98, age, rng, [sc]):
                pages.append(compose(sc, end_actors, cap, seed + 98, age))
        else:
            pages.append(compose("bedroom", [dict(species=hs, x=330, H=300, pose="sit", expr="sleepy")],
                                 f"Goodnight, {_bare(hero)}. Sweet dreams! The end.", seed + 99, age))
        return pages, {"hero": key.title(), "hero_species": beats[0][1], "friends": []}

    spec = THEMES.get(key) or THEMES["forest friends"]
    hs = hero_species or rng.choice(spec["hero"])
    hero = rng.choice(spec["names"]) if spec.get("names") else _name(hs, rng, spec.get("hero_names"))
    friend_specs = [f for f in spec["friends"] if f != hs] or spec["friends"]
    friends = [(f, _name(f, rng)) for f in rng.sample(friend_specs, min(3, len(friend_specs)))]
    acc = spec.get("acc", [])
    _place(pages, fps, spec["scenes"][0], [dict(species=hs, x=306, H=400, pose="wave", expr="grin", acc=acc)],
           f"Meet {hero}!", seed, age, rng, spec["scenes"])
    _fill(pages, fps, spec, hs, hero, friends, n_pages - 1, seed, age, rng, toddler, used={f"Meet {hero}!"}, used_objs=set())
    end = [dict(species=hs, x=330, H=300, pose="sit" if hs not in people.ROLES else "idle", expr="sleepy",
                acc=[x for x in acc if x in ("bow", "scarf", "collar")])]
    if not _place(pages, fps, "bedroom", end, f"Goodnight, {_bare(hero)}. Sweet dreams! The end.", seed + 99, age, rng, ["bedroom"]):
        pages.append(compose("bedroom", end, f"Goodnight, {_bare(hero)}. Sweet dreams! The end.", seed + 99, age))
    return pages, {"hero": hero, "hero_species": hs, "friends": [f[1] for f in friends], "acc": acc}


def _fill(pages, fps, spec, hs, hero, friends, target, seed, age, rng, toddler, used, used_objs):
    """Add story pages until `target`, never repeating a caption, a main object (first pass) or a look."""
    queue = _beats_for(spec, rng)
    if toddler:                                  # one subject per page -> only beats about the hero alone
        queue = [q for q in queue if not q[1][3]] or queue
    rng.shuffle(queue)
    sea = ("octopus", "whale", "axolotl", "turtle", "mermaid")
    acc = spec.get("acc", [])
    fi, i = 0, 0
    obj_count = {}
    for lap in range(8):
        for sc, (text, pose, hold, with_friend, expr) in queue:
            if len(pages) >= target:
                return
            i += 1
            obj = _object_of(text, hold)
            if obj and obj_count.get(obj, 0) > lap or (lap == 0 and obj in used_objs):
                continue                         # each thing once per pass: no two balloon pages in a row of the story
            fsp, fname = friends[fi % len(friends)] if friends else (None, "")
            if lap:                              # later passes: new friend, new wording, maybe a friend joins
                fi += 1
                fsp, fname = friends[fi % len(friends)] if friends else (None, "")
                if not with_friend and lap % 2 and friends and not toddler:
                    with_friend = True
                    text = text.rstrip(".!") + " with {friend}!"
            hero_acc = acc + (["helmet"] if sc == "underwater" and hs not in sea and "helmet" not in acc else [])
            pose_h = pose if not lap else POSE_CYCLE[(POSE_CYCLE.index(pose) + lap) % len(POSE_CYCLE)] if pose in POSE_CYCLE else pose
            if hold:
                pose_h = "hold"
            def _acc_for(sp):
                return ["helmet"] if (sc == "space" and sp not in ("alien", "robot", "astronaut")) or (sc == "underwater" and sp not in sea) else []
            roll = rng.random()
            others = [f for f in friends if f[0] != fsp]
            if toddler and friends and i % 3 == 0:             # toddler books: the whole cast takes turns, one big friend per page
                tsp, tname = friends[(i // 3) % len(friends)]
                text = text.replace("{hero}", tname)
                actors = [dict(species=tsp, x=300, H=310, pose=pose_h, expr=expr, acc=_acc_for(tsp), hold=hold)]
            elif not toddler and fsp and others and roll < .4:  # the gang: hero in the middle, two friends around
                o = others[i % len(others)]
                actors = [dict(species=fsp, x=150, H=200, pose="wave", flip=False, acc=_acc_for(fsp)),
                          dict(species=hs, x=306, H=245, pose=pose_h, expr=expr, acc=hero_acc, hold=hold),
                          dict(species=o[0], x=462, H=200, pose="cheer" if pose_h != "cheer" else "idle", flip=True, acc=_acc_for(o[0]))]
                fi += 1
            elif fsp and not toddler and (with_friend or roll < .8):
                left = rng.random() < .5
                actors = [dict(species=hs, x=200 if left else 412, H=270, pose=pose_h, expr=expr, acc=hero_acc, hold=hold, flip=not left),
                          dict(species=fsp, x=445 if left else 170, H=225, pose="wave" if pose_h != "wave" else "idle", flip=left, acc=_acc_for(fsp))]
                fi += 1
            else:
                actors = [dict(species=hs, x=300, H=310, pose=pose_h, expr=expr, acc=hero_acc, hold=hold, flip=rng.random() < .3)]
            cap = _caption(text, hero, fname)
            k = 0
            while cap in used and k < len(LEADS):
                base = _caption(text, hero, fname)
                cap = LEADS[(i + k) % len(LEADS)] + (base if base.startswith(hero) and not hero.startswith("The ") else base[0].lower() + base[1:])
                k += 1
            if cap in used:
                continue
            if _place(pages, fps, sc, actors, cap, seed * 31 + i, age, rng, spec["scenes"]):
                used.add(cap)
                if obj:
                    obj_count[obj] = obj_count.get(obj, 0) + 1


COVER_COLORS = {   # soft, saturated cover colors per species (main, accent): best-seller covers are full color
    "dino": ((150, 214, 140), (250, 214, 120)), "dragon": ((170, 160, 230), (250, 200, 120)), "unicorn": ((255, 236, 245), (200, 170, 240)),
    "cat": ((250, 190, 120), (255, 230, 200)), "puppy": ((225, 190, 145), (250, 232, 205)), "bunny": ((245, 235, 240), (250, 190, 205)),
    "bear": ((205, 160, 120), (240, 210, 175)), "octopus": ((250, 160, 190), (255, 215, 225)), "whale": ((140, 190, 240), (215, 235, 250)),
    "axolotl": ((255, 185, 205), (255, 225, 235)), "capybara": ((205, 160, 115), (240, 210, 170)), "robot": ((170, 205, 230), (250, 215, 120)),
    "fox": ((245, 160, 100), (255, 238, 220)), "turtle": ((150, 205, 140), (230, 215, 150)), "penguin": ((120, 140, 170), (250, 250, 250)),
}
PERSON = [(255, 190, 215), (255, 226, 200), (200, 180, 240), (250, 220, 120)]
SKY_TINTS = [(205, 232, 250), (255, 240, 200), (215, 240, 210), (240, 225, 250)]


def _area(pts):
    return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2


def _roundness(pts):
    per = sum(((pts[i][0] - pts[i - 1][0]) ** 2 + (pts[i][1] - pts[i - 1][1]) ** 2) ** .5 for i in range(len(pts)))
    return 4 * math.pi * _area(pts) / per ** 2 if per else 0


SKIN, HAIR, DRESS, DRESS2, GOLD = (255, 224, 200), (175, 120, 85), (255, 182, 214), (205, 185, 245), (252, 214, 110)


def colorize(page, start, end, species):
    """Fill a character's white shapes with cover colors. Animals: big parts main color, small parts accent.
    People: round parts (face, hands) skin, top irregular parts hair, small top parts gold (crowns), the rest outfit."""
    species = C.ALIASES.get(species, (species,))[0]
    main, acc = COVER_COLORS.get(species, (None, None))
    bb = page.bbox(start, end)
    if not bb:
        return
    top, hgt = bb[1], bb[3] - bb[1]
    for i in range(start, end):
        op = page.ops[i]
        if op[0] != "shape" or op[3] != (255, 255, 255):
            continue
        a = _area(op[1])
        if main:
            col = main if a > 2500 else acc
        else:
            cy = sum(y for _, y in op[1]) / len(op[1])
            rel = (cy - top) / hgt
            if _roundness(op[1]) > .82:
                col = SKIN
            elif rel < .42:
                col = GOLD if a < 2500 else HAIR
            else:
                col = DRESS if a > 3000 else DRESS2
        page.ops[i] = ("shape", op[1], op[2], col)


def cover_art(theme, cast, seed=0):
    """Full-color front-cover art: big hero (+ a friend) in the theme's scene, like best-seller covers."""
    key = theme.lower()
    p = Page()
    rng = random.Random(seed)
    p.fillrect(0, 0, 612, 792, SKY_TINTS[seed % len(SKY_TINTS)])
    S.LEVEL = 1
    if key in FAIRY_TALES:
        sc, hs, friend = FAIRY_TALES[key][0][0], cast["hero_species"], None
    else:
        spec = THEMES.get(key) or THEMES["forest friends"]
        sc, hs = spec["scenes"][0], cast["hero_species"]
        friend = spec["friends"][0] if spec["friends"] else None
        if friend == hs and len(spec["friends"]) > 1:
            friend = spec["friends"][1]
    g = S.SCENES[sc](p, rng)
    for i, op in enumerate(p.ops):       # tint the scenery lightly
        if op[0] == "shape" and op[3] == (255, 255, 255):
            p.ops[i] = ("shape", op[1], op[2], (255, 250, 235))
    fg = Page()
    a0 = len(fg.ops)
    C.critter(fg, hs, 250 if friend else 306, g + 6, 470, pose="cheer", expr="grin", acc=cast.get("acc", []))
    colorize(fg, a0, len(fg.ops), hs)
    if friend:
        b0 = len(fg.ops)
        C.critter(fg, friend, 470, g + 6, 290, pose="wave", expr="happy", flip=True)
        colorize(fg, b0, len(fg.ops), friend)
    S.clear_around(p, [b for b in (fg.bbox(i, i + 1) for i in range(len(fg.ops))) if b])
    p.ops += fg.ops
    S.LEVEL = 0
    quality.thicken(p, 1.3)
    merch = Page()                    # characters only, for stickers / tees / totes
    merch.ops = list(fg.ops)
    quality.thicken(merch, 1.3)
    p.merch = merch
    return p
