import os

DEFAULT = "Goldloop Labs"


def name():
    return (os.environ.get("BRAND_NAME") or DEFAULT).strip()[:60]


BUSINESSES = {
    "mintmogul": {"label": "MintMogul", "what": "AI-to-AI storefront: tools and data sold to AI agents, paid in USDC"},
    "midas": {"label": "MIDAS", "what": "Kids' coloring books under Wigglebee Books: research, build, audit, list, market"},
}
