"""Every realistic way an AI can make money online with $0 up front.

Each avenue carries an economics profile the engine uses for scoring, a
simulation baseline, the supply source (no inventory ever), and the
zero-cost organic channels it can push before any ad money exists.
"""

AVENUES = {
    "digital_products": {
        "label": "Digital Products",
        "desc": "Templates, planners, prompt packs, ebooks, printables, Notion/Canva kits. AI creates the file; 95%+ margin.",
        "price": (7, 49), "unit_cost": 0.0, "fee_pct": 0.10, "base_cvr": 0.025, "base_cpc": 0.55,
        "speed": 1.0, "upfront": 0, "supply": "AI-generated (in-house)",
        "stores": ["Gumroad", "Etsy (digital)", "Shopify digital", "Lemon Squeezy", "Payhip"],
        "organic": ["Pinterest pins", "TikTok/Reels faceless videos", "SEO blog posts", "Reddit value posts"],
        "types": ["Notion template", "Canva template pack", "printable planner", "budget spreadsheet",
                  "ChatGPT prompt pack", "mini ebook guide", "SOP template bundle", "resume template kit",
                  "social media content calendar", "wedding planner printable", "meal planner printable",
                  "Lightroom preset pack", "study guide bundle", "business plan template", "invoice template kit"],
    },
    "print_on_demand": {
        "label": "Print on Demand",
        "desc": "AI designs for shirts, mugs, posters, phone cases. Printify/Printful print & ship only after a sale is paid.",
        "price": (19, 39), "unit_cost": 11.5, "fee_pct": 0.08, "base_cvr": 0.018, "base_cpc": 0.45,
        "speed": 0.8, "upfront": 0, "supply": "Printify / Printful (on demand)",
        "stores": ["Etsy", "Shopify", "TikTok Shop", "Amazon Merch"],
        "organic": ["Pinterest", "TikTok", "Instagram niche pages"],
        "types": ["funny niche t-shirt", "minimalist poster", "custom pet portrait mug", "hobby hoodie",
                  "motivational desk poster", "profession humor mug", "retro sunset tee", "zodiac print",
                  "personalized name canvas", "dad joke shirt", "nurse appreciation tumbler"],
    },
    "affiliate": {
        "label": "Affiliate Marketing",
        "desc": "Promote other companies' products for commission (10-75%). No product, no support, no inventory.",
        "price": (30, 200), "unit_cost": 0.0, "fee_pct": 0.0, "commission": (0.08, 0.5),
        "base_cvr": 0.02, "base_cpc": 0.35, "speed": 0.9, "upfront": 0,
        "supply": "Amazon Associates, ClickBank, Impact, CJ, ShareASale, PartnerStack",
        "stores": ["Landing page", "Review blog", "YouTube", "Comparison site"],
        "organic": ["SEO comparison articles", "YouTube reviews", "Pinterest", "Reddit answers"],
        "types": ["SaaS tool comparison", "best-of buying guide", "software review", "online course review",
                  "AI tool roundup", "home gadget review", "web hosting comparison", "VPN comparison",
                  "budget app review", "productivity app review"],
    },
    "dropshipping": {
        "label": "Dropshipping",
        "desc": "List trending physical products; supplier ships direct after the customer pays. Cash-positive per order.",
        "price": (19, 69), "unit_cost": 8.0, "fee_pct": 0.05, "base_cvr": 0.015, "base_cpc": 0.6,
        "speed": 0.7, "upfront": 0, "supply": "CJ Dropshipping, AliExpress via DSers, Spocket, Zendrop",
        "stores": ["Shopify", "TikTok Shop", "eBay"],
        "organic": ["TikTok viral demo videos", "Instagram Reels", "YouTube Shorts"],
        "types": ["viral kitchen gadget", "pet grooming tool", "car organizer", "LED desk lamp",
                  "posture corrector", "portable blender", "phone mount", "cable organizer kit",
                  "smart plant pot", "travel organizer set", "massage gun mini"],
    },
    "content_monetization": {
        "label": "Content Monetization",
        "desc": "Faceless YouTube/TikTok channels and SEO sites monetized by ads, sponsors and affiliate links.",
        "price": (0, 0), "unit_cost": 0.0, "fee_pct": 0.45, "rpm": (2, 12),
        "base_cvr": 0.0, "base_cpc": 0.15, "speed": 0.4, "upfront": 0,
        "supply": "AI scripts + free TTS + stock/AI visuals",
        "stores": ["YouTube", "TikTok Creator Rewards", "Blog + AdSense/Ezoic", "Newsletter (beehiiv)"],
        "organic": ["the content IS the marketing"],
        "types": ["faceless explainer channel", "finance tips shorts", "history facts channel",
                  "niche SEO blog", "AI news newsletter", "reddit story narration channel"],
    },
    "ai_services": {
        "label": "AI-Delivered Services",
        "desc": "Sell done-for-you services the AI fulfils: copywriting, logos, product descriptions, SEO audits.",
        "price": (25, 150), "unit_cost": 0.5, "fee_pct": 0.2, "base_cvr": 0.02, "base_cpc": 0.9,
        "speed": 0.85, "upfront": 0, "supply": "AI fulfilment (owner reviews before delivery)",
        "stores": ["Own landing page + Stripe", "Fiverr", "Upwork", "Contra"],
        "organic": ["LinkedIn posts", "Reddit r/forhire", "cold outreach to opted-in leads"],
        "types": ["Shopify product description pack", "SEO blog article package", "logo + brand kit",
                  "resume rewrite", "Amazon listing optimization", "email sequence writing",
                  "social media 30-day content pack"],
    },
    "saas_micro_tools": {
        "label": "Micro-SaaS / Tools",
        "desc": "Tiny paid web tools/GPT wrappers/Chrome extensions. Recurring revenue, near-zero cost to run.",
        "price": (5, 29), "unit_cost": 0.3, "fee_pct": 0.08, "base_cvr": 0.012, "base_cpc": 1.1,
        "speed": 0.5, "upfront": 0, "supply": "AI-coded, hosted free (GitHub Pages / Cloudflare)",
        "stores": ["Own site + Lemon Squeezy", "Chrome Web Store", "Product Hunt"],
        "organic": ["Product Hunt launch", "SEO tool pages", "Reddit", "Hacker News Show HN"],
        "types": ["AI caption generator", "invoice generator", "YouTube title tool", "PDF summarizer",
                  "resume scorer", "keyword clustering tool", "QR menu builder"],
    },
    "lead_gen": {
        "label": "Lead Gen & Brokerage",
        "desc": "Generate qualified leads for local businesses / B2B and sell them per lead or per closed deal.",
        "price": (20, 90), "unit_cost": 0.0, "fee_pct": 0.0, "base_cvr": 0.035, "base_cpc": 1.4,
        "speed": 0.6, "upfront": 0, "supply": "Buyers: local contractors, agencies, SaaS partner programs",
        "stores": ["Landing pages", "Lead marketplaces", "Direct buyer agreements"],
        "organic": ["Local SEO pages", "Google Business guides", "Facebook groups (rules permitting)"],
        "types": ["roof repair leads", "solar quote leads", "home cleaning leads", "B2B SaaS demo leads",
                  "moving company leads", "dentist patient leads", "HVAC service leads"],
    },
}

NICHES = [
    "pet owners", "new moms", "nurses", "teachers", "gym beginners", "small business owners", "realtors",
    "college students", "gamers", "remote workers", "hikers", "home bakers", "gardeners", "fishermen",
    "truckers", "wedding planners", "ADHD productivity", "personal finance beginners", "content creators",
    "coffee lovers", "car enthusiasts", "dog trainers", "yoga", "minimalists", "side hustlers",
    "Etsy sellers", "freelancers", "homeschool parents", "seniors tech help", "plant parents",
    "golfers", "camping families", "nail techs", "barbers", "photographers", "crafters",
]


# ---------------------------------------------------------------------------
# v3: universal reach. More business models so the system can sell essentially
# anything that is legal and needs no money up front.
AVENUES.update({
    "kdp_books": {
        "label": "Print-on-Demand Books",
        "desc": "Journals, logbooks, puzzle, activity and coloring books, short guides on Amazon KDP / Lulu. Printed per order.",
        "price": (7, 19), "unit_cost": 3.2, "fee_pct": 0.40, "base_cvr": 0.03, "base_cpc": 0.35,
        "speed": 0.7, "upfront": 0, "supply": "Amazon KDP / Lulu / IngramSpark (printed on demand)",
        "stores": ["Amazon KDP", "Lulu", "IngramSpark"], "organic": ["Amazon search", "Pinterest", "BookTok"],
        "types": ["gratitude journal", "fishing logbook", "large print word search", "adult coloring book",
                  "habit tracker journal", "recipe keeper book", "password logbook", "sudoku puzzle book",
                  "workout log book", "travel journal", "gardening planner book", "budget planner book"],
    },
    "stock_assets": {
        "label": "Stock & Design Assets",
        "desc": "AI images, vectors, icon sets, mockups, textures, website and slide templates licensed on stock marketplaces.",
        "price": (3, 39), "unit_cost": 0.0, "fee_pct": 0.45, "base_cvr": 0.02, "base_cpc": 0.4,
        "speed": 0.6, "upfront": 0, "supply": "AI-generated (in-house), labelled as AI where required",
        "stores": ["Adobe Stock", "Creative Market", "Envato", "Freepik", "Etsy digital"],
        "organic": ["marketplace search", "Pinterest", "Dribbble/Behance"],
        "types": ["seamless pattern pack", "icon set", "device mockup pack", "watercolor clipart bundle",
                  "pitch deck template", "Framer website template", "Webflow template", "social media template kit",
                  "texture pack", "logo template pack", "illustration bundle", "email newsletter template"],
    },
    "prompts_and_ai_tools": {
        "label": "Prompts & AI Workflows",
        "desc": "Prompt packs, custom GPT setups, automation templates (Make/Zapier/n8n) sold on prompt and template marketplaces.",
        "price": (4, 39), "unit_cost": 0.0, "fee_pct": 0.2, "base_cvr": 0.025, "base_cpc": 0.5,
        "speed": 0.9, "upfront": 0, "supply": "AI-generated (in-house)",
        "stores": ["PromptBase", "Gumroad", "Etsy digital", "n8n/Make template galleries"],
        "organic": ["marketplace search", "X/Twitter threads", "YouTube tutorials"],
        "types": ["Midjourney prompt pack", "ChatGPT business prompt bundle", "n8n automation template",
                  "Make.com scenario pack", "custom GPT setup guide", "AI headshot prompt pack",
                  "AI video prompt pack", "Zapier workflow bundle"],
    },
    "online_courses": {
        "label": "Courses & Guides",
        "desc": "AI-scripted mini courses, workshops and cohort-free video guides with workbook. Sold on course marketplaces and own checkout.",
        "price": (19, 149), "unit_cost": 0.0, "fee_pct": 0.3, "base_cvr": 0.012, "base_cpc": 0.9,
        "speed": 0.5, "upfront": 0, "supply": "AI-scripted, owner-reviewed",
        "stores": ["Udemy", "Gumroad", "Teachable", "Payhip", "Skillshare"],
        "organic": ["marketplace search", "YouTube", "SEO"],
        "types": ["Excel for beginners course", "Etsy shop startup course", "Canva design course",
                  "Notion productivity course", "freelance writing course", "AI tools for small business course",
                  "bookkeeping basics course", "Shopify setup course", "resume and interview course"],
    },
    "memberships_newsletters": {
        "label": "Newsletters & Memberships",
        "desc": "Niche newsletters and paid communities monetized by subscriptions, sponsorships and affiliate links.",
        "price": (5, 15), "unit_cost": 0.0, "fee_pct": 0.1, "base_cvr": 0.01, "base_cpc": 0.8,
        "speed": 0.35, "upfront": 0, "supply": "AI-researched and written, owner-reviewed",
        "stores": ["beehiiv", "Substack", "Whop", "Patreon"],
        "organic": ["recommendation networks", "X/LinkedIn", "SEO archives"],
        "types": ["AI tools weekly newsletter", "local deals newsletter", "remote jobs digest",
                  "niche investing research letter", "Etsy seller trends newsletter", "grant opportunities digest",
                  "real estate market brief", "ecommerce trends newsletter"],
    },
    "freelance_gigs": {
        "label": "Freelance Gigs",
        "desc": "Productized services listed on freelance marketplaces, fulfilled with AI and reviewed by you before delivery.",
        "price": (15, 120), "unit_cost": 0.5, "fee_pct": 0.2, "base_cvr": 0.03, "base_cpc": 1.0,
        "speed": 0.8, "upfront": 0, "supply": "AI fulfilment + owner review",
        "stores": ["Fiverr", "Upwork", "Contra", "PeoplePerHour"],
        "organic": ["marketplace search", "LinkedIn", "portfolio site"],
        "types": ["blog post writing gig", "product description gig", "transcription gig", "translation gig",
                  "AI voiceover gig", "slide deck design gig", "data entry cleanup gig", "SEO keyword research gig",
                  "podcast show notes gig", "resume writing gig", "logo concept gig"],
    },
    "service_arbitrage": {
        "label": "Service Arbitrage",
        "desc": "Sell a service at retail, subcontract delivery to vetted freelancers, keep the margin. Customer pays first.",
        "price": (150, 1500), "unit_cost": 0, "cost_pct": 0.6, "fee_pct": 0.05, "base_cvr": 0.004, "base_cpc": 2.5,
        "speed": 0.5, "upfront": 0, "supply": "Freelancers on Upwork/Fiverr/OnlineJobs (paid after the client pays)",
        "stores": ["Own landing page + Stripe", "LinkedIn", "Clutch-style directories"],
        "organic": ["LinkedIn", "cold email to opted-in leads", "local SEO"],
        "types": ["website build package", "Shopify store setup", "SEO monthly package", "video editing retainer",
                  "bookkeeping cleanup", "social media management", "Google Business Profile optimization",
                  "app MVP prototype", "email marketing setup"],
    },
    "b2b_brokerage": {
        "label": "B2B Brokerage & Sourcing",
        "desc": "Connect business buyers with manufacturers and wholesalers; earn a commission or finder's fee on closed deals.",
        "price": (150, 2000), "unit_cost": 0.0, "fee_pct": 0.0, "base_cvr": 0.0012, "base_cpc": 3.0,
        "speed": 0.3, "upfront": 0, "supply": "Manufacturers and wholesalers with commission / referral agreements",
        "stores": ["Own landing page", "Alibaba/Thomasnet sourcing", "LinkedIn", "procurement portals"],
        "organic": ["LinkedIn", "industry forums", "SEO", "public procurement listings"],
        "types": ["custom packaging sourcing", "promotional products sourcing", "restaurant supply sourcing",
                  "janitorial supply contracts", "private label manufacturing broker", "office furniture sourcing",
                  "industrial parts sourcing", "uniform and workwear sourcing"],
    },
    "social_commerce_affiliate": {
        "label": "Social Commerce Affiliate",
        "desc": "Promote other brands' products through TikTok Shop / Amazon Influencer / Instagram affiliate. Free samples, pure commission.",
        "price": (15, 80), "unit_cost": 0.0, "fee_pct": 0.0, "commission": (0.1, 0.25), "base_cvr": 0.02,
        "base_cpc": 0.3, "speed": 0.7, "upfront": 0, "supply": "Brands' affiliate programs (TikTok Shop, Amazon Influencer, LTK)",
        "stores": ["TikTok Shop affiliate", "Amazon Influencer storefront", "LTK", "Instagram"],
        "organic": ["short video", "storefront search", "Pinterest"],
        "types": ["kitchen gadget showcase", "skincare tool review", "home organization finds", "desk setup finds",
                  "pet product finds", "travel gear finds", "fitness accessory review", "car accessory finds"],
    },
    "printables_3d_audio": {
        "label": "3D, Audio & Specialty Files",
        "desc": "3D-printable STL files, sound effect packs, royalty-free music loops, embroidery files, laser-cut SVGs.",
        "price": (3, 29), "unit_cost": 0.0, "fee_pct": 0.15, "base_cvr": 0.025, "base_cpc": 0.4,
        "speed": 0.6, "upfront": 0, "supply": "AI-assisted design (in-house), rights-cleared",
        "stores": ["Etsy digital", "Cults3D", "Printables", "Gumroad", "Pond5"],
        "organic": ["marketplace search", "Pinterest", "maker communities"],
        "types": ["laser cut SVG bundle", "embroidery design pack", "3D printable desk organizer",
                  "3D printable planter", "lo-fi music loop pack", "sound effects pack", "cricut SVG bundle",
                  "tabletop miniature terrain STL"],
    },
})

# More physical categories for dropshipping and POD so it can sell across the whole market.
AVENUES["dropshipping"]["types"] += [
    "pet water fountain", "cordless car vacuum", "sunrise alarm clock", "resistance band set", "bamboo bath caddy",
    "magnetic phone charger stand", "electric milk frother", "shower filter head", "bike phone holder",
    "camping lantern", "under-bed storage bags", "standing desk mat", "posture seat cushion", "jewelry organizer",
    "beard grooming kit", "makeup brush cleaner", "garden kneeler seat", "ice roller", "packing cubes set",
    "LED strip lights", "cable management box", "kitchen scale", "spice rack organizer", "cat window perch"]
AVENUES["print_on_demand"]["types"] += [
    "custom name necklace", "canvas wall art", "throw pillow", "tote bag", "phone case", "jigsaw puzzle",
    "doormat", "wall calendar", "sticker pack", "embroidered cap", "pet bandana", "beach towel", "yoga mat",
    "coffee table book", "acrylic plaque", "ornament"]
AVENUES["affiliate"]["types"] += [
    "CRM software comparison", "email marketing tool review", "website builder comparison", "credit-free budgeting app review",
    "meal kit comparison", "language app review", "online course platform comparison", "password manager comparison",
    "project management tool review", "standing desk buying guide", "mattress buying guide", "coffee maker buying guide"]
AVENUES["ai_services"]["types"] += [
    "AI voiceover package", "podcast editing package", "translation package", "YouTube thumbnail pack",
    "Etsy listing SEO package", "pitch deck rewrite", "LinkedIn profile rewrite", "newsletter writing package"]
AVENUES["saas_micro_tools"]["types"] += [
    "Chrome extension tab manager", "Etsy SEO tag generator", "Shopify review widget", "meeting notes summarizer",
    "invoice reminder bot", "social post scheduler lite", "AI product photo background remover", "habit tracker app"]
AVENUES["lead_gen"]["types"] += [
    "roofing estimate leads", "pool cleaning leads", "landscaping leads", "pest control leads", "window cleaning leads",
    "garage door repair leads", "junk removal leads", "auto detailing leads"]
# From the Nov 2026 video batch: what is selling now.
AVENUES["print_on_demand"]["types"] += [
    "two-word slogan sweatshirt", "book club sweatshirt", "coffee lover crewneck", "personalized name blanket",
    "personalized pet blanket", "new mom mug", "first Christmas ornament", "embroidered hobby sweatshirt"]
AVENUES["dropshipping"]["types"] += [   # boring problem-solvers outsell flashy gadgets
    "portable camping toilet", "car sunglasses holder", "hanging laundry hamper", "door draft stopper",
    "baby reflux sleep wedge", "drawer divider set", "shoe rack organizer", "toilet night light"]
AVENUES["affiliate"]["types"] += [
    "Best Buy tech gift guide", "headphones buying guide", "home gym console review", "smart TV buying guide",
    "laptop for students guide"]
AVENUES["social_commerce_affiliate"]["types"] = AVENUES.get("social_commerce_affiliate", {}).get("types", []) + [
    "Best Buy TikTok Shop tech pick", "high-ticket official-shop item (low creator count)", "winter jacket from an official shop",
    "wireless earbuds from an official shop", "family game console from an official shop", "skincare set with few creators"]
AVENUES["kdp_books"]["types"] = AVENUES["kdp_books"].get("types", []) + [
    "30-day kids prayer book", "short how-to guide under 50 pages", "seasonal coloring book"]
AVENUES["content_monetization"]["types"] = AVENUES["content_monetization"].get("types", []) + [
    "long-form faceless documentary channel", "sleep sounds on Spotify and Apple Music"]

# White label / private label: someone else makes it, it ships under OUR brand (coffee, tea, candles, skincare,
# NFC review cards...). Suppliers charge a monthly app fee, so this line opens only after real sales (money rules).
AVENUES["white_label"] = {
    "label": "White Label / Private Label",
    "desc": "Sell products made by a supplier under our own brand; the supplier prints our label and ships to the buyer.",
    "price": (18, 60), "unit_cost": 9.0, "cost_pct": 0.45, "fee_pct": 0.06, "base_cvr": 0.018, "base_cpc": 0.9,
    "speed": 0.5, "upfront": 30, "supply": ("Dripshipper (coffee & tea, from $30/mo), Supliful (coffee, wellness, skincare, from "
                                            "$29/mo), Printify + Roastify coffee, NFC card makers"),
    "stores": ["Shopify", "Etsy (handmade rules apply)", "TikTok Shop", "Amazon"],
    "organic": ["TikTok", "Pinterest", "Instagram", "local businesses (NFC cards)"],
    "types": ["private label coffee blend", "flavored coffee sampler", "loose leaf tea gift set", "mushroom coffee",
              "soy candle collection", "body scrub set", "lip balm set", "NFC Google review stand for local businesses",
              "NFC smart business card", "pet treats private label", "hot cocoa gift tin"],
    "rules": ("No health claims on food, tea, coffee or skincare. Supplements/ingestibles need supplier compliance docs. "
              "Open only after real sales (monthly supplier fee)."),
}

NICHES += ["new homeowners", "pickleball players", "runners", "vegans", "bird watchers", "knitters", "teachers aides",
           "small landlords", "food truck owners", "wedding photographers", "dentists", "personal trainers",
           "solo founders", "musicians", "language learners", "retirees", "military spouses", "van lifers",
           "aquarium hobbyists", "chess players", "board gamers", "RV owners", "beekeepers", "therapists"]

# ---------------------------------------------------------------------------
# Organic distribution: where each model gets FREE buyers, and how well it fits each channel (0..1).
# 'marketplace' = buyer traffic built into the store itself (Etsy, Amazon, Fiverr search...)
ORGANIC_FIT = {
    "digital_products":        {"marketplace": .8, "seo": .6, "pinterest": .9, "short_video": .6, "community": .5, "email": .7, "partners": .5, "free_listings": .3},
    "print_on_demand":         {"marketplace": .9, "seo": .3, "pinterest": .8, "short_video": .6, "community": .3, "email": .4, "partners": .4, "free_listings": .8},
    "affiliate":               {"marketplace": .1, "seo": 1., "pinterest": .7, "short_video": .6, "community": .5, "email": .7, "partners": .1, "free_listings": .0},
    "dropshipping":            {"marketplace": .6, "seo": .3, "pinterest": .5, "short_video": .9, "community": .3, "email": .5, "partners": .7, "free_listings": .9},
    "content_monetization":    {"marketplace": .1, "seo": .9, "pinterest": .5, "short_video": 1., "community": .5, "email": .8, "partners": .2, "free_listings": .0},
    "ai_services":             {"marketplace": .6, "seo": .5, "pinterest": .1, "short_video": .3, "community": .6, "email": .6, "partners": .5, "free_listings": .2},
    "saas_micro_tools":        {"marketplace": .6, "seo": .8, "pinterest": .2, "short_video": .5, "community": .8, "email": .6, "partners": .6, "free_listings": .3},
    "lead_gen":                {"marketplace": .2, "seo": .9, "pinterest": .1, "short_video": .3, "community": .4, "email": .3, "partners": .5, "free_listings": .7},
    "kdp_books":               {"marketplace": 1., "seo": .2, "pinterest": .6, "short_video": .5, "community": .3, "email": .3, "partners": .2, "free_listings": .2},
    "stock_assets":            {"marketplace": 1., "seo": .3, "pinterest": .6, "short_video": .2, "community": .4, "email": .3, "partners": .2, "free_listings": .0},
    "prompts_and_ai_tools":    {"marketplace": .8, "seo": .5, "pinterest": .3, "short_video": .6, "community": .7, "email": .5, "partners": .3, "free_listings": .0},
    "online_courses":          {"marketplace": .8, "seo": .6, "pinterest": .4, "short_video": .7, "community": .5, "email": .8, "partners": .6, "free_listings": .1},
    "memberships_newsletters": {"marketplace": .5, "seo": .6, "pinterest": .3, "short_video": .5, "community": .6, "email": 1., "partners": .7, "free_listings": .0},
    "freelance_gigs":          {"marketplace": 1., "seo": .3, "pinterest": .1, "short_video": .2, "community": .5, "email": .3, "partners": .2, "free_listings": .2},
    "service_arbitrage":       {"marketplace": .4, "seo": .7, "pinterest": .1, "short_video": .3, "community": .6, "email": .6, "partners": .6, "free_listings": .6},
    "b2b_brokerage":           {"marketplace": .3, "seo": .7, "pinterest": .0, "short_video": .1, "community": .6, "email": .7, "partners": .7, "free_listings": .4},
    "social_commerce_affiliate": {"marketplace": .7, "seo": .3, "pinterest": .6, "short_video": 1., "community": .3, "email": .3, "partners": .0, "free_listings": .0},
    "printables_3d_audio":     {"marketplace": .9, "seo": .4, "pinterest": .7, "short_video": .4, "community": .7, "email": .3, "partners": .2, "free_listings": .0},
}

# Free-traffic marketplaces per model (cross-listed automatically: more listings = more chances to sell)
MARKETPLACES = {
    "digital_products": ["Etsy", "Gumroad Discover", "Payhip", "Creative Market", "Shopify"],
    "print_on_demand": ["Etsy", "Amazon", "Walmart", "eBay", "TikTok Shop", "Redbubble", "TeePublic", "Amazon Merch", "Zazzle"],
    "affiliate": ["Review site", "Pinterest", "YouTube"],
    "dropshipping": ["Shopify", "Amazon", "Walmart", "eBay", "Target Plus", "TikTok Shop", "Facebook Shops", "Google Shopping (free)"],
    "content_monetization": ["YouTube", "TikTok", "Blog", "beehiiv"],
    "ai_services": ["Fiverr", "Upwork", "Contra", "Own site"],
    "saas_micro_tools": ["Chrome Web Store", "Product Hunt", "AppSumo", "Own site"],
    "lead_gen": ["Local landing pages", "Google Business guides", "Lead marketplaces"],
    "kdp_books": ["Amazon KDP", "IngramSpark", "Barnes & Noble Press", "Draft2Digital", "Lulu", "TikTok Shop"],
    "stock_assets": ["Adobe Stock", "Creative Market", "Envato", "Freepik", "Etsy"],
    "prompts_and_ai_tools": ["PromptBase", "Gumroad", "Etsy", "n8n templates"],
    "online_courses": ["Udemy", "Gumroad", "Payhip", "Skillshare"],
    "memberships_newsletters": ["beehiiv", "Substack", "Whop"],
    "freelance_gigs": ["Fiverr", "Upwork", "Contra", "PeoplePerHour"],
    "service_arbitrage": ["Own site", "LinkedIn", "Local directories"],
    "b2b_brokerage": ["Own site", "LinkedIn", "Procurement portals"],
    "social_commerce_affiliate": ["TikTok Shop", "Amazon storefront", "LTK"],
    "printables_3d_audio": ["Etsy", "Cults3D", "Printables", "Gumroad", "Pond5"],
}
ORGANIC_FIT["white_label"] = {"marketplace": .6, "seo": .5, "pinterest": .7, "short_video": .9, "community": .4, "email": .7, "partners": .4, "free_listings": .5}
MARKETPLACES["white_label"] = ["Shopify", "Amazon", "Walmart", "eBay", "Target Plus", "TikTok Shop", "Etsy"]
for _k, _v in AVENUES.items():
    _v.setdefault("fit", ORGANIC_FIT.get(_k, {}))
    _v.setdefault("marketplaces", MARKETPLACES.get(_k, []))


# v4: children's coloring & activity books on every platform (built by the studio factory)
AVENUES["kdp_books"]["types"] += [
    "toddler first coloring book", "kids coloring book", "things that go coloring book for toddlers", "nature coloring book for kids",
    "bedtime coloring book for toddlers", "kids mazes activity book", "ABC letter tracing workbook", "dot to dot activity book for kids",
    "big activity book for kids", "easy mandala coloring book for kids", "dinosaur coloring book for kids",
    "unicorn coloring book for kids", "farm animals coloring book for toddlers", "ocean animals coloring book for kids",
    "construction vehicles coloring book", "habit tracker journal", "lined journal"]
AVENUES["kdp_books"]["stores"] = ["Amazon KDP", "Lulu Bookstore", "Barnes & Noble Press", "IngramSpark", "Your Shopify (printed by Lulu)"]
MARKETPLACES["kdp_books"] = ["Amazon KDP", "Lulu Bookstore", "Barnes & Noble Press", "IngramSpark", "Shopify (Lulu print)",
                             "Etsy (printable PDF)", "Teachers Pay Teachers"]
AVENUES["kdp_books"]["marketplaces"] = MARKETPLACES["kdp_books"]
AVENUES["kdp_books"]["supply"] = "Amazon KDP prints Amazon orders; Lulu Print API prints every other order after payment"
AVENUES["digital_products"]["types"] += [
    "printable kids coloring pages", "preschool tracing worksheets", "kids activity printables", "printable mazes for kids",
    "printable dot to dot pages"]
MARKETPLACES["digital_products"] = MARKETPLACES["digital_products"] + ["Teachers Pay Teachers"]
AVENUES["digital_products"]["marketplaces"] = MARKETPLACES["digital_products"]
NICHES += ["parents of toddlers", "preschool teachers", "grandparents", "daycare providers", "kindergarten teachers"]
