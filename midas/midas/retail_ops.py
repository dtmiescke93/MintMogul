"""Retail sourcing intelligence loop: evidence-first, approval-only, zero-spend.

This module intentionally does not scrape marketplaces, buy inventory, publish listings,
or contact suppliers. It processes owner/imported evidence and produces auditable drafts.
"""
from __future__ import annotations

import json
import math
import time
from urllib.parse import quote_plus, urlparse

# Broad source universe: retailers, marketplaces, resale apps, outlet programs and non-auction liquidation suppliers.
# Search presence is a lead only; every channel still needs source-specific verification.
SCAN_SOURCES_PER_RUN = 8          # sources searched per external scan (2-4 searches each)
MARKETPLACE_DOMAINS = {
    "amazon": ("amazon.com",), "walmart": ("walmart.com",), "tiktok_shop": ("shop.tiktok.com", "tiktok.com"),
    "ebay": ("ebay.com",), "target": ("target.com",),
    "best_buy": ("bestbuy.com",), "home_depot": ("homedepot.com",),
    "lowes": ("lowes.com",), "costco": ("costco.com",),
    "sams_club": ("samsclub.com",), "macys": ("macys.com",),
    "kohls": ("kohls.com",), "wayfair": ("wayfair.com",),
    "newegg": ("newegg.com",), "bh_photo": ("bhphotovideo.com",),
    "staples": ("staples.com",), "officedepot": ("officedepot.com",),
    "menards": ("menards.com",), "harbor_freight": ("harborfreight.com",),
    "tractor_supply": ("tractorsupply.com",), "chewy": ("chewy.com",),
    "autozone": ("autozone.com",), "advance_auto": ("shop.advanceautoparts.com", "advanceautoparts.com"),
    "gamestop": ("gamestop.com",), "ikea": ("ikea.com",), "nordstrom": ("nordstrom.com",),
    "dicks_sporting_goods": ("dickssportinggoods.com",), "academy": ("academy.com",),
    "rei": ("rei.com",), "bass_pro": ("basspro.com",), "cabelas": ("cabelas.com",),
    "petco": ("petco.com",), "walgreens": ("walgreens.com",), "cvs": ("cvs.com",),
    "ulta": ("ulta.com",), "sephora": ("sephora.com",),
    "etsy": ("etsy.com",), "temu": ("temu.com",),
    "aliexpress": ("aliexpress.com",), "alibaba": ("alibaba.com",),
    "mercari": ("mercari.com",), "poshmark": ("poshmark.com",),
    "depop": ("depop.com",), "offerup": ("offerup.com",),
    "facebook_marketplace": ("facebook.com",), "craigslist": ("craigslist.org",),
    "stockx": ("stockx.com",), "goat": ("goat.com",),
    "reverb": ("reverb.com",), "grailed": ("grailed.com",),
    "direct_liquidation": ("directliquidation.com",), "bulq": ("bulq.com",),
    "via_trading": ("viatrading.com",), "shopify": ("myshopify.com",),
    "amazon_renewed": ("amazon.com",), "amazon_outlet": ("amazon.com",),
    "walmart_restored": ("walmart.com",), "target_clearance": ("target.com",),
    "bestbuy_outlet": ("bestbuy.com",), "bestbuy_open_box": ("bestbuy.com",),
    "ebay_refurbished": ("ebay.com",), "homedepot_clearance": ("homedepot.com",),
    "lowes_clearance": ("lowes.com",), "costco_clearance": ("costco.com",),
    "macys_backstage": ("macys.com",),
}
MARKETPLACES = tuple(MARKETPLACE_DOMAINS)

MIN_MARGIN = 0.18
MIN_EVIDENCE = 2
CAPTURE_RATE = 0.20
HIGH_TICKET_PREFIX = "HIGH-TICKET | "
HIGH_TICKET_MIN_PRICE = 500.0
HIGH_TICKET_MIN_PROFIT = 150.0
HIGH_TICKET_MIN_MARGIN = 0.25
HIGH_TICKET_MIN_ROI = 0.35
HIGH_TICKET_MIN_EVIDENCE = 3
HIGH_TICKET_MAX_START_UNITS = 3
HIGH_TICKET_MAX_PILOT_CAPITAL = 2500.0
RESTRICTED = (
    "firearm", "ammunition", "weapon", "knife", "switchblade", "pepper spray",
    "vape", "cigarette", "nicotine", "alcohol", "prescription drug", "controlled substance",
    "supplement", "steroid", "counterfeit", "replica", "fake designer",
)

AGENTS = [
    {"id": f"{m}-discover-{i}", "marketplace": m, "stage": "discovery",
     "name": n, "job": j}
    for m, names in {
        "amazon": [("Stockout Scout", "Find unavailable or low-stock ASINs"), ("Demand Analyst", "Verify recent demand and sales velocity"), ("Competition Auditor", "Check price history, seller count and stockout evidence")],
        "walmart": [("Availability Scout", "Find unavailable Walmart catalog products"), ("Demand Analyst", "Verify demand and price movement"), ("Competition Auditor", "Check competing offers and stockout evidence")],
        "ebay": [("Scarcity Scout", "Find scarce or ended listings"), ("Sell-through Analyst", "Verify completed-sale volume and price"), ("Competition Auditor", "Check active supply, condition and sell-through")],
    }.items() for i, (n, j) in enumerate(names, 1)
] + [
    {"id": f"{m}-source-{i}", "marketplace": m, "stage": "sourcing",
     "name": n, "job": j}
    for m, names in {
        "amazon": [("Distributor Hunter", "Identify legitimate distributors and wholesalers"), ("Inventory Verifier", "Verify exact-match stock, MOQ and lead time"), ("Unit Economics Analyst", "Calculate fees, landed cost, revenue and ROI")],
        "walmart": [("Distributor Hunter", "Identify legitimate distributors and wholesalers"), ("Inventory Verifier", "Verify exact-match stock, MOQ and lead time"), ("Unit Economics Analyst", "Calculate fees, landed cost, revenue and ROI")],
        "ebay": [("Wholesale Hunter", "Identify legitimate wholesalers and liquidators"), ("Inventory Verifier", "Verify exact-match stock, MOQ and lead time"), ("Unit Economics Analyst", "Calculate fees, landed cost, revenue and ROI")],
    }.items() for i, (n, j) in enumerate(names, 1)
] + [
    {"id": f"{m}-high-discover-{i}", "marketplace": m, "stage": "high_ticket_discovery",
     "name": n, "job": j}
    for m, names in {
        "amazon": [("Premium Stockout Scout", "Find scarce premium products and exact ASINs"), ("High-Value Demand Analyst", "Verify completed sales, pricing and buyer demand"), ("Premium Competition Auditor", "Audit seller depth, price volatility and authenticity risks")],
        "walmart": [("Commercial Availability Scout", "Find premium and commercial assortment gaps"), ("High-Value Demand Analyst", "Verify commercial demand and price stability"), ("Premium Competition Auditor", "Audit offer depth, seller quality and warranty risks")],
        "ebay": [("Specialty Scarcity Scout", "Find scarce professional and specialist listings"), ("High-Value Sell-Through Analyst", "Verify completed sales and realized price ranges"), ("Premium Competition Auditor", "Audit condition, returns and counterfeit exposure")],
    }.items() for i, (n, j) in enumerate(names, 1)
] + [
    {"id": f"{m}-high-source-{i}", "marketplace": m, "stage": "high_ticket_sourcing",
     "name": n, "job": j}
    for m, names in {
        "amazon": [("Authorized Distributor Hunter", "Find brand-authorized wholesale channels"), ("Serial / Warranty Verifier", "Verify exact SKU, serials, warranty and stock"), ("Capital Risk Analyst", "Model landed cost, cash exposure, ROI and downside")],
        "walmart": [("Commercial Distributor Hunter", "Find legitimate commercial distributors"), ("Inventory / Warranty Verifier", "Verify exact model, stock, lead time and warranty"), ("Capital Risk Analyst", "Model landed cost, fees, margin and downside")],
        "ebay": [("Specialist Wholesaler Hunter", "Find legitimate specialist wholesalers and liquidators"), ("Condition / Provenance Verifier", "Verify provenance, condition, serials and stock"), ("Capital Risk Analyst", "Model realized resale, fees, returns and capital exposure")],
    }.items() for i, (n, j) in enumerate(names, 1)
] + [
    {"id": "central-opportunity-manager", "marketplace": "all", "stage": "orchestration", "name": "Opportunity Manager", "job": "Deduplicate, rank and route qualified opportunities"},
    {"id": "restock-planner", "marketplace": "all", "stage": "handoff", "name": "Restock Planner", "job": "Prepare a conservative purchase quantity and owner-review draft"},
    {"id": "listing-builder", "marketplace": "all", "stage": "handoff", "name": "Listing Builder", "job": "Prepare marketplace-specific listing drafts; never publish"},
    {"id": "sales-monitor", "marketplace": "all", "stage": "learning", "name": "Sales Monitor", "job": "Record actual sell-through, fees, returns and stock outcomes"},
    {"id": "quality-auditor", "marketplace": "all", "stage": "quality", "name": "Quality and Compliance Auditor", "job": "Reject weak evidence, restricted goods and unsafe sourcing"},
]
# Give every additional source channel its own discovery, demand and competition specialists.
AGENTS.extend(
    {"id": f"{channel}-scout-{i}", "marketplace": channel, "stage": "discovery",
     "name": name, "job": job}
    for channel in MARKETPLACES if channel not in {"amazon", "walmart", "ebay"}
    for i, (name, job) in enumerate((
        ("Product Discovery Scout", "Find rising, scarce, clearance and high-demand catalog opportunities"),
        ("Demand / Sell-Through Analyst", "Seek completed sales, purchase velocity, trend and repeat-demand evidence"),
        ("Competition / Price Auditor", "Compare active offers, seller depth, price history and resale spread"),
    ), 1)
)
AGENTS.extend(
    {"id": f"{channel}-premium-scout-{i}", "marketplace": channel, "stage": "high_ticket_discovery",
     "name": name, "job": job}
    for channel in MARKETPLACES if channel not in {"amazon", "walmart", "ebay"}
    for i, (name, job) in enumerate((
        ("Premium Product Scout", "Find high-value professional, commercial and specialist products"),
        ("High-Value Demand Analyst", "Seek completed sales, realized prices and buyer demand"),
        ("Authenticity / Competition Auditor", "Check condition, provenance, warranty and competing supply"),
    ), 1)
)

DDL = """
CREATE TABLE IF NOT EXISTS retail_candidates (
 id INTEGER PRIMARY KEY AUTOINCREMENT, marketplace TEXT NOT NULL, title TEXT NOT NULL,
 category TEXT DEFAULT '', product_url TEXT DEFAULT '', image_url TEXT DEFAULT '',
 sale_price REAL DEFAULT 0, sold_30d INTEGER DEFAULT 0, stockout_days INTEGER DEFAULT 0,
 seller_count INTEGER DEFAULT 0, price_trend_pct REAL DEFAULT 0, scout_hits INTEGER DEFAULT 0,
 scout_signal_types TEXT DEFAULT '[]', scout_last_seen REAL DEFAULT 0, evidence_urls TEXT DEFAULT '[]',
 notes TEXT DEFAULT '', demand_score REAL DEFAULT 0, status TEXT DEFAULT 'new',
 rejection_reason TEXT DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL,
 UNIQUE(marketplace, product_url)
);
CREATE TABLE IF NOT EXISTS retail_suppliers (
 id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER NOT NULL, supplier_name TEXT NOT NULL,
 supplier_url TEXT DEFAULT '', unit_cost REAL DEFAULT 0, shipping_total REAL DEFAULT 0,
 stock_qty INTEGER DEFAULT 0, moq INTEGER DEFAULT 1, lead_days INTEGER DEFAULT 0,
 fulfillment_model TEXT DEFAULT 'unknown',
 verified INTEGER DEFAULT 0, verified_at REAL DEFAULT 0, exact_match INTEGER DEFAULT 0, evidence_url TEXT DEFAULT '',
 notes TEXT DEFAULT '', margin REAL DEFAULT 0, profit_unit REAL DEFAULT 0,
 expected_revenue REAL DEFAULT 0, expected_profit REAL DEFAULT 0, roi REAL DEFAULT 0,
 downside_profit_unit REAL DEFAULT 0, downside_margin REAL DEFAULT 0, break_even_price REAL DEFAULT 0,
 status TEXT DEFAULT 'unverified', created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS retail_handoffs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER NOT NULL, supplier_id INTEGER NOT NULL,
 marketplace TEXT NOT NULL, quantity INTEGER NOT NULL, expected_revenue REAL NOT NULL,
 expected_profit REAL NOT NULL, status TEXT DEFAULT 'owner_review_required',
 listing_draft TEXT DEFAULT '{}', outcome TEXT DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL,
 UNIQUE(candidate_id, supplier_id)
);
CREATE TABLE IF NOT EXISTS retail_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL NOT NULL, finished REAL NOT NULL,
 candidates_seen INTEGER DEFAULT 0, candidates_qualified INTEGER DEFAULT 0,
 suppliers_checked INTEGER DEFAULT 0, handoffs_created INTEGER DEFAULT 0, summary TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_retail_candidate_status ON retail_candidates(status, demand_score);
CREATE INDEX IF NOT EXISTS ix_retail_supplier_candidate ON retail_suppliers(candidate_id, status);
CREATE INDEX IF NOT EXISTS ix_retail_handoff_status ON retail_handoffs(status, created);
CREATE TABLE IF NOT EXISTS retail_learning (
 marketplace TEXT NOT NULL, category TEXT NOT NULL, samples INTEGER DEFAULT 0,
 planned_units INTEGER DEFAULT 0, units_sold INTEGER DEFAULT 0, revenue REAL DEFAULT 0,
 profit REAL DEFAULT 0, returns INTEGER DEFAULT 0, updated REAL, PRIMARY KEY(marketplace, category)
);
"""

def ensure(db):
    with db.lock:
        db.conn.executescript(DDL)
        candidate_columns = {row[1] for row in db.conn.execute("PRAGMA table_info(retail_candidates)").fetchall()}
        for column, declaration in (("scout_hits", "INTEGER DEFAULT 0"),
                                    ("scout_signal_types", "TEXT DEFAULT '[]'"),
                                    ("scout_last_seen", "REAL DEFAULT 0")):
            if column not in candidate_columns:
                db.conn.execute(f"ALTER TABLE retail_candidates ADD COLUMN {column} {declaration}")
        supplier_columns = {row[1] for row in db.conn.execute("PRAGMA table_info(retail_suppliers)").fetchall()}
        if "fulfillment_model" not in supplier_columns:
            db.conn.execute("ALTER TABLE retail_suppliers ADD COLUMN fulfillment_model TEXT DEFAULT 'unknown'")
        for column, declaration in (("verified_at", "REAL DEFAULT 0"), ("downside_profit_unit", "REAL DEFAULT 0"),
                                    ("downside_margin", "REAL DEFAULT 0"), ("break_even_price", "REAL DEFAULT 0"),
                                    ("us_based", "INTEGER DEFAULT 0")):
            if column not in supplier_columns:
                db.conn.execute(f"ALTER TABLE retail_suppliers ADD COLUMN {column} {declaration}")
        db.conn.commit()

def _clean(value, limit=500):
    return str(value or "").strip()[:limit]

def _url(value):
    value = _clean(value, 1000)
    return value if value.startswith(("https://", "http://")) else ""

def _row(row):
    if not row:
        return None
    out = dict(row)
    for key in ("evidence_urls", "listing_draft", "outcome", "scout_signal_types"):
        if key in out:
            try: out[key] = json.loads(out[key] or "[]")
            except (TypeError, ValueError): out[key] = [] if key in ("evidence_urls", "scout_signal_types") else {}
    return out

def _restricted(title, category):
    text = (title + " " + category).lower()
    return next((term for term in RESTRICTED if term in text), "")

def score_candidate(c):
    """Rank discovery leads by demand strength and repeatability, not just scarcity."""
    sold = max(0, int(c.get("sold_30d") or 0))
    oos = max(0, int(c.get("stockout_days") or 0))
    sellers = max(0, int(c.get("seller_count") or 0))
    trend = float(c.get("price_trend_pct") or 0)
    evidence = len({urlparse(x).netloc.lower() for x in c.get("evidence_urls", []) if _url(x)})
    hits = max(0, int(c.get("scout_hits") or 0))
    signal_types = c.get("scout_signal_types") or []
    if isinstance(signal_types, str):
        try: signal_types = json.loads(signal_types)
        except (TypeError, ValueError): signal_types = []
    sales = min(math.log1p(sold) / math.log1p(250), 1.0) * 0.34
    scarcity = min(oos / 30, 1.0) * 0.08
    price_power = min(max(trend, 0), 25) / 25 * 0.08
    competition = (0.10 if 1 <= sellers <= 3 else 0.06 if 4 <= sellers <= 7
                   else 0.02 if sellers > 7 else 0.0)
    proof = min(evidence, 3) / 3 * 0.12
    cross_signal = min(len(set(signal_types)), 4) / 4 * 0.14
    repeat_seen = min(max(hits - 1, 0), 5) / 5 * 0.08
    completeness = (0.04 if sold > 0 else 0.0) + (0.02 if sellers > 0 else 0.0)
    return round(min(1.0, sales + scarcity + price_power + competition + proof +
                     cross_signal + repeat_seen + completeness), 4)

def add_candidate(db, data):
    ensure(db)
    market = _clean(data.get("marketplace"), 20).lower()
    if market not in MARKETPLACES:
        raise ValueError("unknown source channel; use a registered store, marketplace, resale or liquidation venue")
    title = _clean(data.get("title"), 180)
    high_ticket = str(data.get("segment") or "").lower() == "high_ticket" or str(data.get("category") or "").startswith(HIGH_TICKET_PREFIX)
    category = _clean(data.get("category"),100)
    if high_ticket:
        if not data.get("discovery_lead"):
            if float(data.get("sale_price") or 0) < HIGH_TICKET_MIN_PRICE:
                raise ValueError("high-ticket lane requires a verified selling price of at least $500")
            if int(data.get("sold_30d") or 0) < 5:
                raise ValueError("high-ticket lane requires at least 5 verified completed sales in the last 30 days")
            if int(data.get("stockout_days") or 0) < 7:
                raise ValueError("high-ticket lane requires at least 7 verified days of scarcity / stockout")
            independent = {urlparse(x).netloc.lower() for x in (data.get("evidence_urls") or []) if _url(x)}
            if len(independent) < HIGH_TICKET_MIN_EVIDENCE:
                raise ValueError("high-ticket lane requires evidence from at least 3 independent domains")
        category = HIGH_TICKET_PREFIX + category.removeprefix(HIGH_TICKET_PREFIX)
    if len(title) < 3:
        raise ValueError("product title is required")
    bad = _restricted(title, category)
    if bad:
        raise ValueError(f"restricted product category flagged: {bad}")
    product_url = _url(data.get("product_url"))
    if not product_url:
        raise ValueError("a direct marketplace product or listing URL is required")
    host = urlparse(product_url).netloc.lower()
    allowed_hosts = MARKETPLACE_DOMAINS[market]
    if not any(host == domain or host.endswith("." + domain) for domain in allowed_hosts):
        raise ValueError("product URL domain does not match the selected source channel")
    evidence = list(dict.fromkeys(_url(x) for x in (data.get("evidence_urls") or [])[:8]))
    evidence = [x for x in evidence if x]
    now = time.time()
    vals = (market, title, category, product_url,
            _url(data.get("image_url")), max(0,float(data.get("sale_price") or 0)),
            max(0,int(data.get("sold_30d") or 0)), max(0,int(data.get("stockout_days") or 0)),
            max(0,int(data.get("seller_count") or 0)), float(data.get("price_trend_pct") or 0),
            max(1 if data.get("scout_signal_type") else 0, int(data.get("scout_hits") or 0)),
            json.dumps(sorted(set(data.get("scout_signal_types") or []) |
                               ({_clean(data.get("scout_signal_type"), 40)} if data.get("scout_signal_type") else set()))),
            now if data.get("scout_signal_type") else float(data.get("scout_last_seen") or 0),
            json.dumps(evidence), _clean(data.get("notes"),1200), now, now)
    try:
        cid = db.x("""INSERT INTO retail_candidates(marketplace,title,category,product_url,image_url,sale_price,
            sold_30d,stockout_days,seller_count,price_trend_pct,scout_hits,scout_signal_types,scout_last_seen,
            evidence_urls,notes,created,updated)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", vals)
    except Exception as exc:
        if "UNIQUE" in str(exc):
            existing = db.one("SELECT * FROM retail_candidates WHERE marketplace=? AND product_url=?", (market, product_url))
            if existing and data.get("scout_signal_type"):
                try: seen_types = set(json.loads(existing["scout_signal_types"] or "[]"))
                except (TypeError, ValueError): seen_types = set()
                seen_types.add(_clean(data.get("scout_signal_type"), 40))
                db.x("UPDATE retail_candidates SET scout_hits=scout_hits+1,scout_signal_types=?,scout_last_seen=?,updated=? WHERE id=?",
                     (json.dumps(sorted(seen_types)), now, now, existing["id"]))
                return {"ok": True, "duplicate_seen": True,
                        "candidate": _row(db.one("SELECT * FROM retail_candidates WHERE id=?", (existing["id"],)))}
            raise ValueError("this marketplace product URL is already in the pipeline") from exc
        raise
    return {"ok": True, "candidate": _row(db.one("SELECT * FROM retail_candidates WHERE id=?", (cid,)))}

def add_supplier(db, data):
    ensure(db)
    cid = int(data.get("candidate_id") or 0)
    c = db.one("SELECT * FROM retail_candidates WHERE id=?", (cid,))
    if not c:
        raise ValueError("candidate not found")
    name = _clean(data.get("supplier_name"), 160)
    if len(name) < 2:
        raise ValueError("supplier name is required")
    stock = max(0, int(data.get("stock_qty") or 0))
    moq = max(1, int(data.get("moq") or 1))
    verified = bool(data.get("verified"))
    exact = bool(data.get("exact_match"))
    evidence = _url(data.get("evidence_url"))
    fulfillment_model = _clean(data.get("fulfillment_model") or "unknown", 40).lower()
    allowed_fulfillment = {"unknown", "supplier_direct_dropship", "supplier_owned_3pl"}
    if fulfillment_model not in allowed_fulfillment:
        raise ValueError("fulfillment_model must be unknown, supplier_direct_dropship, or supplier_owned_3pl")
    country = _clean(data.get("country") or "", 40).upper()
    if country and country not in ("US", "USA", "UNITED STATES"):
        raise ValueError("US suppliers only: this supplier is based outside the United States")
    us_based = bool(data.get("us_based")) or country in ("US", "USA", "UNITED STATES")
    now = time.time()
    sid = db.x("""INSERT INTO retail_suppliers(candidate_id,supplier_name,supplier_url,unit_cost,shipping_total,
        stock_qty,moq,lead_days,fulfillment_model,verified,verified_at,exact_match,evidence_url,notes,status,created,updated)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (cid,name,_url(data.get("supplier_url")),max(0,float(data.get("unit_cost") or 0)),
         max(0,float(data.get("shipping_total") or 0)),stock,moq,max(0,int(data.get("lead_days") or 0)),
         fulfillment_model,int(verified),now if verified else 0,int(exact),evidence,_clean(data.get("notes"),1000),
         "pending_analysis",now,now))
    db.x("UPDATE retail_suppliers SET us_based=? WHERE id=?", (int(us_based), sid))
    return {"ok": True, "supplier": _row(db.one("SELECT * FROM retail_suppliers WHERE id=?", (sid,)))}

def _capture_rate(db, candidate):
    if str(candidate["category"] or "").startswith(HIGH_TICKET_PREFIX):
        return 0.10
    row = db.one("SELECT planned_units,units_sold FROM retail_learning WHERE marketplace=? AND category=?", (candidate["marketplace"], candidate["category"] or ""))
    if not row or int(row["planned_units"] or 0) <= 0:
        return CAPTURE_RATE
    observed = int(row["units_sold"] or 0) / int(row["planned_units"])
    return max(0.05, min(0.50, (CAPTURE_RATE * 5 + observed * int(row["planned_units"])) / (5 + int(row["planned_units"]))))

def _economics(c, s, capture_rate=CAPTURE_RATE):
    qty = min(int(s["stock_qty"]), max(int(s["moq"]), math.ceil(int(c["sold_30d"]) * capture_rate)))
    high_ticket = str(c["category"] or "").startswith(HIGH_TICKET_PREFIX)
    if high_ticket:
        # The pilot-capital ceiling applies only if the store would own inventory.
        # Supplier-direct / supplier-owned-3PL is the required operating model.
        fulfillment_model = (s["fulfillment_model"] or "unknown").lower()
        qty = min(qty, HIGH_TICKET_MAX_START_UNITS)
        if fulfillment_model not in {"supplier_direct_dropship", "supplier_owned_3pl"} and float(s["unit_cost"] or 0) > 0:
            capital_units = max(0, math.floor((HIGH_TICKET_MAX_PILOT_CAPITAL - float(s["shipping_total"] or 0)) / float(s["unit_cost"])))
            qty = min(qty, capital_units)
        if qty < int(s["moq"]):
            qty = 0
    if qty <= 0: qty = 0
    freight = float(s["shipping_total"]) / qty if qty else 0
    landed = float(s["unit_cost"]) + freight
    # Generic channel-level screening placeholder. Real selling fees depend on the final
    # destination marketplace, category, account and fulfillment program.
    fee_rate = {"amazon": 0.15, "walmart": 0.15, "ebay": 0.135}.get(c["marketplace"], 0.15)
    # Fee rates are conservative placeholders. Actual category/account fees must replace them before buying.
    fulfillment = 0.0
    returns = float(c["sale_price"]) * 0.05
    fee = float(c["sale_price"]) * fee_rate
    sale_price = float(c["sale_price"] or 0)
    profit = sale_price - landed - fee - fulfillment - returns
    margin = profit / sale_price if sale_price else -1
    # Conservative downside case: sale price -10%, inbound freight +20%, and
    # return/refund reserve doubled from 5% to 10%. This is a screening stress,
    # not a substitute for current account-specific fee and fulfillment quotes.
    downside_price = sale_price * 0.90
    downside_landed = float(s["unit_cost"] or 0) + freight * 1.20
    downside_fee = downside_price * fee_rate
    downside_returns = downside_price * 0.10
    downside_profit = downside_price - downside_landed - downside_fee - fulfillment - downside_returns
    downside_margin = downside_profit / downside_price if downside_price else -1
    break_even_price = (landed + fulfillment) / max(0.0001, 1 - fee_rate - 0.05)
    expected_units = min(qty, max(0, int(c["sold_30d"] * capture_rate)))
    if str(c["category"] or "").startswith(HIGH_TICKET_PREFIX):
        qty = min(qty, HIGH_TICKET_MAX_START_UNITS)
        expected_units = min(expected_units, HIGH_TICKET_MAX_START_UNITS)
    revenue = expected_units * float(c["sale_price"])
    expected_profit = expected_units * profit
    roi = profit / landed if landed else -1
    return {"quantity":qty,"landed_unit_cost":round(landed,2),"fee_rate_assumption":fee_rate,
            "profit_unit":round(profit,2),"margin":round(margin,4),"expected_units_30d":expected_units,
            "expected_revenue":round(revenue,2),"expected_profit":round(expected_profit,2),
            "roi":round(roi,4),"break_even_price":round(break_even_price,2),
            "downside_profit_unit":round(downside_profit,2),"downside_margin":round(downside_margin,4),
            "downside_sale_price":round(downside_price,2)}

def _analyse_supplier(db, c, s):
    e = _economics(c,s,_capture_rate(db,c))
    raw_evidence_urls = c["evidence_urls"] or []
    candidate_proof_urls = json.loads(raw_evidence_urls) if isinstance(raw_evidence_urls, str) else list(raw_evidence_urls)
    proof_urls = candidate_proof_urls + ([s["evidence_url"]] if s["evidence_url"] else [])
    proof_count = len({urlparse(x).netloc.lower() for x in proof_urls if _url(x)})
    flags = []
    high_ticket = str(c["category"] or "").startswith(HIGH_TICKET_PREFIX)
    fulfillment_model = (s["fulfillment_model"] or "unknown").lower()
    if fulfillment_model not in {"supplier_direct_dropship", "supplier_owned_3pl"}:
        flags.append("fulfillment must be confirmed as supplier-owned stock shipped direct or held at a supplier-owned/contracted 3PL; user-owned inventory is not allowed")
    if high_ticket:
        if float(c["sale_price"] or 0) < HIGH_TICKET_MIN_PRICE: flags.append("high-ticket price below $500")
        if fulfillment_model not in {"supplier_direct_dropship", "supplier_owned_3pl"} and (
            float(s["unit_cost"] or 0) * int(s["moq"]) + float(s["shipping_total"] or 0) > HIGH_TICKET_MAX_PILOT_CAPITAL
        ):
            flags.append("supplier MOQ exceeds $2,500 pilot-capital cap")
        if e["quantity"] <= 0: flags.append("no fulfillable quantity confirmed for supplier-direct model")
        if int(c["sold_30d"] or 0) < 5: flags.append("high-ticket completed sales below 5 in 30 days")
        if int(c["stockout_days"] or 0) < 7: flags.append("high-ticket scarcity evidence below 7 days")
        if proof_count < HIGH_TICKET_MIN_EVIDENCE: flags.append("high-ticket lane requires 3 independent evidence domains")
    if float(s["unit_cost"] or 0) <= 0: flags.append("supplier unit cost missing")
    if not s["verified"]: flags.append("supplier legitimacy and stock not owner-verified")
    if "us_based" in s.keys() and not s["us_based"]:
        flags.append("supplier not confirmed US-based (US suppliers only: confirm its US business address)")
    verified_at = float(s["verified_at"] or 0) if "verified_at" in s.keys() else 0
    if not verified_at or time.time() - verified_at > 72 * 3600:
        flags.append("supplier stock/legitimacy verification is missing or older than 72 hours; re-verify before qualification")
    if not s["exact_match"]: flags.append("exact product match not confirmed")
    if not s["stock_qty"]: flags.append("no confirmed stock quantity")
    if s["stock_qty"] < s["moq"]: flags.append("stock below MOQ")
    if not s["supplier_url"] or not s["evidence_url"]: flags.append("supplier evidence links incomplete")
    if int(c["sold_30d"]) <= 0: flags.append("no completed-sales volume supplied")
    if proof_count < MIN_EVIDENCE: flags.append("insufficient independent evidence")
    if e["expected_units_30d"] < 1: flags.append("forecast demand below one unit")
    if e["margin"] < (HIGH_TICKET_MIN_MARGIN if high_ticket else MIN_MARGIN):
        flags.append(f"margin below {int((HIGH_TICKET_MIN_MARGIN if high_ticket else MIN_MARGIN)*100)}% screening floor")
    if e["downside_profit_unit"] <= 0:
        flags.append("downside stress case is not profitable after 10% lower sale price, 20% higher inbound freight and doubled return reserve")
    if high_ticket and e["profit_unit"] < HIGH_TICKET_MIN_PROFIT:
        flags.append("high-ticket net profit below $150 per unit")
    if high_ticket and e["roi"] < HIGH_TICKET_MIN_ROI:
        flags.append("high-ticket ROI below 35% screening floor")
    status = "qualified" if not flags else "needs_review"
    db.x("""UPDATE retail_suppliers SET margin=?,profit_unit=?,expected_revenue=?,expected_profit=?,roi=?,
            downside_profit_unit=?,downside_margin=?,break_even_price=?,status=?,updated=? WHERE id=?""",
         (e["margin"],e["profit_unit"],e["expected_revenue"],e["expected_profit"],e["roi"],
          e["downside_profit_unit"],e["downside_margin"],e["break_even_price"],status,time.time(),s["id"]))
    return {"status":status,"flags":flags,**e}

def _listing_draft(c, s, e):
    return {
        "marketplace": c["marketplace"], "title": c["title"][:180],
        "description": "Draft only. Confirm product specifications, condition, brand authorization, shipping promise and marketplace policy before publishing.",
        "source_product_url": c["product_url"], "supplier_url": s["supplier_url"],
        "image_url": c["image_url"], "suggested_price": c["sale_price"],
        "planned_quantity": e["quantity"], "fulfillment_model": s["fulfillment_model"] or "unknown",
        "fulfillment_note": "Supplier must retain inventory ownership and ship directly to the customer, or hold supplier-owned stock at an approved contracted 3PL. Any model requiring the store owner to buy, own, or store inventory is ineligible.",
        "publish_status": "NOT_PUBLISHED"
    }

def _external_walmart_scan(db):
    """Run the existing read-only Walmart Assortment Growth and supplier-gap scanner when configured."""
    from . import connectors, walmart_gaps
    wm = connectors.get("walmart")
    if not (wm and wm.configured()):
        return {"skipped": "Walmart Seller Center API credentials not configured"}
    return walmart_gaps.scan(db, wm=wm, limit=25)

def _external_marketplace_discovery(db):
    """Find search-result leads on all three stores; every result remains unverified."""
    try:
        from hq import browser
    except Exception as exc:
        return {'skipped': 'free web search unavailable: ' + type(exc).__name__}
    # Run the same evidence lenses across the complete registered source universe.
    # Different source types need different language: resale venues emphasize completed sales;
    # retail catalogs emphasize bestsellers, recent purchases, clearance and availability.
    resale_channels = {
        "ebay", "mercari", "poshmark", "depop", "offerup", "facebook_marketplace",
        "craigslist", "stockx", "goat", "reverb", "grailed",
        "direct_liquidation", "bulq",
        
    }
    # Two focused searches per source keep a broad scan practical under polite rate limits.
    discovery_queries = {}
    for market, domains in MARKETPLACE_DOMAINS.items():
        domain = domains[0]
        if market in resale_channels:
            discovery_queries[market] = [
                ("completed_sales", f"site:{domain} sold completed listings recent sales high sell through"),
                ("price_scarcity", f"site:{domain} sold prices rare hard to find limited supply recent resale values"),
            ]
        else:
            discovery_queries[market] = [
                ("demand_velocity", f"site:{domain} best sellers bought in past month popular products trending"),
                ("price_scarcity", f"site:{domain} out of stock unavailable clearance price history discount"),
            ]
    premium_channels = {
        "amazon", "walmart", "ebay", "target", "best_buy", "home_depot", "lowes",
        "costco", "sams_club", "newegg", "bh_photo", "menards", "harbor_freight",
        "tractor_supply", "alibaba", "direct_liquidation",
        "via_trading",
    }
    premium_queries = {
        market: [
            ("premium_demand", f"site:{MARKETPLACE_DOMAINS[market][0]} professional commercial equipment premium best sellers"),
            ("premium_scarcity", f"site:{MARKETPLACE_DOMAINS[market][0]} industrial equipment high value scarce unavailable"),
        ]
        for market in premium_channels
    }
    # Rotate a small batch of sources per run (polite to free search engines; protects Google/Tavily free quotas).
    # Every source is still covered: about 4 runs/day x 8 sources = all ~60 sources every 2 days.
    order = sorted(discovery_queries)
    start = int(db.get_setting("retail_scan_cursor") or 0) % max(1, len(order))
    batch = (order + order)[start:start + SCAN_SOURCES_PER_RUN]
    db.set_setting("retail_scan_cursor", start + SCAN_SOURCES_PER_RUN)
    discovery_queries = {m: discovery_queries[m] for m in batch}
    premium_queries = {m: q for m, q in premium_queries.items() if m in batch}
    added = checked = repeat_sightings = 0
    for market, intents in discovery_queries.items():
      for signal_type, query in intents:
        try:
            results = browser.search(query)[:8]
        except Exception:
            continue
        for item in results:
            url = _url(item.get('url') or item.get('link'))
            title = _clean(item.get('title'), 180)
            host = urlparse(url).netloc.lower() if url else ''
            allowed = MARKETPLACE_DOMAINS[market]
            valid = url and any(host == domain or host.endswith("." + domain) for domain in allowed)
            if not valid or len(title) < 8:
                continue
            checked += 1
            try:
                result = add_candidate(db, {'marketplace': market, 'title': title, 'product_url': url,
                    'evidence_urls': [url], 'scout_signal_type': signal_type,
                    'notes': 'Unverified source-channel discovery lead. Search intent: ' + signal_type +
                    '. Snippet: ' + _clean(item.get('snippet') or item.get('description'), 500) +
                    '. Current price, sales, availability, exact model and authenticity remain unverified. Search query: ' + query})
                if result.get("duplicate_seen"):
                    repeat_sightings += 1
                else:
                    added += 1
            except ValueError:
                pass
    premium_added = 0
    for market, intents in premium_queries.items():
      for signal_type, query in intents:
        try:
            results = browser.search(query)[:5]
        except Exception:
            continue
        for item in results:
            url = _url(item.get('url') or item.get('link'))
            title = _clean(item.get('title'), 180)
            host = urlparse(url).netloc.lower() if url else ''
            allowed = MARKETPLACE_DOMAINS[market]
            valid = url and any(host == domain or host.endswith("." + domain) for domain in allowed)
            if not valid or len(title) < 8:
                continue
            checked += 1
            try:
                result = add_candidate(db, {'marketplace': market, 'title': title, 'category': 'HIGH-TICKET | unverified',
                    'product_url': url, 'evidence_urls': [url], 'discovery_lead': True,
                    'scout_signal_type': signal_type,
                    'notes': 'High-ticket discovery lead only. Search intent: ' + signal_type +
                    '. Price, completed sales, stockout, authenticity and supplier stock are unverified. Search query: ' + query})
                if not result.get("duplicate_seen"):
                    premium_added += 1
            except ValueError:
                pass
    return {'source_channels_scanned': len(discovery_queries),
            'search_results_checked': checked, 'unverified_product_leads_added': added,
            'repeat_sightings_across_search_intents': repeat_sightings,
            'high_ticket_search_leads_added': premium_added}

def _external_supplier_hunt(db):
    """Search wholesale-only supplier leads for each store; never treat search presence as stock proof."""
    try:
        from hq import browser
        from . import connectors, walmart_gaps
    except Exception as exc:
        return {'skipped': 'supplier search unavailable: ' + type(exc).__name__}
    cj = connectors.get('cj_dropshipping')
    cj = cj if cj and cj.configured() else None
    candidates = db.q("SELECT * FROM retail_candidates WHERE status IN ('new','needs_evidence','sourcing') ORDER BY updated DESC LIMIT 3")
    checked = added = 0
    for c in candidates:
        try:
            sources = walmart_gaps.find_sources({'title': c['title'], 'brand': ''}, search=browser.search, cj=cj)
        except Exception:
            sources = []
        if str(c['category'] or '').startswith(HIGH_TICKET_PREFIX):
            query = '"' + c['title'] + '" authorized distributor OR manufacturer dealer OR wholesale inventory'
            try:
                premium_results = browser.search(query)[:8]
            except Exception:
                premium_results = []
            for item in premium_results:
                title = _clean(item.get('title'), 180)
                url = _url(item.get('url') or item.get('link'))
                detail = (title + ' ' + _clean(item.get('snippet') or item.get('description'), 400)).lower()
                if url and any(word in detail for word in ('authorized distributor','manufacturer','wholesale','industrial supply','dealer')):
                    sources.append({'source': urlparse(url).netloc.lower(), 'url': url, 'cost': 0, 'ship': 0})
        for src in sources[:8]:
            checked += 1
            name = _clean(src.get('source') or 'Wholesale search lead', 160)
            source_url = _url(src.get('url'))
            marker = source_url or _clean(src.get('url') or src.get('source') or name, 160)
            if db.one('SELECT id FROM retail_suppliers WHERE candidate_id=? AND supplier_name=? AND notes LIKE ?',
                      (c['id'], name, '%' + marker + '%')):
                continue
            try:
                add_supplier(db, {'candidate_id': c['id'], 'supplier_name': name, 'supplier_url': source_url,
                    'us_based': bool(src.get('us_based')),
                    'unit_cost': src.get('cost') or 0, 'shipping_total': src.get('ship') or 0,
                    'stock_qty': 0, 'moq': 1, 'verified': False, 'exact_match': False,
                    'notes': 'Unverified wholesale search lead. URL/reference: ' + marker +
                        '. Confirm legal supplier identity, exact model, live stock, MOQ, landed shipping and authorization before qualification.'})
                added += 1
            except ValueError:
                pass
    return {'candidates_checked': len(candidates), 'supplier_search_results_checked': checked,
            'unverified_supplier_leads_added': added}

def run_cycle(db, external_scan=False):
    ensure(db)
    started = time.time()
    external = {"walmart_assortment_growth": _external_walmart_scan(db), "marketplace_search": _external_marketplace_discovery(db), "supplier_search": _external_supplier_hunt(db)} if external_scan else {"not_run": True}
    candidates = db.q("SELECT * FROM retail_candidates WHERE status NOT IN ('rejected','closed') ORDER BY created DESC LIMIT 500")
    qualified = suppliers_checked = handoffs = 0
    for c in candidates:
        bad = _restricted(c["title"], c["category"])
        if bad:
            db.x("UPDATE retail_candidates SET status='rejected',rejection_reason=?,updated=? WHERE id=?",(f"restricted: {bad}",time.time(),c["id"]))
            continue
        demand = score_candidate({**c,"evidence_urls":json.loads(c["evidence_urls"] or "[]")})
        db.x("UPDATE retail_candidates SET demand_score=?,updated=? WHERE id=?",(demand,time.time(),c["id"]))
        proof = len({urlparse(x).netloc.lower() for x in json.loads(c["evidence_urls"] or "[]") if _url(x)})
        high_ticket = str(c["category"] or "").startswith(HIGH_TICKET_PREFIX)
        min_proof = HIGH_TICKET_MIN_EVIDENCE if high_ticket else MIN_EVIDENCE
        min_sales = 5 if high_ticket else 1
        min_stockout = 7 if high_ticket else 1
        min_price = HIGH_TICKET_MIN_PRICE if high_ticket else 0
        if c["sold_30d"] < min_sales or c["stockout_days"] < min_stockout or c["sale_price"] < min_price or proof < min_proof or demand < 0.25:
            db.x("UPDATE retail_candidates SET status='needs_evidence',updated=? WHERE id=?",(time.time(),c["id"]))
            continue
        db.x("UPDATE retail_candidates SET status='sourcing',updated=? WHERE id=?",(time.time(),c["id"]))
        suppliers = db.q("SELECT * FROM retail_suppliers WHERE candidate_id=? ORDER BY id",(c["id"],))
        for s in suppliers:
            suppliers_checked += 1
            result = _analyse_supplier(db,c,s)
            if result["status"] != "qualified":
                continue
            qualified += 1
            draft = _listing_draft(c,s,result)
            now = time.time()
            exists = db.one("SELECT id FROM retail_handoffs WHERE candidate_id=? AND supplier_id=?", (c["id"],s["id"]))
            if not exists:
                db.x("""INSERT INTO retail_handoffs(candidate_id,supplier_id,marketplace,quantity,
                    expected_revenue,expected_profit,status,listing_draft,created,updated)
                    VALUES(?,?,?,?,?,?,'owner_review_required',?,?,?)""",
                    (c["id"],s["id"],c["marketplace"],result["quantity"],result["expected_revenue"],
                     result["expected_profit"],json.dumps(draft),now,now))
                handoffs += 1
        state = "ready_for_owner_review" if db.one("SELECT id FROM retail_handoffs WHERE candidate_id=?",(c["id"],)) else "sourcing"
        db.x("UPDATE retail_candidates SET status=?,updated=? WHERE id=?",(state,time.time(),c["id"]))
    summary = {"agents":len(AGENTS),"discovery_bots":9,"sourcing_bots":9,"handoff_agents":5,
               "live_marketplace_connections":int(bool(external_scan and external.get("walmart") and not external["walmart"].get("skipped") and not external["walmart"].get("error"))),"external_supplier_verification":False,
               "spending_enabled":False,"publishing_enabled":False,"external_scans":external}
    rid = db.insert("retail_runs",started=started,finished=time.time(),candidates_seen=len(candidates),
                    candidates_qualified=qualified,suppliers_checked=suppliers_checked,
                    handoffs_created=handoffs,summary=summary)
    db.log("info","retail-loop",f"Retail sourcing cycle #{rid}: {len(candidates)} candidates, {qualified} qualified supplier matches, {handoffs} owner-review handoffs")
    return {"ok":True,"run_id":rid,"candidates_seen":len(candidates),"qualified_supplier_matches":qualified,
            "suppliers_checked":suppliers_checked,"handoffs_created":handoffs,"summary":summary}

def snapshot(db):
    ensure(db)
    counts = {r["status"]:r["n"] for r in db.q("SELECT status,COUNT(*) n FROM retail_candidates GROUP BY status")}
    candidates = [_row(r) for r in db.q("SELECT * FROM retail_candidates ORDER BY demand_score DESC,updated DESC LIMIT 100")]
    suppliers = [_row(r) for r in db.q("SELECT * FROM retail_suppliers ORDER BY updated DESC LIMIT 100")]
    handoffs = [_row(r) for r in db.q("SELECT * FROM retail_handoffs ORDER BY updated DESC LIMIT 100")]
    runs = [_row(r) for r in db.q("SELECT * FROM retail_runs ORDER BY id DESC LIMIT 10")]
    learning = db.q("SELECT *, ROUND(CASE WHEN planned_units>0 THEN CAST(units_sold AS REAL)/planned_units ELSE 0 END,4) sell_through FROM retail_learning ORDER BY profit DESC")
    try:
        from . import connectors, config
        wm = connectors.get("walmart")
        ebay = connectors.get("ebay")
        cj = connectors.get("cj_dropshipping")
        connections = {
            "amazon_product_research": False,
            "walmart_assortment_growth": bool(wm and wm.configured()),
            "ebay_completed_sales_research": False,
            "ebay_seller_api": bool(ebay and ebay.configured()),
            "cj_supplier_api": bool(cj and cj.configured()),
        }
    except Exception:
        connections = {}
    walmart_gaps = db.get_setting("walmart_gaps") or []
    return {"counts":counts,"candidates":candidates,"suppliers":suppliers,"handoffs":handoffs,
            "agents":AGENTS,"runs":runs,"learning":learning,"connections":connections,"walmart_gaps":walmart_gaps[-50:],
            "policy":{"zero_spend":True,"live_buying":False,"publishing":False,
            "marketplace_api_connections":sum(1 for v in connections.values() if v),
            "supplier_stock_requires_owner_evidence":True}}

def decide_handoff(db, data):
    ensure(db)
    hid = int(data.get("handoff_id") or 0)
    action = _clean(data.get("decision"),30)
    if action not in ("approve_for_manual_review","reject"):
        raise ValueError("allowed actions: approve_for_manual_review or reject")
    row = db.one("SELECT * FROM retail_handoffs WHERE id=?",(hid,))
    if not row: raise ValueError("handoff not found")
    if row["status"] not in ("owner_review_required", "approved_for_manual_review"):
        raise ValueError("handoff is no longer awaiting owner review")
    status = "approved_for_manual_review" if action == "approve_for_manual_review" else "rejected"
    db.x("UPDATE retail_handoffs SET status=?,updated=? WHERE id=?",(status,time.time(),hid))
    # This approval only releases a prepared checklist; it never places an order or publishes.
    return {"ok":True,"status":status,"message":"Manual review only. No order or listing was submitted."}

def record_outcome(db, data):
    ensure(db)
    hid = int(data.get("handoff_id") or 0)
    row = db.one("SELECT * FROM retail_handoffs WHERE id=?",(hid,))
    if not row: raise ValueError("handoff not found")
    if row["status"] == "outcome_recorded":
        raise ValueError("actual outcome has already been recorded for this handoff")
    outcome = {"units_sold":max(0,int(data.get("units_sold") or 0)),
               "actual_revenue":max(0,float(data.get("actual_revenue") or 0)),
               "actual_cost":max(0,float(data.get("actual_cost") or 0)),
               "returns":max(0,int(data.get("returns") or 0)),
               "notes":_clean(data.get("notes"),1000),"recorded_at":time.time()}
    outcome["actual_profit"] = round(outcome["actual_revenue"]-outcome["actual_cost"],2)
    db.x("UPDATE retail_handoffs SET outcome=?,status='outcome_recorded',updated=? WHERE id=?",
         (json.dumps(outcome),time.time(),hid))
    candidate = db.one("SELECT c.marketplace,c.category FROM retail_candidates c JOIN retail_handoffs h ON h.candidate_id=c.id WHERE h.id=?", (hid,))
    db.x("INSERT INTO retail_learning(marketplace,category,samples,planned_units,units_sold,revenue,profit,returns,updated) VALUES(?,?,1,?,?,?,?,?,?) ON CONFLICT(marketplace,category) DO UPDATE SET samples=samples+1,planned_units=planned_units+excluded.planned_units,units_sold=units_sold+excluded.units_sold,revenue=revenue+excluded.revenue,profit=profit+excluded.profit,returns=returns+excluded.returns,updated=excluded.updated", (candidate["marketplace"],candidate["category"] or "",int(row["quantity"]),outcome["units_sold"],outcome["actual_revenue"],outcome["actual_profit"],outcome["returns"],time.time()))
    return {"ok":True,"outcome":outcome}

def supplier_search_links(candidate):
    q = quote_plus(candidate.get("title",""))
    return {"google_wholesale":f"https://www.google.com/search?q={q}+wholesale+distributor",
            "thomasnet":f"https://www.thomasnet.com/search.html?what={q}",
            "faire":f"https://www.faire.com/search?q={q}",
            "alibaba":f"https://www.alibaba.com/trade/search?SearchText={q}",
            "cj_catalog_search":f"https://www.google.com/search?q=site%3Acjdropshipping.com+{q}"}
