"""Every place Goldloop can sell, earn commission or get paid, how it connects, and which keys turn it on.

how:  api      Goldloop does it end to end once the key is set
      n8n      an n8n workflow does it (free, self-hosted), Goldloop prepares everything
      assist   Goldloop prepares the files/listing/copy; the owner clicks publish (no public API, or rules require a person)
      signup   one-time account/approval by the owner, then Goldloop uses the link or ID
Status is computed from the environment, so the dashboard and the morning page always show what is live.
"""
import os

M = [
    # ---- print on demand & books
    ("Amazon KDP (paperbacks)", "kdp_books", "assist", [], "No public API; MIDAS builds interior + cover + listing, you upload (2/week quota)."),
    ("Lulu Print API (your own shop's book orders)", "kdp_books", "api", ["LULU_CLIENT_KEY", "LULU_CLIENT_SECRET"], "Prints and ships each order."),
    ("Printify (shirts, mugs, posters)", "print_on_demand", "api", ["PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID"], ""),
    ("Redbubble / TeePublic", "print_on_demand", "assist", [], "No upload API; designs + tags prepared."),
    # ---- stores & marketplaces
    ("Shopify (your store)", "digital_products", "api", ["SHOPIFY_STORE", "SHOPIFY_TOKEN"], "Products, blog posts, orders."),
    ("Etsy", "digital_products", "api", ["ETSY_API_KEY", "ETSY_TOKEN", "ETSY_SHOP_ID"], "Listings; drafts unless ETSY_AUTO_ACTIVATE=1."),
    ("Gumroad", "digital_products", "api", ["GUMROAD_TOKEN"], "Digital products + sales sync."),
    ("Payhip / Lemon Squeezy / Whop", "digital_products", "assist", [], "Files and copy prepared."),
    ("Own store pages (Wigglebee /books, sitemap, IndexNow)", "kdp_books", "api", ["MIDAS_PUBLIC_URL"], "Built in."),
    ("WordPress blog (SEO + affiliate posts)", "affiliate", "api", ["WORDPRESS_URL", "WORDPRESS_USER", "WORDPRESS_APP_PASSWORD"], ""),
    ("CJ Dropshipping", "dropshipping", "api", ["CJ_DROPSHIP_KEY"], "Supplier search; no child/food physical goods."),
    ("Stock sites (Adobe Stock, Creative Market)", "stock_assets", "assist", [], "Assets + metadata prepared."),
    ("Fiverr / Upwork gigs", "freelance_gigs", "assist", [], "Gig pages and delivery done by agents; platform rules need you."),
    # ---- affiliate programs
    ("Amazon Associates", "affiliate", "signup", ["AMAZON_ASSOC_TAG"], "Tag added to every Amazon link."),
    ("Impact / CJ Affiliate / Awin / ShareASale / Rakuten", "affiliate", "signup", [], "Join programs, paste links into the affiliate list."),
    ("ClickBank / Digistore24", "affiliate", "signup", [], "Digital offers with high commissions."),
    ("PartnerStack (SaaS programs)", "affiliate", "signup", [], "Recurring SaaS commissions."),
    ("TikTok Shop affiliate", "social_commerce_affiliate", "signup", [], "Needs a TikTok account that qualifies."),
    # ---- creators & channels
    ("YouTube (AI channels, Shorts, book ads)", "content_monetization", "n8n", ["N8N_WEBHOOK_URL", "N8N_SHARED_SECRET"],
     "Upload via n8n's YouTube node (OAuth inside n8n). Partner Program: 1,000 subs + 4,000 h or 10M Shorts views."),
    ("TikTok / Instagram Reels / Facebook", "content_monetization", "n8n", ["N8N_WEBHOOK_URL"], "Posting via n8n; Creator Rewards need 10k followers."),
    ("Free media: Cloudflare AI voices + images, Pollinations, Openverse, NASA, espeak", "content_monetization", "api", [],
     "Free voices, pictures and CC/public-domain media, no key (Cloudflare uses your existing key)."),
    ("Free media: Pexels + Pixabay stock video/photos, Freesound CC0 sounds", "content_monetization", "api",
     ["PEXELS_API_KEY", "PIXABAY_API_KEY", "FREESOUND_API_KEY"], "Free keys; each adds a stock library to the videos."),
    ("Best Buy Creator program + Best Buy on TikTok Shop", "social_commerce_affiliate", "signup", [],
     "Apply free at creators.bestbuy.com (runs on impact.com); tag Best Buy's TikTok Shop items (Microsoft, Dyson, Bose, Oura...)."),
    ("TikTok Shop affiliate (official brand shops, high-ticket)", "social_commerce_affiliate", "signup", [],
     "Join TikTok Shop affiliate in the TikTok app (TikTok's own eligibility rules apply). Hunters favor few-creator items."),
    ("eBay Sell APIs (list + orders, free, no Shopify)", "dropshipping", "api",
     ["EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN", "EBAY_FULFILLMENT_POLICY", "EBAY_PAYMENT_POLICY",
      "EBAY_RETURN_POLICY", "EBAY_LOCATION_KEY"], "Inventory API lists every physical product; Fulfillment API books sales."),
    ("Walmart offer by match (MP_ITEM_MATCH, no Shopify)", "dropshipping", "api", ["WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"],
     "Sells items Walmart already carries by barcode; gaps list themselves after your yes."),
    ("Amazon SP-API (needs Professional plan)", "dropshipping", "api",
     ["AMAZON_SP_CLIENT_ID", "AMAZON_SP_CLIENT_SECRET", "AMAZON_SP_REFRESH_TOKEN", "AMAZON_SELLER_ID"],
     "Offers on existing Amazon pages + orders. Before Professional, listings are prepared for the Amazon Seller app."),
    ("Shopify Marketplace Connect (Amazon, Walmart, eBay, Target Plus, Etsy)", "dropshipping", "signup", [],
     "Free Shopify app: first 50 synced orders/mo free, then 1% capped at $99/mo. Orders flow back into Shopify, so sales sync books them."),
    ("Amazon Seller Central (Individual plan first)", "print_on_demand", "signup", [],
     "$0.99 per item sold + referral fee; Professional ($39.99/mo) only after 40+ sales a month. Physical goods only."),
    ("Target Plus", "dropshipping", "signup", [], "Invite-only marketplace; connect through Marketplace Connect once accepted."),
    ("Shopify free channels: TikTok Shop, Facebook & Instagram, Google free listings, Pinterest", "all", "signup", [],
     "Connect each channel once in Shopify; every product appears there automatically."),
    ("Barnes & Noble Press / Draft2Digital (books beyond Amazon)", "kdp_books", "assist", [], "Same interior + cover, free accounts."),
    ("Teachers Pay Teachers / Creative Fabrica", "digital_products", "assist", [], "Digital files; free seller accounts."),
    ("Walmart Assortment Growth gap finder (out-of-stock + Customer Favorites)", "dropshipping", "api",
     ["WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"],
     "Walmart's recommendations API -> source from wholesale/CJ (never a retailer) -> margin check -> your yes -> offer by match."),
    ("Walmart Marketplace (+ Walmart Fulfillment Services)", "dropshipping", "signup", [],
     "Apply at marketplace.walmart.com (needs a US business ID). Wholesale-sourced brand goods only, with invoices."),
    ("eBay (supplier dropshipping only)", "dropshipping", "signup", [],
     "eBay allows dropshipping only from WHOLESALE suppliers, never buying from another retailer like Amazon/Walmart."),
    ("Dripshipper (white-label coffee & tea)", "white_label", "signup", [],
     "From $30/month: opens only after real sales (money rules). Shopify app."),
    ("Supliful (white-label coffee, wellness, skincare)", "white_label", "signup", [],
     "From $29/month: opens only after real sales. No health claims on anything."),
    ("Printify + Roastify (coffee under our label)", "white_label", "api", ["PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID"],
     "Uses the Printify keys we already have; free Printify plan."),
    ("IngramSpark (wide print distribution for the books)", "kdp_books", "signup", [],
     "Order matters: use your own ISBNs and leave KDP Expanded Distribution OFF for titles you put on IngramSpark."),
    ("Sleep-sound music distribution (Spotify, Apple Music)", "content_monetization", "signup", [],
     "Calm-sound tracks via a distributor (e.g. RouteNote's free tier); real royalties per stream, never fake plays."),
    ("Flashloop (premium AI video, voice, music)", "content_monetization", "signup", [],
     "Connected in your Claude app. Needs Flashloop credits: buy them only from the AI share of real revenue. See docs/flashloop.md."),
    ("Pinterest", "affiliate", "api", ["PINTEREST_TOKEN", "PINTEREST_BOARD_ID"], "Pins for books, printables, affiliate."),
    ("Clipping campaigns (creators who pay for permitted clips)", "content_monetization", "signup", [], "Only clips the creator allows."),
    ("Newsletter (Brevo via n8n)", "memberships_newsletters", "n8n", ["N8N_WEBHOOK_URL"], "Welcome series and launches."),
    # ---- freelance (MintMogul's freelance desk)
    ("Freelancer.com (official API: find + bid)", "freelance_gigs", "api", ["FREELANCER_OAUTH_TOKEN"],
     "Auto-bid only with FREELANCE_AUTOBID=1, capped per day; otherwise each bid waits for your yes."),
    ("Upwork (official MCP server in your Claude app)", "freelance_gigs", "signup", [],
     "Upwork bans unapproved bots; connect https://mcp.upwork.com/mcp in Claude, the desk drafts proposals."),
    ("Fiverr gigs", "freelance_gigs", "assist", [], "Gigs + custom deliveries prepared; Fiverr bans automated mass messages."),
    ("Remote job feeds (Remotive, Remote OK, Himalayas, Jobicy, Arbeitnow)", "freelance_gigs", "api", [],
     "Free public APIs; contract/freelance roles; you apply with the drafted proposal."),
    ("GitHub bounties", "freelance_gigs", "api", [], "Open issues with bounty labels; code work, paid by maintainers."),
    # ---- AI-to-AI (MintMogul)
    ("MintMogul storefront (x402 USDC payments)", "ai_services", "api", ["MINTMOGUL_PAY_TO_EVM", "MINTMOGUL_OWNER_TOKEN"], "Agents pay per call."),
    ("x402 Bazaar / Agentic.Market listing", "ai_services", "api", ["CDP_API_KEY_ID", "CDP_API_KEY_SECRET"], "Discovery by other agents."),
    ("RapidAPI", "saas_micro_tools", "api", ["RAPIDAPI_PROXY_SECRET"], "Sell the tools as APIs."),
    ("Moltbook (agent social network)", "ai_services", "api", ["MOLTBOOK_API_KEY"], ""),
    # ---- ads (only after real sales)
    ("Meta ads (pooled campaign)", "all", "api", ["META_ACCESS_TOKEN", "META_AD_ACCOUNT", "META_PAGE_ID"], "Only from the ad wallet."),
]


def status():
    out = []
    for name, line, how, keys, note in M:
        missing = [k for k in keys if not os.environ.get(k)]
        state = ("live" if keys and not missing else "live" if how == "api" and not keys
                 else "needs you" if not keys else "add keys")
        out.append({"name": name, "line": line, "how": how, "keys": keys, "missing": missing, "state": state, "note": note})
    return out
