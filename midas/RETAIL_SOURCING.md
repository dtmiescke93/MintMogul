# Retail Sourcing Loop

The MIDAS Retail Ops page is an evidence-first product sourcing workflow covering a broad, extensible source universe: major retailers, marketplaces, resale apps, outlet/refurbishment programs, independent storefronts and non-auction liquidation suppliers. It is designed for research and owner-reviewed execution, not autonomous spending.

## Agent organization

- Every registered source channel receives dedicated product-discovery, demand/sell-through and competition/price scout roles; premium channels also receive high-ticket discovery roles.
- The source registry includes Amazon, Walmart, eBay, Target, Best Buy, Home Depot, Lowe's, Costco, Sam's Club, Macy's, Kohl's, Wayfair, Newegg, B&H Photo, Staples, Office Depot, Menards, Harbor Freight, Tractor Supply, Chewy, AutoZone, Advance Auto Parts, GameStop, IKEA, Nordstrom, Dick's Sporting Goods, Academy Sports, REI, Bass Pro Shops, Cabela's, Petco, Walgreens, CVS, Ulta, Sephora, Etsy, Temu, AliExpress, Alibaba, Mercari, Poshmark, Depop, OfferUp, Facebook Marketplace, Craigslist, TikTok Shop, Whatnot, StockX, GOAT, Reverb, Grailed, Direct Liquidation, BULQ and Via Trading, Shopify storefronts and store-specific outlet/refurbished programs.
- New sources are added through the central registry rather than hard-coded into the scoring engine.
- Shared roles: Opportunity Manager, Restock Planner, Listing Builder, Sales Monitor and Quality/Compliance Auditor.

These are specialist roles coordinated by deterministic Python logic. They are not separate paid LLM sessions.

The High-Ticket / High-Reward division is a separate lane with dedicated specialists across the registered source channels and tighter gates. See [HIGH_TICKET_SOURCING.md](HIGH_TICKET_SOURCING.md) for thresholds, capital controls and operating details.

## Better product discovery and ranking

The scouts search each registered source through demand lenses appropriate to the source type rather than relying on one generic "out of stock" query:

- Bestseller / customer-favorite signals.
- Recent purchase-velocity and repeat-sale signals.
- Scarcity and stockout signals.
- Price-strength / price-history signals.
- Completed-sale and sell-through signals for resale venues; bulk liquidation suppliers are screened separately.
- Clearance, open-box, refurbished and outlet-program signals.
- A separate premium/high-ticket search set for commercial equipment and specialist products across relevant channels.

When the same product URL appears in multiple independent search-intent families, the scout records those repeat sightings and signal types. The discovery score weights observed sales most heavily, then independent evidence, cross-signal consistency, seller competition and pricing strength. Scarcity is deliberately a smaller supporting factor; an unavailable product with no buyers should not outrank a product with proven sell-through.

Search-result sightings remain discovery signals, not proof. The ranking is a prioritization score, not a guaranteed probability of winning or a substitute for completed-sale data, current competition checks and real supplier quotes.

## Supplier verification and profitability

See [SUPPLIER_AND_PROFIT_VALIDATION.md](SUPPLIER_AND_PROFIT_VALIDATION.md) for supplier due diligence, the 72-hour verification freshness rule, exact-match evidence requirements, landed-cost calculations and downside checks.

## Operating loop

1. Search-result discovery runs across the registered source universe using two focused searches per channel, plus a separate high-ticket pass for relevant channels. Search-result leads remain unverified; snippets are not proof of demand, completed sales or stockouts.
2. Walmart Seller Center Assortment Growth is queried when Walmart Seller Center API credentials are configured.
3. Wholesale supplier search filters out retail arbitrage sources. CJ catalog search is used by the existing Walmart supplier scanner when configured.
4. A candidate is not eligible for sourcing qualification until it has owner-supplied completed sales in the last 30 days, a positive stockout duration, and at least two evidence URLs on independent domains.
5. A supplier is not qualified until the owner confirms supplier legitimacy, exact product/model match, available quantity, MOQ, supplier listing URL and inventory evidence URL.
6. The calculator uses screening fee assumptions (Amazon 15%, Walmart 15%, eBay 13.5%), a 5% return reserve and a 20% initial capture assumption. These are not live category or account fee quotes.
7. Qualified offers create a restock quantity proposal and an unpublished listing draft.
8. Actual units sold, revenue, costs and returns are stored separately from estimates. Observed sell-through adjusts the next forecast capture rate by marketplace/category.

## Scheduling

- Existing candidates and supplier offers are re-evaluated every 10 MIDAS engine cycles.
- External search discovery, supplier search and the read-only Walmart assortment scan run every 60 MIDAS engine cycles.
- The Retail Ops page's **Run full sourcing loop** action triggers an immediate external scan and analysis.
- The MIDAS engine must be running for scheduled work. A browser tab alone does not run Python workers.

## Auction exclusion

Auction marketplaces, auction sourcing, bidding, and auction listing formats are intentionally excluded. eBay research is limited to fixed-price listings and permitted sold/completed-sale evidence. Do not add Whatnot or auction-based liquidation sources.

## Data and controls

- Records are stored in the MIDAS SQLite database in the runtime data directory.
- All Retail Ops API routes are behind the dashboard's existing authentication.
- The workflow does not send supplier purchase orders, buy inventory, publish listings, initiate payments or change policy.
- **Approve manual review** only changes the handoff state. It does not execute any external action.
- Actual outcomes can only be entered by the owner. Re-entering an outcome for the same handoff is blocked.

## Current integration limits

- Walmart: reuses the existing Seller Center Assortment Growth API integration when configured. Assortment recommendations are not proof of completed sales or exact stockout duration.
- Direct catalog / sales APIs are not connected for most stores and programs. Search discovery is broad web-index research, not a live authenticated catalog feed.
- eBay and other resale venues: seller-operation credentials do not automatically provide completed-sale research. A source-specific completed-sale adapter must be integrated where officially available.
- Supplier search results and CJ catalog prices do not prove current inventory, exact match, authorization or final shipping. Owner verification is mandatory.
- The 15% fallback fee is a generic screening placeholder for channels without an exact fee model. It is not a verified fee for the source or eventual selling destination. Confirm destination marketplace/category/account fees, fulfillment, taxes, returns, shipping and supplier terms before any purchase decision.

The existing $0 and no-publishing safeguards remain unchanged.
