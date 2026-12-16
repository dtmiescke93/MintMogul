"""Configuration: defaults + data/secrets.json (API keys, never committed)."""
import json

from .avenues import AVENUES
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS_PATH = Path(__import__("os").environ.get("MIDAS_DATA") or ROOT / "data") / "secrets.json"

DEFAULTS = {
    # --- operating mode ---
    "mode": "simulation",            # simulation | live   (live requires connected accounts)
    # --- funding: start with $0 for ads; ads are paid only from money the business has earned ---
    "funding_mode": "bootstrap",     # bootstrap = ad wallet funded by sales | fixed = owner-funded daily cap
    "max_discount": 0.15,            # biggest price cut MIDAS makes on its own in one step (owner can change it)
    "price_floor_on": True,          # MIDAS never prices below cost + fees + margin on its own (owner can turn off)
    "reinvest_pct": 0.2,             # ADS GET 20% of gross profit from real sales; you keep 80%. Your manual dial (0-100%).
    "ads_structure": "team",         # team = no per-product paid ads (the book ad team was removed) | per_product
    "ads_objective": "traffic",      # traffic (Amazon/Etsy links) | sales (needs META_PIXEL_ID on your own shop)
    "starter_ad_usd": 0.0,           # optional owner-paid test money BEFORE the first sale (total, one time; e.g. 10)
    "starter_daily_max": 3.0,        # starter money is spent at most this fast, on the ONE most promising book             # share of gross profit from sales that goes into the ad wallet (tuned in the Lab)
    "organic_enabled": True,
    "organic_actions_per_cycle": 40, # listings / posts / articles / videos / emails it produces per cycle
    "dormant_after": 30,
    # --- studio: makes the actual products and video ads ---
    "factory_enabled": True,         # build real files (digital products) for products it launches
    "ai_art": True,                  # Open Higgsfield line art for themes it can't draw itself (paid from the ad wallet)
    "ai_video_clips": False,         # Open Higgsfield animated clip inside each ad (paid from the ad wallet)
    "pen_name": "Wigglebee Books",
    "trend_every_cycles": 24,
    "board_enabled": True,           # independent rule-based review of every launch and price change
    "theme_cap_pct": 0.35,           # no single theme may exceed this share of the live catalog
    "first_dollar_sprint": True,     # until real traction, launch the fastest-to-cash products first
    "sprint_until_usd": 100,         # sprint ends after this much real revenue
    "ai_reinvest_pct": 0.2,          # share of real revenue paid AI engines may spend (AIART_ALLOW_PAID=1 = no cap)
    "series_trigger_usd": 20,        # real revenue that makes a winner start a series of variations
    "demand_every_cycles": 72,       # mine Amazon/Google/YouTube/eBay autocomplete every 6 h
    "demand_budget": 160,            # max autocomplete calls per mining run
    "etsy_auto_activate": False,     # Etsy charges $0.20 per active listing: drafts until you allow it
    "art_engine": "hybrid",          # procedural | hybrid (free AI pages that pass the spacing check, MIDAS art otherwise) | ai
    "ai_pages_ratio": 1.0,           # share of story pages to try with AI (0.5 = every other page)        # refresh the kids trend radar this often             # cycles without traction before a product goes dormant (listings stay up)
    "aggression": 0.85,              # 0..1  how hard it pushes: scan breadth, test count, scale speed
    "cycle_seconds": 300,            # engine heartbeat: every 5 min (was 1 min; owner: minimize CPU)
    "scan_every_cycles": 12,         # hunt for new products every N cycles (12 x 5 min = hourly)
    "max_active_tests": 20,          # products actively worked at once (dormant listings don't count)
    "launch_per_cycle": 4,
    # --- money: the owner is always in control of spend ---
    "total_daily_ad_cap": 50.0,      # hard ceiling across ALL products (USD/day)
    "default_test_budget": 5.0,      # per new product test (USD/day)
    "auto_reinvest_pct": 0.5,        # share of profit the engine may reinvest into ads (within cap)
    "kill_after_spend": 25.0,        # minimum evidence ($) before a paid test can be judged
    "kill_roas": 0.8,                # profit-ROAS (gross profit / ad spend). 1.0 = break-even
    "winner_roas": 1.3,              # promote to winner (tuned in the Lab)
    "scale_step": 0.3,               # max budget change per cycle on a product (+/-30%)
    # --- decision science ---
    "allocator": "bandit",           # bandit = Bayesian Thompson-sampling portfolio | rules = simple thresholds
    "kill_confidence": 0.92,         # stop paid test when P(profitable) < 1 - this (tuned in the Lab)
    "win_confidence": 0.80,          # promote when P(ROAS > winner_roas) > this
    "explore_share": 0.30,           # share of the ad cap reserved for testing new products
    "price_testing": True,           # run real A/B price tests on winners
    "creative_evolution": True,      # breed new ads from the best-performing ads
    # --- risk ---
    "stop_loss_7d": 150.0,           # if the last 7 days lose more than this, go defensive
    "defensive_cap_pct": 0.4,        # in defensive mode only this share of the cap is used
    "max_product_share": 0.45,       # no single product gets more than this share of the cap
    "auto_tune": False,              # let the Lab apply better parameters it finds by itself
    "auto_raise_cap": False,         # let profit raise the total ad cap...
    "cap_ceiling": 500.0,            # ...but never above this
    "ads_auto_activate": False,      # live mode: ads launch ACTIVE (True) or PAUSED for your OK (False)
    # --- self evolution ---
    "evolve_enabled": True,
    "evolve_auto_apply_skills": True,    # new skills go live after passing sandbox tests
    "evolve_core_requires_approval": True,  # patches to engine code wait for you
    "evolve_every_cycles": 10,
    # --- agent ---
    "agent_shell_enabled": False,    # let the chat agent run shell commands (off by default)
    # --- avenues on/off ---
    "avenues": {k: True for k in AVENUES},
}

SECRET_KEYS = {
    "llm": ["OLLAMA_URL", "OLLAMA_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
            "GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_COMPAT_URL", "OPENAI_COMPAT_KEY", "OPENAI_COMPAT_MODEL"],
    "print_fulfillment": ["LULU_CLIENT_KEY", "LULU_CLIENT_SECRET", "LULU_SANDBOX", "PUBLIC_BASE_URL"],
    "open_higgsfield": ["MUAPI_API_KEY", "MUAPI_IMAGE_ENDPOINT", "MUAPI_VIDEO_ENDPOINT", "MUAPI_COST_IMAGE", "MUAPI_COST_VIDEO"],
    "publishing": ["PINTEREST_BOARD_ID", "WORDPRESS_URL", "WORDPRESS_USER", "WORDPRESS_APP_PASSWORD",
                   "SHOPIFY_BLOG_ID"],
    "stores": ["GUMROAD_TOKEN", "SHOPIFY_STORE", "SHOPIFY_TOKEN", "ETSY_KEY", "ETSY_TOKEN",
               "PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID", "LEMONSQUEEZY_KEY", "STRIPE_KEY"],
    "ads": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT", "META_PAGE_ID", "TIKTOK_ACCESS_TOKEN",
            "TIKTOK_ADVERTISER_ID", "GOOGLE_ADS_DEV_TOKEN", "PINTEREST_TOKEN"],
    "affiliate": ["AMAZON_ASSOC_TAG", "EBAY_CAMPAIGN_ID", "CLICKBANK_KEY", "IMPACT_SID", "IMPACT_TOKEN", "CJ_TOKEN"],
    "supply": ["CJ_DROPSHIP_KEY", "DSERS_KEY"],
    "research": ["TAVILY_API_KEY", "SERPER_API_KEY"],
    "security": ["DASHBOARD_PASSWORD"],
    "picture_engines": ["AI_GATEWAY_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "TOGETHER_API_KEY", "HF_TOKEN",
                        "POLLINATIONS_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "REPLICATE_API_TOKEN",
                        "AIART_ALLOW_PAID", "FORGE_QUALITY"],
    "notifications": ["NTFY_TOPIC", "NTFY_SERVER", "NTFY_TOKEN"],
    "n8n": ["N8N_WEBHOOK_URL", "N8N_SHARED_SECRET", "PUBLIC_URL"],
    "outreach": ["SMTP_HOST", "SMTP_USER", "SMTP_PASS", "FROM_EMAIL", "BUSINESS_ADDRESS"],
}


def load_secrets():
    if SECRETS_PATH.exists():
        try:
            return json.loads(SECRETS_PATH.read_text())
        except Exception:
            return {}
    return {}


def save_secrets(new):
    cur = load_secrets()
    for k, v in new.items():
        if v in (None, ""):
            continue
        cur[k] = v
    SECRETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SECRETS_PATH.write_text(json.dumps(cur, indent=2))
    return cur


def owner_settings():
    """Non-secret business settings committed with the code (brand, company, contact). Env/secrets override."""
    try:
        d = json.loads(Path(__file__).with_name("owner_settings.json").read_text())
        return {k: v for k, v in d.items() if not k.startswith("_")}
    except Exception:
        return {}


def secret(name, default=None):
    import os
    return os.environ.get(name) or load_secrets().get(name) or owner_settings().get(name, default)


def coerce(key, val):
    """Type-safe settings: whatever the UI/agent sends, store the right type."""
    d = DEFAULTS.get(key)
    if d is None or val is None:
        return val
    try:
        if isinstance(d, bool):
            return val if isinstance(val, bool) else str(val).strip().lower() in ("1", "true", "yes", "on")
        if isinstance(d, int):
            return int(float(val))
        if isinstance(d, float):
            v = float(val)
            if v != v or v in (float("inf"), float("-inf")):
                return d
            return v
        if isinstance(d, dict):
            if not isinstance(val, dict):
                return d
            merged = dict(d)
            merged.update({k: bool(v) for k, v in val.items() if k in d})
            return merged
        if key == "mode":
            return val if val in ("simulation", "live") else d
        if key == "allocator":
            return val if val in ("bandit", "rules") else d
        if key == "funding_mode":
            return val if val in ("bootstrap", "fixed") else d
        if key == "ads_structure":
            return val if val in ("team", "per_product") else d
        if key == "ads_objective":
            return val if val in ("traffic", "sales") else d
        return str(val)
    except (TypeError, ValueError):
        return d


BOUNDS = {"max_discount": (0, 0.95), "aggression": (0, 1), "cycle_seconds": (5, 86400), "max_active_tests": (1, 200),
          "launch_per_cycle": (0, 50), "total_daily_ad_cap": (0, 1e6), "default_test_budget": (0, 1e5),
          "kill_confidence": (0.5, 0.99), "win_confidence": (0.5, 0.99), "explore_share": (0, 1),
          "max_product_share": (0.05, 1), "defensive_cap_pct": (0, 1), "scale_step": (0.01, 2),
          "reinvest_pct": (0, 1), "starter_ad_usd": (0, 100), "starter_daily_max": (0.5, 20), "organic_actions_per_cycle": (0, 2000), "dormant_after": (5, 1000)}


def clean(key, val):
    v = coerce(key, val)
    if key == "avenues" and isinstance(v, dict):       # lines that were removed (books, white label) drop out
        v = {k: x for k, x in v.items() if k in AVENUES}
    if key in BOUNDS and isinstance(v, (int, float)) and not isinstance(v, bool):
        lo, hi = BOUNDS[key]
        v = type(v)(min(hi, max(lo, v)))
    return v


def get(db, key):
    return clean(key, db.get_setting(key)) if db.get_setting(key) is not None else DEFAULTS.get(key)


def all_settings(db):
    out = {}
    for k, v in DEFAULTS.items():
        stored = db.get_setting(k)
        out[k] = clean(k, stored) if stored is not None else v
    return out


def set(db, key, val):
    if key not in DEFAULTS:
        raise KeyError(key)
    v = clean(key, val)
    db.set_setting(key, v)
    return v
