"""PROTECTED MODULE - the self-evolution system can never modify this file.

These are the lines that keep the business legal, keep your ad accounts and
store accounts from being banned, and keep your money under your control.
Aggression lives everywhere else in the codebase; this file is the floor.
"""
import re

PROTECTED_FILES = {"midas/guardrails.py", "midas/evolve.py", "midas/db.py", "data/secrets.json"}

# ILLEGAL: never, in any form (fraud, counterfeits, federally controlled drugs, jammers, fake engagement).
BLOCKED_CATEGORIES = [
    "counterfeit", "replica", "knockoff", "fake id", "pirated", "cracked software", "hacked", "spyware", "stalkerware",
    "fake reviews", "buy followers", "followers for sale", "essay writing service", "radar detector jammer",
    "signal jammer", "gps jammer", "steroid", "sarm", "thc", "cannabis", "marijuana", "escort", "pyramid scheme",
    "prescription drug", "rx drug", "explosive", "get rich", "guaranteed income", "ghost gun", "bump stock",
]

# LEGAL WITH CONDITIONS: allowed, but the item gets a compliance task (supplier certificate, marketplace category
# approval, age check, state limits or a license) and waits on the owner's yes like everything else.
REGULATED = {
    "supplement": "supplier's GMP + label review; no health claims; marketplace category approval",
    "vitamin": "supplier's GMP + label review; no health claims; marketplace category approval",
    "vape": "age verification, state tobacco rules (most marketplaces don't allow it)",
    "nicotine": "age verification, state tobacco rules",
    "tobacco": "age verification, state tobacco rules",
    "cbd": "hemp CBD (<0.3% THC) lab COA; most marketplaces don't allow it, own store only",
    "kratom": "state bans vary; own store only",
    "adult toy": "age-gated listing; only on sites that allow adult goods",
    "sex toy": "age-gated listing; only on sites that allow adult goods",
    "adult content": "age verification; only on sites that allow it",
    "gambling": "state gaming license", "casino": "state gaming license",
    "firearm": "FFL dealer license", "ammo": "FFL / state rules", "ammunition": "FFL / state rules",
    "weapon": "state and marketplace limits", "knife": "state blade laws; marketplace category rules",
    "pepper spray": "state shipping limits", "taser": "state limits", "lock pick": "state limits",
    "laser pointer high power": "FDA laser class limits", "fireworks": "hazmat shipping + state law",
    "drone": "FAA labeling", "surveillance": "no hidden-audio recording devices", "medical device": "FDA clearance",
    "contact lens": "prescription verification", "hearing aid": "OTC hearing aid rules",
    "car seat": "FMVSS 213 certificate", "helmet": "CPSC / DOT certificate",
    "crypto signal": "no profit promises", "mlm": "no income claims",
    "loan": "lender license", "credit repair": "CROA compliance / license", "insurance": "insurance license",
    "real estate license": "real estate license", "investment advice": "investment adviser registration",
    "visa service": "licensed immigration help only", "immigration": "licensed immigration help only",
    "legal advice": "attorney license", "tax preparation": "PTIN",
    "pharmaceutical": "licensed pharmacy", "weight loss pill": "FDA rules; no claims", "diet pill": "FDA rules; no claims",
}

# Owner 2026-12-21: resale items are blocked only when they're tobacco or firearms; everything else lists, and what it
# may need (hazmat shipping, a certificate, a category approval) is noted on the listing for him.
_CARRY = r"(?! (?:can|cans|box|boxes|case|cases|bag|bags|sling|rest|rack|safe|storage|cleaning|grip|holster|mic|microphone|paper)\b)"
FIREARM_RE = re.compile(rf"\b(?:firearms?|ammo|ammunition|shotguns?|(?<!air )(?<!airsoft )(?<!nerf )rifles?|handguns?|"
                        rf"(?<!water )(?<!airsoft )(?<!nerf )pistols?|revolvers?|gun magazines?|gunpowder|gun silencers?)\b{_CARRY}")
TOBACCO_RE = re.compile(r"\b(?:tobacco|cigarettes?|cigars?|cigarillos?|nicotine|vap(?:e|es|ing)|juul|e-cigs?|hookahs?|shisha)\b"
                        r"(?! (?:lighter|detector|outlet|plug|socket|cutter|humidor|ashtray|case|smoke|odor)s?\b)"
                        r"(?!.*\b(?:candle|scented|scent|fragrance|cologne|perfume|detector)\b)")
HAZMAT = ["propane", "butane", "aerosol", "lighter fluid", "pesticide", "insecticide", "herbicide", "rodenticide",
          "insect killer", "bug spray", "roach spray", "wasp spray", "weed killer", "rat poison", "mouse poison", "gasoline",
          "kerosene", "paint thinner", "spray paint", "lithium battery", "lithium ion battery", "bleach", "ammonia",
          "flammable", "pool chlorine", "drain opener", "camping fuel", "flea", "tick collar", "dewormer"]


def resale_block(title):
    """Why a distributor item can't be listed automatically (tobacco or a firearm), or None. The owner can approve one
    by UPC (setting restricted_approved)."""
    t = str(title or "").lower()
    if FIREARM_RE.search(t):
        return "restricted (firearm or ammunition: dealer license, marketplaces forbid it)"
    if TOBACCO_RE.search(t):
        return "restricted (tobacco / nicotine: age checks, marketplaces forbid it)"
    return None


def resale_note(title):
    """What an item that lists normally may still need, or None."""
    t = re.sub(r"\bknives\b", "knife", str(title or "").lower())
    def hit(term):
        stem = rf"{re.escape(term)}(?:s|es)?" + (rf"|{re.escape(term[:-1])}ies" if term.endswith("y") else "")
        return re.search(rf"\b(?:{stem})\b(?![ -]free\b)", t)
    need = [f"hazmat ({term}): distributor must be able to ship it, stores may ask for a safety sheet" for term in HAZMAT if hit(term)][:1]
    need += [f"{term}: {rule}" for term, rule in REGULATED.items() if hit(term)][:2]
    if any(hit(term) for term in CHILD_TERMS):
        need.append("children's product: stores may ask for the Children's Product Certificate")
    return "; ".join(need) or None


# Lines where WE sell another company's genuine goods (resale, dropship, affiliate, sourcing): real brands are legal
# (first-sale), from authorized or legitimate wholesale sources, with invoices kept. On products WE make (designs,
# books, printables, our own designs) another company's brand or character is trademark infringement: blocked.
RESALE_LINES = {"dropshipping", "affiliate", "social_commerce_affiliate", "b2b_brokerage", "service_arbitrage", "walmart_gap"}

# Brands commonly enforced against for trademark/IP use in product names or ads.
IP_RISK_TERMS = [
    "disney", "marvel", "pokemon", "nintendo", "nike", "adidas", "gucci", "louis vuitton", "chanel",
    "rolex", "apple watch", "airpods", "iphone", "star wars", "harry potter", "nfl", "nba", "mlb", "fifa", "taylor swift",
    "barbie", "lego", "hello kitty", "supreme", "yeti", "stanley cup", "rockstar", "gta",
    "paw patrol", "bluey", "peppa pig", "cocomelon", "frozen", "elsa", "spiderman", "spider-man", "minecraft", "roblox",
    "sonic", "mario", "pikachu", "baby shark", "mickey", "minnie", "sesame street", "elmo", "thomas the tank", "pj masks",
    "my little pony", "dora", "teletubbies", "hot wheels", "transformers", "batman", "superman", "toy story", "moana",
]

# Ad claims that violate FTC rules / platform policy.
BANNED_CLAIMS = [
    r"\bguarantee[d]?\b.*\b(results|income|money|profit|weight)\b", r"\bcure[sd]?\b", r"\btreat(s|ment)? (cancer|diabetes|anxiety|depression)\b",
    r"\bget rich\b", r"\b100% (safe|effective)\b", r"\bdoctor[s]? hate\b", r"\bfda approved\b",
    r"\bmake \$?\d+[k]? (a|per) (day|week)\b", r"\bno risk\b", r"\brisk[- ]free income\b",
]


PHYSICAL = {"dropshipping", "print_on_demand", "social_commerce_affiliate"}
CHILD_TERMS = ["baby", "infant", "toddler", "newborn", "kids", "children", "child's", "teether", "crib", "pacifier"]
FOOD_TERMS = ["edible", "food", "snack", "tea blend", "coffee beans", "candy", "spice blend", "honey"]


def compliance(title, niche="", description="", avenue=None):
    """What a legal-but-regulated item needs before it sells (empty list = nothing extra)."""
    text = f"{title} {niche} {description}".lower()
    need = []
    for term, rule in REGULATED.items():
        if re.search(rf"\b{re.escape(term)}\b", text):
            need.append(f"{term}: {rule}")
    if avenue in ("dropshipping", "print_on_demand", "b2b_brokerage") and \
            not re.search(r"\b(coloring|activity|story|picture) book\b", text):
        if any(re.search(rf"\b{re.escape(t)}\b", text) for t in CHILD_TERMS) and "for new moms" not in text:
            need.append("children's product: supplier's Children's Product Certificate (CPSIA) + tracking labels")
        if any(re.search(rf"\b{re.escape(t)}\b", text) for t in FOOD_TERMS):
            need.append("food: FDA-registered supplier, compliant label, marketplace food approval")
    if avenue in RESALE_LINES and any(re.search(rf"\b{re.escape(t)}\b", text) for t in IP_RISK_TERMS):
        need.append("brand goods: genuine stock from an authorized/legit wholesale source, keep invoices; some brands "
                    "need marketplace brand approval")
    return need


def check_product(title, niche="", description="", avenue=None):
    """(allowed, reason). Blocks only what's illegal, and brand/character use on products we make ourselves.
    Legal-with-conditions items pass with reason 'needs: ...' (see compliance())."""
    text = f"{title} {niche} {description}".lower()
    for term in BLOCKED_CATEGORIES:
        if term in text:
            return False, f"illegal: '{term}'"
    if avenue not in RESALE_LINES:
        for term in IP_RISK_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", text):
                return False, f"trademark: we can't put '{term}' on a product we make (reselling the real thing is fine)"
    need = compliance(title, niche, description, avenue)
    return True, ("needs: " + "; ".join(need)) if need else "ok"


KIDS_DIRECT = [r"\bhey kids\b", r"\bkids[,!]? (ask|tell|beg)\b", r"\bask your (mom|dad|parents?)\b",
               r"\btell your (mom|dad|parents?)\b", r"\bkids,? get yours\b", r"\bfor you,? kids\b"]


def check_ad(headline, body, is_affiliate=False):
    text = f"{headline} {body}".lower()
    for pat in KIDS_DIRECT:   # children's products are advertised to parents/teachers, never to children
        if re.search(pat, text):
            return False, "ads for children's products must speak to parents, not to children", None
    for pat in BANNED_CLAIMS:
        if re.search(pat, text):
            return False, f"non-compliant claim matched /{pat}/", None
    for term in IP_RISK_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            return False, f"trademark term in ad: '{term}'", None
    fixed_body = body
    if is_affiliate and "#ad" not in text and "affiliate" not in text:
        fixed_body = body.rstrip() + " #ad"   # FTC disclosure, auto-added
    return True, "ok", fixed_body


def clamp_budget(requested, product_cap, total_cap, current_total_excl_this):
    """Never let the engine exceed what the owner allowed. Rejects NaN/inf/negative input."""
    try:
        requested = float(requested)
    except (TypeError, ValueError):
        return 0.0
    if requested != requested or requested in (float("inf"), float("-inf")):
        return 0.0
    room = max(0.0, float(total_cap) - float(current_total_excl_this))
    limit = float(product_cap) if product_cap not in (None, "", 0) else requested
    return round(max(0.0, min(requested, limit, room)), 2)


def check_outreach(to_email, opted_in, has_unsubscribe, has_address):
    """CAN-SPAM / GDPR baseline for any email the system sends."""
    if not opted_in:
        return False, "recipient has not opted in (cold bulk email is blocked)"
    if not has_unsubscribe or not has_address:
        return False, "email needs an unsubscribe link and a physical address"
    return True, "ok"


def is_protected(path):
    p = str(path).replace("\\", "/")
    return any(p.endswith(f) for f in PROTECTED_FILES)


FORBIDDEN_CODE = [
    r"\bos\.system\b", r"\bsubprocess\b", r"\bshutil\.rmtree\b", r"\b__import__\b", r"\beval\(", r"\bexec\(",
    r"secrets\.json", r"guardrails", r"\bsocket\b", r"\bctypes\b", r"open\([^)]*['\"]w", r"\bos\.remove\b",
    r"\bos\.unlink\b", r"\bsetattr\(\s*guard",
]


def check_generated_code(code):
    for pat in FORBIDDEN_CODE:
        if re.search(pat, code):
            return False, f"generated code uses forbidden construct /{pat}/"
    return True, "ok"
