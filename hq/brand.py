import os

# The name of the owner's own software that runs every engine. Private: it appears only on the owner's dashboard and
# alerts, never on products, listings, emails or ads (those carry each product's own name, e.g. Wigglebee Books).
DEFAULT = "Goldloop"


def name():
    return (os.environ.get("GOLDLOOP_NAME") or os.environ.get("BRAND_NAME") or DEFAULT).strip()[:60]


BUSINESSES = {
    "mintmogul": {"label": "MintMogul", "what": "AI-to-AI storefront: tools and data sold to AI agents, paid in USDC"},
    "midas": {"label": "MIDAS", "what": "Kids' coloring books under Wigglebee Books: research, build, audit, list, market"},
}
