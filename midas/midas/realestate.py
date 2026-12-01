"""Real estate wholesaling, run by two teams of AI agents (they are software agents, never presented as licensed
real estate agents to anyone).

SOURCING TEAM (never stops: always finding the next house, seller and buyer)
  MarketScout     picks markets from data (price spread, days on market, investor activity) in states where the
                  owner may legally wholesale. No favorite city: every legal market is scored the same way.
  ListBuilder     public-record leads: tax-delinquent, probate, code violations, vacant, pre-foreclosure notices,
                  expired / FSBO listings. Property facts only.
  SellerFinder    owner name + mailing address from public records only (no paid skip tracing unless funded).
  BuyerScout      buyers of every kind: companies in recorded sales, landlords, investor groups, end buyers who
                  join the list. Every buyer sees every deal (no filtering by type or place).

DEAL DESK (works every live deal end to end)
  Underwriter     comps -> ARV, repair estimate, max offer (70% rule and a margin check), confidence.
  Acquisitions    the offer letter + purchase agreement with the state's wholesaler disclosure.
  Compliance      state law (license / registration / disclosure / cancel windows), federal telemarketing rules
                  (no robocalls or auto-texts, Do Not Call scrub), Fair Housing (never any protected trait).
  Dispositions    assignment notice + deal sheet to matched cash buyers (state disclosure included).
  Closer          title company, earnest money, deadlines, cancel windows; books the assignment fee.
  BiasAuditor     independent second look at every deal: numbers vs. comps, fair price to the seller, every exit
                  (assign, double close, refer to a licensed agent, pass), and no protected-trait reasoning anywhere.
                  A deal the auditor flags does not reach the owner as "go".

The owner approves every offer, signs every contract, and sends (or approves) every letter. MIDAS never auto-calls
or auto-texts sellers.
"""
import json
import re
import time

HOME_STATE = "WI"          # where the owner lives (used for nothing but the default rules check)

# Wholesaling rules by state (sources: state statutes + 2026 guides; re-checked by the daily scan, owner can override
# with setting re_state_rules). license = needs a real estate license (or a licensed partner); registration = state
# registration first; disclosure = legal for unlicensed wholesalers with written disclosure; general = no
# wholesaling-specific statute (general license law still applies: buy with intent to close, market the contract).
STATE_RULES = {
    "WI": ("disclosure", "Wis. Stat. 710.13: tell the seller in writing, no later than signing, that you are a real "
                         "property wholesaler; tell the assignee in writing that you are conveying your interest in the "
                         "purchase agreement, not title. Late notice lets either side cancel before closing. Rights "
                         "can't be waived. Market the contract, not the house. Wis. Stat. 452.01(2)(b): five or more "
                         "sales/exchanges of real estate interests in a year is a pattern that needs a broker license, "
                         "so unlicensed assignments are capped at 4 a year."),
    "PA": ("license", "real estate license required to wholesale; contract must say it is a wholesale deal"),
    "IL": ("license", "broker license once you do 2+ assignable-contract deals in 12 months"),
    "OK": ("license", "license to publicly market a contract; disclosure, 2-day cancel, escrowed deposit"),
    "KY": ("license", "publicly advertising an equitable interest counts as brokerage"),
    "IA": ("license", "licensed or broker-represented, plus disclosure before signing"),
    "VA": ("license", "license after more than one deal a year"),
    "NE": ("license", "license can be required"),
    "SC": ("license", "license can be required; licensed brokerages barred from wholesaling"),
    "NC": ("license", "broker-license requirement for wholesaling activity"),
    "DE": ("license", "license from about Feb 2027"),
    "OR": ("registration", "register with the Real Estate Agency; disclosure to seller, buyer and in ads; 3-business-day cancel"),
    "CT": ("registration", "register with Consumer Protection ($285); disclosure before signing; 3-day cancel; 90-day max close"),
    "OH": ("disclosure", "separate signed bold disclosure before the contract (1-4 units) or the seller can cancel"),
    "MO": ("disclosure", "separate signed disclosure at least 14 days before the contract"),
    "MD": ("disclosure", "disclose the assignment and fee in writing"),
    "TN": ("disclosure", "written disclosure required"), "ND": ("disclosure", "disclosure on all property types"),
    "IN": ("disclosure", "written disclosure; non-disclosure is a deceptive act"), "TX": ("disclosure", "disclosure on the contract"),
    "AZ": ("disclosure", "disclosure + advertising rules"), "LA": ("disclosure", "disclosure + cancellation rights"),
    "NY": ("restricted", "heavily enforced: no public marketing of the property"),
}
STATUTE = {"WI": "Wis. Stat. 710.13"}   # verified citations only

# Unlicensed assignment-only deals allowed per 12 months (pattern / count rules). Licensed = no cap.
YEARLY_CAP = {"WI": 4, "IL": 1, "VA": 1}

ALL_STATES = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH "
              "OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC").split()

# Every property type: how it's valued, who buys it, how low an offer can go before the auditor calls it unfair.
PROPERTY_TYPES = {
    "single_family": {"method": "arv_70", "buyers": "rehabbers, landlords", "floor": .45,
                      "words": ("single family", "house", "residential", "ranch", "bungalow", "duplex", "1-4")},
    "small_multifamily": {"method": "arv_70", "buyers": "landlords, BRRRR investors", "floor": .45,
                          "words": ("duplex", "triplex", "fourplex", "two-family", "three-family")},
    "multifamily": {"method": "income", "buyers": "apartment investors, syndicators", "floor": .5,
                    "words": ("apartment", "multifamily", "multi-family", "units", "complex")},
    "commercial": {"method": "income", "buyers": "commercial investors, owner-users", "floor": .5,
                   "words": ("commercial", "retail", "office", "storefront", "strip", "restaurant", "warehouse",
                             "industrial", "mixed use", "mixed-use", "hotel", "motel", "self storage")},
    "land": {"method": "land_ppa", "buyers": "builders, land flippers, neighbors, farmers", "floor": .2,
             "words": ("vacant land", "vacant lot", "lot", "acre", "acreage", "parcel", "land", "farmland", "timber")},
    "mobile_home": {"method": "arv_70", "buyers": "park owners, landlords", "floor": .4,
                    "words": ("mobile home", "manufactured home", "trailer")},
}


def property_type(prop):
    t = json.dumps(prop).lower()
    m = re.search(r"\b(\d+)[- ]?(?:unit|units|family|plex)\b", t)
    if m:
        n = int(m.group(1))
        if n >= 5:
            return "multifamily"
        if n >= 2:
            return "small_multifamily"
    for k in ("small_multifamily", "mobile_home", "multifamily", "commercial", "land", "single_family"):
        if any(w in t for w in PROPERTY_TYPES[k]["words"]):
            return k
    return "single_family"


LEAD_TYPES = ("tax delinquent", "probate", "code violation", "vacant", "pre-foreclosure notice", "expired listing",
              "for sale by owner", "inherited", "tired landlord", "vacant lots", "commercial code violation", "vacant commercial building", "apartment code violations")

# Fair Housing: these never appear in targeting, scoring, wording or pricing.
PROTECTED = ("race", "color", "religion", "national origin", "sex", "gender", "familial status", "children", "disability",
             "handicap", "ethnic", "immigrant", "church", "mosque", "synagogue", "neighborhood demographics")


def rules(db, state):
    over = db.get_setting("re_state_rules") or {}
    kind, note = over.get(state) or STATE_RULES.get(state, ("general", "no wholesaling-specific statute found; "
                                                             "general license law applies"))
    licensed = state in set(db.get_setting("re_licensed_states") or [])          # owner (or partner) licensed
    registered = state in set(db.get_setting("re_registered_states") or [])
    allowed = kind in ("disclosure", "general") or (kind == "license" and licensed) or \
        (kind == "registration" and (registered or licensed)) or (kind == "restricted" and licensed)
    cap = YEARLY_CAP.get(state)
    done = len([d for d in (db.get_setting("re_pipeline") or []) if d.get("state") == state and
                d.get("stage") in ("under_contract", "agreement_out", "closed") and
                float(d.get("ts") or 0) > time.time() - 365 * 86400])
    if cap is not None and not licensed and done >= cap:
        return {"state": state, "kind": kind, "note": note, "allowed": False, "deals_12mo": done,
                "fix": f"{done} deals in 12 months: more needs a license (or a licensed partner) in {state}"}
    return {"state": state, "kind": kind, "note": note, "allowed": allowed,
            "fix": None if allowed else ("get licensed or partner with a licensed agent" if kind in ("license", "restricted")
                                         else "register with the state first")}


NO_AUCTION = ("auction", "sheriff", "tax sale", "tax deed", "tax forfeit", "bank-owned", "reo", "hud home", "homepath",
              "homesteps", "land bank", "surplus", "trustee sale", "bid")


def wholesalable(prop):
    """Only houses whose owner can sign a purchase agreement: never auctions, bidding or bank/government-owned homes."""
    t = f"{prop.get('type', '')} {prop.get('site', '')} {prop.get('facts', '')}".lower()
    return not any(re.search(rf"\b{re.escape(w)}\b", t) for w in NO_AUCTION)


def legal_states(db):
    return [s for s in ALL_STATES if rules(db, s)["allowed"]]


def fair_housing_ok(text):
    t = (text or "").lower()
    return not any(re.search(rf"\b{re.escape(w)}\b", t) for w in PROTECTED)


def _ask(prompt, default):
    try:
        from . import llm
        return llm.ask_json(prompt, default=default)
    except Exception:
        return default


def _search(q, n=8):
    try:
        from hq import browser
        return browser.search(q, n)
    except Exception:
        return []


_REDFIN = {}


def _pipe(db):
    return db.get_setting("re_pipeline") or []


def _save(db, p):
    db.set_setting("re_pipeline", p[-500:])


# ------------------------------------------------------------------------------------------- sourcing team
class MarketScout:
    """Every legal state, equally. Each run scores the next batch of states (rotating, so all ~50 get covered every
    few days); scores are kept per state and the best markets anywhere win. Home state gets no head start."""
    BATCH = 12

    def run(self, db, n=3):
        states = legal_states(db)
        try:                                           # real numbers first: Redfin metro tracker, one formula for all
            from . import re_sources
            rows = re_sources.redfin_markets(cache=_REDFIN)
            board = []
            for m in rows:
                st = (m.get("state") or "").upper()
                if st in states and m.get("region"):
                    board.append({"state": st, "city": m["region"].split(",")[0].replace(" metro area", ""),
                                  "score": re_sources.score_market(m), "why": "Redfin: DOM %s, price drops %s, sold %s" % (
                                      m.get("days_on_market"), m.get("price_drops"), m.get("homes_sold")), "ts": time.time()})
            if board:
                ranked = sorted(board, key=lambda m: -m["score"])
                db.set_setting("re_markets", ranked[:60])
                cur = int(db.get_setting("re_scout_cursor") or 0)        # rotate among the top markets so all get worked
                db.set_setting("re_scout_cursor", cur + n)
                top = ranked[:30]
                return [top[(cur + i) % len(top)] for i in range(min(n, len(top)))]
        except Exception:
            pass
        cur = int(db.get_setting("re_scout_cursor") or 0) % max(len(states), 1)
        batch = (states[cur:] + states[:cur])[:self.BATCH]
        db.set_setting("re_scout_cursor", cur + len(batch))
        res = []
        for st in batch:
            hits = _search(f"{st} cities median home price days on market investor demand 2026", 5)
            res.append({"state": st, "evidence": [h.get("snippet", "")[:200] for h in hits[:3]]})
        pick = _ask("Score these markets for wholesaling with the SAME criteria for each (price spread between distressed "
                    "and retail, days on market, investor/cash-buyer activity, inventory). Never use demographics or "
                    "any protected trait. Return {\"markets\": [{\"state\": \"XX\", \"city\": \"...\", \"score\": 0-1, "
                    "\"why\": \"...\"}]} best first.\n" + json.dumps(res)[:6000], {"markets": []})
        board = {f"{m['state']}|{m.get('city')}": m for m in (db.get_setting("re_markets") or [])
                 if m.get("state") in states}                               # drop states no longer legal
        for m in pick.get("markets", []):
            if m.get("state") in states and m.get("city") and fair_housing_ok(m.get("why", "")):
                board[f"{m['state']}|{m['city']}"] = dict(m, ts=time.time())
        ranked = sorted(board.values(), key=lambda m: -float(m.get("score") or 0))
        db.set_setting("re_markets", ranked[:60])
        return ranked[:n]


class ListBuilder:
    def run(self, db, market, per_type=3):
        try:                                            # open data first (Socrata + county ArcGIS), facts only
            from . import re_sources
            got = [p for p in re_sources.leads(market) if fair_housing_ok(json.dumps(p))]
            if got:
                return got
        except Exception:
            pass
        leads = []
        for lt in LEAD_TYPES:
            for h in _search(f"{market['city']} {market['state']} {lt} property list public record", per_type):
                txt = f"{h.get('title', '')} {h.get('snippet', '')}"
                if fair_housing_ok(txt):
                    leads.append({"type": lt, "source": h.get("url", ""), "text": txt[:300]})
        got = _ask("From these public-record search results, extract real properties (address if shown) with the lead "
                   "type and source. Property facts only, never anything about the people's traits. Return "
                   "{\"properties\": [{\"address\": \"...\", \"city\": \"...\", \"state\": \"XX\", \"type\": \"...\", "
                   "\"source\": \"url\", \"facts\": \"...\"}]}.\n" + json.dumps(leads)[:7000], {"properties": []})
        return [p for p in got.get("properties", []) if p.get("address") and fair_housing_ok(json.dumps(p))]


class SellerFinder:
    def run(self, db, prop):
        try:
            from . import re_sources
            o = re_sources.owner_of_record(prop)
            if o.get("owner"):
                return o
        except Exception:
            pass
        hits = _search(f"\"{prop['address']}\" {prop.get('city', '')} {prop.get('state', '')} owner property record assessor", 5)
        got = _ask("From these public property records, give the owner of record and their mailing address only if the "
                   "records show it (else null). Return {\"owner\": ..., \"mailing_address\": ..., \"source\": ...}.\n"
                   + json.dumps(hits)[:4000], {"owner": None})
        return {k: got.get(k) for k in ("owner", "mailing_address", "source")}


class BuyerScout:
    def run(self, db, market):
        try:                                            # companies that bought here recently, from recorded sales
            from . import re_sources
            found = re_sources.cash_buyers(market)
        except Exception:
            found = []
        if found:
            book = db.get_setting("re_buyers") or []
            names = {b["name"] for b in book}
            book += [dict(b, contact="mailing address on the deed record", buys="recent purchases", ts=time.time())
                     for b in found if b["name"] not in names]
            db.set_setting("re_buyers", book[-5000:])
            return len(book)
        hits = _search(f"{market['city']} {market['state']} cash buyers investors LLC recent purchases REIA real estate investors", 8)
        got = _ask("List real cash buyers / investor groups from these results (company or group name, how to reach them "
                   "publicly, what they buy). Return {\"buyers\": [{\"name\": ..., \"contact\": ..., \"buys\": ..., "
                   "\"source\": ...}]}.\n" + json.dumps(hits)[:5000], {"buyers": []})
        book = db.get_setting("re_buyers") or []
        names = {b["name"] for b in book}
        for b in got.get("buyers", []):  # anyone buying, any kind of property
            if b.get("name") and b["name"] not in names:
                book.append(dict(b, market=f"{market['city']}, {market['state']}", ts=time.time()))
        db.set_setting("re_buyers", book[-5000:])
        return len(book)


def source(db, markets=1, max_new=10):
    """Sourcing team cycle: always adding the next houses, sellers and buyers to the pipeline."""
    p = _pipe(db)
    seen = {x["address"].lower() for x in p}
    added = 0
    from . import re_hunt, re_desk
    for m in MarketScout().run(db, markets):
        BuyerScout().run(db, m)
        from . import re_sites
        for step in (lambda: re_hunt.more_buyers(db, m), lambda: re_hunt.title_companies(db, m),
                     lambda: re_sites.buyer_groups(db, m),
                     lambda: re_hunt.records_requests(db, m, re_desk._cfg(db))):
            try:
                step()
            except Exception as e:
                db.log("warn", "real_estate", f"sourcing step failed: {e}")
        try:
            extra = re_hunt.stale_listings(m) + re_sites.discover(db, m)   # every listing/REO/auction/tax-sale site
        except Exception:
            extra = []
        for prop in ListBuilder().run(db, m) + extra:
            if added >= max_new or prop["address"].lower() in seen:
                continue
            st = (prop.get("state") or m["state"]).upper()
            if not rules(db, st)["allowed"] or not wholesalable(prop):
                continue
            seen.add(prop["address"].lower())
            p.append({"id": f"re{int(time.time())}{added}", **{k: v for k, v in prop.items() if k not in ("owner", "mailing_address")},
                      "state": st, "ptype": property_type(prop), "seller": SellerFinder().run(db, prop),
                      "stage": "lead", "ts": time.time()})
            added += 1
    _save(db, p)
    return {"new_leads": added, "pipeline": len(p)}


# ------------------------------------------------------------------------------------------------ deal desk
class Underwriter:
    def run(self, db, deal):
        try:
            from . import re_sources
            val = re_sources.valuation(deal, {"city": deal.get("city"), "state": deal["state"]}, cache=_REDFIN)
        except Exception:
            val = {}
        deal["valuation"] = val
        comps = val.get("comps") or _search(f"\"{deal['address']}\" OR {deal.get('city', '')} {deal['state']} recently sold homes comparable", 8)
        kind = deal.get("ptype") or property_type(deal)
        how = {"arv_70": "after-repair value (ARV) from sold comps, repair estimate, max allowable offer = 70% of ARV "
                         "minus repairs minus our fee",
               "income": "market rent per unit/sq ft, vacancy, expenses -> NOI; market cap rate from comps; value = "
                         "NOI / cap rate; max offer = 80% of value minus repairs minus our fee (put value in 'arv')",
               "land_ppa": "price per acre from sold land comps (same zoning, road access, utilities); market value "
                           "(put it in 'arv'); max offer 25-50% of value depending on demand; repairs 0"}[PROPERTY_TYPES[kind]["method"]]
        u = _ask(f"Underwrite this {kind.replace('_', ' ')} property from the comps: {how}. Also a fair offer range "
                 "for the seller and confidence 0-1. Use property facts and comps only. Return {\"arv\": n, \"repairs\": "
                 "n, \"fee\": n, \"mao\": n, \"offer_low\": n, \"offer_high\": n, \"confidence\": n, \"comps\": [..], "
                 "\"notes\": \"...\"}. Compare against: this property's own past sales, the nearby sold comps, the "
                 "assessed values of the properties around it, and where the local market is now.\n"
                 + json.dumps({"deal": deal, "comps": comps})[:8000], {})
        u["ptype"] = kind
        med, n = val.get("comps_median"), val.get("comps_n") or 0
        if u.get("arv") and med and n >= 3 and not (0.6 * med <= float(u["arv"]) <= 1.6 * med) and kind != "land":
            u["notes"] = (u.get("notes") or "") + f" | ARV {u['arv']} far from comps median {med}: capped"
            u["arv"] = round(min(max(float(u["arv"]), 0.6 * med), 1.6 * med), 0)
            u["confidence"] = min(float(u.get("confidence") or .5), .5)
        if u.get("arv"):
            cap = {"arv_70": .7, "income": .8, "land_ppa": .5}[PROPERTY_TYPES[kind]["method"]]
            u["mao"] = round(min(float(u.get("mao") or 1e12), cap * float(u["arv"]) - float(u.get("repairs") or 0)
                                 - float(u.get("fee") or 10000)), 0)
        return u


class BiasAuditor:
    """Independent second opinion. It doesn't see the Underwriter's reasoning first: it re-derives, then compares."""

    def run(self, db, deal, u):
        flags = []
        if not fair_housing_ok(json.dumps(deal) + json.dumps(u)):
            flags.append("fair housing: a protected trait appears in the deal file")
        val = deal.get("valuation") or {}
        n_comps = max(len(u.get("comps") or []), val.get("comps_n") or 0)
        if not u.get("arv") or float(u.get("confidence") or 0) < 0.5 or n_comps < 3:
            flags.append("thin evidence: under 3 comps or low confidence")
        last = (val.get("history") or [{}])[0].get("price")
        av = (val.get("area_values") or {}).get("median")
        if u.get("arv") and last and float(u["arv"]) < 0.6 * float(last):
            flags.append(f"value {u['arv']} is far below this property's own last sale ({last}): explain or re-check")
        if u.get("offer_high") and av and float(u["offer_high"]) > 1.5 * float(av) and (u.get("ptype") or "") != "commercial":
            flags.append(f"offer above the area's typical assessed value ({av}): check we aren't overpaying")
        own = _ask("Independently estimate ARV and repairs for this property from its past sales, the nearby sold comps, the "
                   "area's assessed values and the current market (data below), and list "
                   "every exit (assign, double close, refer to a licensed agent for a listing, novation, pass) with which "
                   "is best for the SELLER and which for us. Return {\"arv\": n, \"repairs\": n, \"best_for_seller\": ..., "
                   "\"exits\": [..]}.\n" + json.dumps(deal)[:6000], {})
        if own.get("arv") and u.get("arv") and abs(float(own["arv"]) - float(u["arv"])) / float(u["arv"]) > 0.2:
            flags.append(f"ARV disagreement: underwriter {u['arv']} vs auditor {own['arv']}")
        floor = PROPERTY_TYPES.get(u.get("ptype") or property_type(deal), PROPERTY_TYPES["single_family"])["floor"]
        if u.get("offer_high") and u.get("arv") and float(u["offer_high"]) < floor * float(u["arv"]):
            flags.append(f"offer looks unfair (<{int(floor * 100)}% of value for this property type): seller may do "
                         "better listing with an agent; say so")
        return {"ok": not flags, "flags": flags, "second_opinion": own}


class Acquisitions:
    def run(self, db, deal, u):
        r = rules(db, deal["state"])
        disclosure = (f"WHOLESALER DISCLOSURE ({deal['state']}): The buyer named in this agreement is a real property "
                      "wholesaler. The buyer does not intend to take title: the buyer intends to assign this purchase "
                      "agreement to another buyer (the assignee), who will close and pay the purchase price, and the "
                      "buyer will be paid an assignment fee by the assignee. If no assignee is found during the "
                      "inspection period, the buyer may cancel and the earnest money is returned. You may wish to "
                      "talk with a licensed real estate agent before signing."
                      + (f" This notice is given under {STATUTE[deal['state']]}." if deal["state"] in STATUTE else ""))
        letter = (f"Hello {deal.get('seller', {}).get('owner') or 'Property Owner'},\n\nI'd like to make an offer on "
                  f"{deal['address']}, as-is, with a cash buyer from my network closing on your timeline. Based on recent sales nearby I could offer "
                  f"between ${u.get('offer_low', 0):,.0f} and ${u.get('offer_high', 0):,.0f}. There is no obligation, and "
                  "you're welcome to compare this with listing through a real estate agent.\n\n" + disclosure +
                  "\n\nReply STOP and I won't contact you again.")
        return {"letter": letter, "disclosure": disclosure, "contract": "purchase agreement (state form) with assignment "
                "clause + the disclosure above, given before or at signing"}


class Compliance:
    def run(self, db, deal, offer):
        r = rules(db, deal["state"])
        issues = [] if r["allowed"] else [f"{deal['state']}: {r['fix']}"]
        kind = deal.get("ptype") or property_type(deal)
        if kind == "mobile_home":
            issues_note = "mobile home: if titled as a vehicle (not on owned land), it's a title transfer, and some states need a dealer license"
            offer.setdefault("notes", []).append(issues_note)
        if not fair_housing_ok(offer["letter"]):
            issues.append("fair housing wording")
        if "STOP" not in offer["letter"]:
            issues.append("opt-out line missing")
        return {"ok": not issues, "issues": issues, "rules": r,
                "outreach": "hands-off by default: email only (agents, opted-in sellers); no calls, no paper mail; never "
                            "robocalls or automated texts without written consent"}


def add_buyer(db, name, contact, note="", source="owner"):
    """Anyone who wants to buy (investor, landlord, first-time buyer, out-of-state, company or person) joins the list."""
    book = db.get_setting("re_buyers") or []
    if name and not any(b["name"].lower() == name.lower() for b in book):
        book.append({"name": name, "contact": contact, "buys": note or "any property", "source": source, "ts": time.time()})
        db.set_setting("re_buyers", book[-5000:])
    return len(book)


class Dispositions:
    def run(self, db, deal, u):
        kind = deal.get("ptype") or property_type(deal)
        buyers = db.get_setting("re_buyers") or []       # every buyer gets every deal: any type, any state, no ranking
        notice = ("ASSIGNOR DISCLOSURE: The assignor is a real property wholesaler holding an equitable interest as buyer "
                  "and is conveying the assignor's interest in the purchase agreement, not title.")
        sheet = (f"{deal['address']} | ARV ~${u.get('arv', 0):,.0f} | repairs ~${u.get('repairs', 0):,.0f} | "
                 f"contract assignment available. " + notice)
        return {"buyers": [b["name"] for b in buyers], "deal_sheet": f"[{kind.replace('_', ' ')}] " + sheet, "notice": notice}


def work(db, max_deals=20):
    """Deal desk cycle: every lead moves one stage; anything that needs a human stops at the owner's yes."""
    p = _pipe(db)
    from .board import Board
    b = Board(db)
    moved = 0
    for d in p:
        if moved >= max_deals:
            break
        if d["stage"] == "lead":
            u = Underwriter().run(db, d)
            a = BiasAuditor().run(db, d, u)
            d.update(underwriting=u, audit=a, stage="underwritten" if a["ok"] else "flagged")
            moved += 1
        elif d["stage"] == "underwritten":
            offer = Acquisitions().run(db, d, d["underwriting"])
            c = Compliance().run(db, d, offer)
            d.update(offer=offer, compliance=c, stage="offer_needs_yes" if c["ok"] else "blocked")
            if c["ok"]:
                from . import re_desk, re_hunt
                cfg = re_desk._cfg(db)
                if d.get("listed"):                                  # on the market: offer goes to the listing agent
                    item = re_hunt.agent_offer(db, d, cfg)
                elif re_desk.hands_off(db) and "@" not in str(d.get("owner_email") or d.get("mailing_address") or ""):
                    d["stage"], d["why_parked"] = "parked", "hands-off: no email for this owner (no calls, no paper mail)"
                    moved += 1
                    continue
                else:                                                # off market: offer + value report to the owner
                    item = re_desk.prepare_offer(db, d)
                    if not re_desk.hands_off(db):
                        d["call_script"] = re_hunt.call_script(d, cfg)
                d["outbox_item"] = item["id"] if item else None
                b.add_human_task("re_offer", f"Real estate: read + Send offer for {d['address'][:40]} "
                                 f"(${d['underwriting'].get('offer_low', 0):,.0f}-{d['underwriting'].get('offer_high', 0):,.0f})")
            moved += 1
        elif d["stage"] == "under_contract" and not d.get("dispo"):
            d["dispo"] = Dispositions().run(db, d, d["underwriting"])
            from . import re_desk
            d["dispo"]["queued"] = re_desk.prepare_dispo(db, d)    # deal sheet to every buyer, one tap
            b.add_human_task("re_dispo", f"Real estate: send deal sheet for {d['address'][:40]} to all {len(d['dispo']['buyers'])} buyers")
            moved += 1
    _save(db, p)
    return {"moved": moved}


def decide(db, deal_id, action, amount=0):
    """Owner steps: approve_offer (letter goes out by the owner), signed (under contract), assigned (fee), pass."""
    p = _pipe(db)
    for d in p:
        if d["id"] == deal_id:
            if action == "approve_offer" and d["stage"] == "offer_needs_yes":
                from . import re_desk
                if d.get("outbox_item"):
                    re_desk.send(db, d["outbox_item"])
                d["stage"], d["sent_ts"] = "offer_sent", time.time()
            elif action == "signed" and d["stage"] in ("offer_sent", "offer_needs_yes", "agreement_out"):
                d["stage"] = "under_contract"
            elif action == "assigned" and d["stage"] == "under_contract":
                amount = amount or (float(d.get("assignment_price") or 0) - float(d.get("agreed_price") or 0))
                d["stage"], d["fee"] = "closed", float(amount)
                from . import sales_sync
                sales_sync.record_sale(db, f"Assignment: {d['address']}", float(amount), 1, "real_estate", sale_id=deal_id)
            elif action == "pass":
                d["stage"] = "passed"
            _save(db, p)
            return d
    return {"error": "no such deal"}


def reply(db, deal_id, text="", party="seller", buyer="", amount=0):
    """A message came back (email via n8n, or the owner pastes a call/text). The sales team answers, ready to send."""
    from . import re_desk
    p = _pipe(db)
    d = next((x for x in p if x["id"] == deal_id), None)
    if not d:
        return {"error": "no such deal"}
    n = re_desk.Negotiator()
    r = n.buyer_offer(db, d, buyer, amount) if party == "buyer" else n.seller_reply(db, d, text)
    _save(db, p)
    return r


def run(db):
    """Both teams + the sales team, every day: sourcing never stops; the deal desk moves every deal forward;
    the relationship manager prepares follow-ups (all waiting for the owner's Send)."""
    from . import re_desk
    out = {"sourcing": source(db), "deal_desk": work(db)}
    p = _pipe(db)
    out["relationships"] = re_desk.RelationshipManager().run(db, p)
    _save(db, p)
    return out
