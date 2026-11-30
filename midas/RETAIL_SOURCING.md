# Retail Sourcing Loop

The MIDAS Retail Ops page is an evidence-first product sourcing workflow for Amazon, Walmart and eBay. It is designed for research and owner-reviewed execution, not autonomous spending.

## Agent organization

- Amazon discovery: Stockout Scout, Demand Analyst, Competition Auditor.
- Walmart discovery: Availability Scout, Demand Analyst, Competition Auditor.
- eBay discovery: Scarcity Scout, Sell-through Analyst, Competition Auditor.
- Each marketplace has a Distributor/Wholesale Hunter, Inventory Verifier and Unit Economics Analyst.
- Shared roles: Opportunity Manager, Restock Planner, Listing Builder, Sales Monitor and Quality/Compliance Auditor.

These are specialist roles coordinated by deterministic Python logic. They are not separate paid LLM sessions.

The High-Ticket / High-Reward division is a separate lane with its own 18 marketplace specialists and tighter gates. See [HIGH_TICKET_SOURCING.md](HIGH_TICKET_SOURCING.md) for thresholds, capital controls and operating details.

## Supplier verification and profitability

See [SUPPLIER_AND_PROFIT_VALIDATION.md](SUPPLIER_AND_PROFIT_VALIDATION.md) for supplier due diligence, the 72-hour verification freshness rule, exact-match evidence requirements, landed-cost calculations and downside checks.

## Better product discovery and ranking

The scouts now search each marketplace through separate demand lenses instead of relying on one generic "out of stock" query:

- Bestseller / customer-favorite signals.
- Recent purchase-velocity language and repeat-sale signals.
- Scarcity and stockout signals.
- Price-strength / price-history signals.
- eBay completed-sale and sell-through signals.
- A separate premium/high-ticket search set for commercial equipment and specialist products.

When the same product URL appears in multiple independent search-intent families, the scout records those repeat sightings and signal types. The discovery score rewards verified sales volume most heavily, then independent evidence, cross-signal consistency, seller competition and pricing strength. Scarcity is deliberately a smaller supporting factor; an unavailable product with no buyers should not outrank a product with proven sell-through.

Search-result sightings remain discovery signals, not proof. The ranking is a prioritization score, not a guaranteed probability of winning or a substitute for completed-sale data, current competition checks and real supplier quotes.

## Operating loop

1. Search-result discovery creates unverified leads. Search snippets are not proof of demand or stockouts.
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

## Data and controls

- Records are stored in the MIDAS SQLite database in the runtime data directory.
- All Retail Ops API routes are behind the dashboard's existing authentication.
- The workflow does not send supplier purchase orders, buy inventory, publish listings, initiate payments or change policy.
- **Approve manual review** only changes the handoff state. It does not execute any external action.
- Actual outcomes can only be entered by the owner. Re-entering an outcome for the same handoff is blocked.

## Current integration limits

- Walmart: reuses the existing Seller Center Assortment Growth API integration when configured. Assortment recommendations are not proof of completed sales or exact stockout duration.
- Amazon: no Product Advertising / catalog research adapter is currently integrated. Search results are unverified leads only.
- eBay: existing seller API credentials are for seller operations; an eBay completed-sale / Marketplace Insights research adapter is not integrated.
- Supplier search results and CJ catalog prices do not prove current inventory, exact match, authorization or final shipping. Owner verification is mandatory.
- Marketplace fee percentages and expected sales capture are estimates. Confirm category/account fees, fulfillment, taxes, returns, shipping and supplier terms before making any purchase decision.

The existing $0 and no-publishing safeguards remain unchanged.
