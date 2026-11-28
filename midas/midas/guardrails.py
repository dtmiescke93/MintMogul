"""PROTECTED MODULE - the self-evolution system can never modify this file.

These are the lines that keep the business legal, keep your ad accounts and
store accounts from being banned, and keep your money under your control.
Aggression lives everywhere else in the codebase; this file is the floor.
"""
import re

PROTECTED_FILES = {"midas/guardrails.py", "midas/evolve.py", "midas/db.py", "data/secrets.json"}

# Categories that are illegal, heavily regulated, or get ad/store accounts banned fast.
BLOCKED_CATEGORIES = [
    "weapon", "firearm", "ammo", "ammunition", "explosive", "vape", "nicotine", "tobacco", "cbd", "thc",
    "cannabis", "kratom", "steroid", "sarm", "prescription", "rx drug", "pharmaceutical", "weight loss pill",
    "diet pill", "supplement cure", "counterfeit", "replica", "knockoff", "fake id", "adult content", "adult toy", "sex toy", "escort",
    "gambling", "casino", "crypto signal", "get rich", "guaranteed income", "mlm", "pyramid",
    "essay writing service", "followers", "fake reviews", "hacked", "cracked software", "pirated",
    "surveillance", "spyware", "lock pick", "radar detector jammer", "laser pointer high power",
    "medical device", "contact lens", "hearing aid", "car seat", "helmet", "fireworks", "drone", "knife",
    "pepper spray", "taser", "loan", "credit repair", "insurance", "real estate license", "investment advice",
    "visa service", "immigration", "legal advice", "tax preparation",
]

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


def check_product(title, niche="", description="", avenue=None):
    text = f"{title} {niche} {description}".lower()
    if avenue in ("dropshipping", "print_on_demand") and not re.search(r"\b(coloring|activity|story|picture) book\b", text):
        # physical goods with legal certification duties we can't verify from here
        for term in CHILD_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", text) and "for new moms" not in text:
                return False, f"children's physical product needs safety certification (CPSIA): '{term}'"
        for term in FOOD_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", text):
                return False, f"food products need licensed suppliers and labelling: '{term}'"
    for term in BLOCKED_CATEGORIES:
        if term in text:
            return False, f"blocked category: '{term}'"
    for term in IP_RISK_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            return False, f"trademark/IP risk: '{term}'"
    return True, "ok"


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
