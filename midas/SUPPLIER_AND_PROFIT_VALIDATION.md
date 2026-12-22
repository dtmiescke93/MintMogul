# Supplier Verification and Profit Validation

This document is the operating standard for the MIDAS retail and high-ticket sourcing lanes. It supplements `RETAIL_SOURCING.md` and `HIGH_TICKET_SOURCING.md`.

## 1. Supplier evidence: qualify the exact offer, not the company name

A supplier is not qualified merely because a search result exists or a website looks professional. For every candidate offer, an owner must check and retain:

- Legal business identity and a working business contact channel.
- Supplier's direct product/quote URL and a separate inventory evidence URL.
- Exact manufacturer, model, SKU/MPN, UPC/EAN or other product identifier. A visually similar item is not an exact match.
- Available quantity, MOQ, stock location, lead time and quote/stock confirmation date.
- Authorization status where the brand or marketplace requires authorized distribution; retain the manufacturer's or distributor's authorization evidence.
- Condition, included accessories, serial/provenance details for used or premium goods.
- Warranty transferability, return window, restocking fees and who pays return freight.
- Shipping method, freight, insurance, handling, taxes/duties and any other landed-cost components.
- Payment terms and any deposit/prepayment requirement. Do not pay from this workflow.

Supplier search results, catalog pages, marketplace listings, AI summaries and supplier claims are leads, not independent proof of stock or authorization. A supplier must never be labelled verified based only on its domain or search rank.

## 2. Freshness rule

Owner confirmation of supplier legitimacy and stock expires after 72 hours for qualification purposes. A stale or missing timestamp blocks qualification and requires a fresh check. A newly entered offer is not evidence that stock was independently checked; the owner must actually confirm the current offer and inventory before marking it verified.

The application stores the owner-verification timestamp and blocks stale supplier records from producing a qualified handoff. Re-enter or refresh the offer after rechecking it. Existing records without a timestamp are treated as unverified until rechecked.

## 3. Exact-match and independent-evidence rules

- The supplier's exact model/identifier must match the demand-side product.
- Keep evidence URLs from independent domains. Multiple pages on the same domain count as one evidence domain.
- Do not count a supplier's product page and its inventory page as two independent sources when both belong to the same domain.
- For standard lane qualification, retain at least two independent evidence domains.
- For high-ticket qualification, retain at least three independent evidence domains plus the stricter sales, scarcity and financial gates.
- Any conflicting model, condition, quantity, warranty or authenticity information sends the offer to manual review.

## 4. Profit calculation: use landed, risk-adjusted economics

The current application calculates screening economics using sale price, supplier unit cost, allocated supplier shipping, marketplace fee assumptions and a returns reserve. These are estimates, not a final quote. Before any real purchase decision, the owner must replace assumptions with the actual marketplace/account fee schedule and the complete cost stack.

Use this per-unit model:

`Net unit profit = realized selling price
 - supplier unit cost
 - inbound freight and insurance per unit
 - marketplace referral / transaction fees
 - fulfillment, pick-pack and outbound shipping
 - payment processing and listing fees
 - expected return, refund, damage and warranty reserve
 - taxes, duties and other variable costs`

`Net margin = net unit profit / realized selling price`

`ROI = net unit profit / landed unit cost`

`Break-even price = total per-unit costs / (1 - percentage-based fees - percentage-based reserves)`

Do not mix gross margin with net margin. Do not count sales tax collected for a marketplace as revenue. Do not assume free shipping, zero fulfillment cost, zero advertising cost or a zero return rate unless the evidence supports it.

## 5. Demand and capital controls

- Base forecasts on completed sales and observed sell-through, not search-result counts, listing views or an "out of stock" snippet.
- Keep the initial demand-capture assumption conservative; use actual outcomes to calibrate it.
- The first handoff is a research proposal only. It is not purchase authorization.
- Keep the high-ticket pilot at no more than three units and no more than $2,500 modeled landed capital. Reject an MOQ that exceeds the cap.
- Show expected profit, per-unit profit, net margin, ROI, break-even price, forecast units, total landed capital and downside scenarios before owner review.
- Stress-test a lower selling price, higher freight, higher returns and slower sell-through. If the opportunity fails a reasonable downside case, label it fragile rather than qualified.

## 6. Automated screening stress test

The calculator now reports a break-even sale price and a per-unit downside estimate. The built-in downside case assumes:

- Selling price is 10% below the observed price.
- Inbound freight is 20% higher.
- The return/refund reserve doubles from 5% to 10% of the downside sale price.
- Marketplace percentage fees remain at the current placeholder rate.

Offers with non-positive downside unit profit are blocked from qualification. The dashboard displays the downside profit next to base-case profit. This stress test does not include a product-specific fulfillment quote, outbound shipping, advertising, warranty exposure or account-specific fee schedule; those remain manual inputs to verify before any purchase.

## 7. Required downside checks before any manual purchase

At minimum, recalculate:
1. Selling price 10% below the observed price.
2. Freight and fulfillment 20% above the current estimate.
3. Return/refund reserve doubled.
4. Sell-through at half the forecast.
5. A delayed supplier shipment and the resulting price/stock risk.

A strong base case does not offset a negative downside case. Flag the exposure explicitly.

## 8. Safety and execution boundaries

- This division is research and owner-review only.
- No supplier contact, purchase order, inventory purchase, payment, marketplace listing publication or policy change is automated by these controls.
- Do not store credentials, payment-card data, private keys or supplier portal passwords in candidate notes.
- Do not recommend counterfeit, restricted or unsafe products.
- Every listing remains a draft until separately reviewed against current marketplace rules and product claims.

## 9. Known limitation

The current fee rates and return reserve in the screening calculator are placeholders. These enhancements add a 72-hour owner-verification freshness gate and a limited downside screening calculation; it does not turn search results into verified supplier inventory, does not independently validate a supplier's legal identity, and does not replace a complete landed-cost quote. Manual evidence review remains mandatory.
