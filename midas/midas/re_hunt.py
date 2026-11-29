"""House-wholesaling playbook from the owner's videos, built into the sourcing team.

  stale_listings      homes listed 90+ days and 'ugly' listings (fixer upper, handyman special, as-is, TLC, cash only,
                      needs work) + for-sale-by-owner. Found through search results (we never scrape listing sites).
                      Offer goes to the listing agent (or the owner for FSBO): cash at our max offer, plus an optional
                      seller-finance version for sellers who want their price.
  records_requests    free public-records requests e-mailed to city code enforcement / county treasurer / register of
                      probate for their lists (vacant, code violations, tax delinquent, new probate). Monthly per market.
  more_buyers         home builders (they buy lots), 'we buy houses' companies, investor groups; plus imports of a
                      free Propwire export (cash buyers, absentee owners, LLC buyers).
  title_companies     investor-friendly title companies that close assignments, used as closing agent on contracts.
  call_script         a short, honest script for the owner's own calls (Do Not Call scrubbed; never AI voice calls).
"""
import csv
import io
import json
import re
import time

UGLY = ("fixer upper", "handyman special", "as-is", "as is", "tlc", "cash only", "needs work", "investor special",
        "estate sale", "bring your contractor", "sold as is", "needs updating", "motivated seller")
OFFERS_PER_DAY = 20


def _search(q, n=8):
    from .realestate import _search as s
    return s(q, n)


def _price(text):
    m = re.search(r"\$\s?([\d,]{4,9})", text or "")
    try:
        return float(m.group(1).replace(",", "")) if m else None
    except ValueError:
        return None


def _addr(text):
    m = re.search(r"\b\d{2,6}\s+[A-Z0-9][\w .'-]{2,40}?\b(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Ct|Court|Blvd|Way|Pl|Place|Cir|Ter)\b\.?",
                  text or "", re.I)
    return m.group(0).strip() if m else None


def stale_listings(market, n=10):
    """Listings that sat 90+ days or say 'fixer upper' etc., and FSBO, from public search results."""
    city, st = market.get("city", ""), market.get("state", "")
    qs = [f"{city} {st} house for sale \"{w}\"" for w in ("fixer upper", "handyman special", "as-is cash only", "needs TLC")]
    qs += [f"{city} {st} homes for sale over 90 days on market price reduced", f"{city} {st} for sale by owner house"]
    out, seen = [], set()
    for q in qs:
        for h in _search(q, n):
            txt = f"{h.get('title', '')} {h.get('snippet', '')}"
            a = _addr(txt)
            if not a or a.lower() in seen:
                continue
            seen.add(a.lower())
            fsbo = "by owner" in txt.lower() or "fsbo" in txt.lower()
            out.append({"address": a, "city": city, "state": st, "type": "for sale by owner" if fsbo else "stale/ugly listing",
                        "list_price": _price(txt), "source": h.get("url", ""), "facts": txt[:300],
                        "ugly_words": [w for w in UGLY if w in txt.lower()], "listed": not fsbo})
    return out


def agent_offer(db, deal, cfg):
    """Offer to the listing agent: cash at our max, and a seller-finance option at (near) their price."""
    from .re_desk import _money, queue
    u = deal.get("underwriting") or {}
    lp = float(deal.get("list_price") or u.get("arv") or 0)
    cash = min(float(u.get("offer_high") or 0.7 * lp), float(u.get("mao") or 0.7 * lp))
    sf_price = round(lp * 0.97, -2)
    down = round(sf_price * 0.05, -2)
    monthly = round((sf_price - down) / (20 * 12), 0)
    body = (f"Hello,\n\nI'd like to submit two offers on {deal['address']}:\n\n"
            f"Option A (cash): {_money(cash)}, as-is, close in 30 days or sooner, inspection period 14 days.\n"
            f"Option B (seller finance): {_money(sf_price)}, {_money(down)} down, 0% interest, {_money(monthly)}/month "
            "over 20 years, close in 30 days.\n\n"
            f"{(deal.get('offer') or {}).get('disclosure', '')}\n\nHappy to send this on your offer form. Thank you,\n"
            f"{cfg['signer']}\n{cfg['company']}\n{cfg['email']} {cfg['phone']}")
    to = deal.get("agent_email") or (deal.get("seller") or {}).get("email") or f"listing agent for {deal['address']}"
    return queue(db, deal, to, "email" if "@" in to else "mail", f"Offers on {deal['address']}", body, [], "agent_offer")


def records_requests(db, market, cfg):
    """Monthly free public-records requests for the lists that create leads (owner taps Send)."""
    from .re_desk import queue
    key = f"re_records_{market.get('state')}_{market.get('city')}"
    if float(db.get_setting(key) or 0) > time.time() - 30 * 86400:
        return 0
    asks = [("City code enforcement", "current list of open code violations and registered vacant or boarded "
             "properties (address, violation type, date opened)"),
            ("County treasurer", "current list of tax-delinquent real property (parcel, address, owner of record, "
             "years delinquent, amount due)"),
            ("Register in probate / county court", "list of probate estates opened in the last 90 days that include real "
             "property (case number, decedent, personal representative mailing address)")]
    n = 0
    for office, what in asks:
        body = (f"Hello,\n\nUnder your state's public records law, I'm requesting an electronic copy (CSV or Excel "
                f"preferred) of the {what} for {market.get('city')}, {market.get('state')}. If there is a fee, please let "
                "me know before processing. Thank you for your help.\n\n"
                f"{cfg['signer']}\n{cfg['company']}\n{cfg['email']} {cfg['phone']}")
        deal = {"id": f"records-{market.get('state')}-{market.get('city')}"}
        if queue(db, deal, f"{office}, {market.get('city')} {market.get('state')} (find email on the office's site)",
                 "mail", f"Public records request: {what[:60]}", body, [], "records_request"):
            n += 1
    db.set_setting(key, time.time())
    return n


def more_buyers(db, market):
    """Builders, 'we buy houses' companies and investor groups for every deal (any buyer sees every deal)."""
    from .realestate import add_buyer
    city, st = market.get("city", ""), market.get("state", "")
    found = 0
    for q, kind in ((f"{city} {st} home builders new construction", "builder (buys lots)"),
                    (f"{city} {st} \"we buy houses\" cash", "we buy houses company"),
                    (f"{city} {st} real estate investors association REIA", "investor group")):
        for h in _search(q, 6):
            name = re.split(r"[|\-–:]", h.get("title", ""))[0].strip()[:80]
            if name and len(name) > 3:
                before = len(db.get_setting("re_buyers") or [])
                add_buyer(db, name, h.get("url", ""), kind, source="search")
                found += len(db.get_setting("re_buyers") or []) - before
    return found


def import_csv(db, text, kind="buyers"):
    """Import a free Propwire (or any) CSV export: kind=buyers (cash buyers / LLCs) or leads (properties)."""
    from .realestate import add_buyer, _pipe, _save, property_type
    rows = list(csv.DictReader(io.StringIO(text)))
    n = 0
    if kind == "buyers":
        for r in rows:
            name = r.get("Owner Name") or r.get("Owner 1 Full Name") or r.get("Name") or r.get("owner")
            contact = r.get("Email") or r.get("Mailing Address") or r.get("Owner Mailing Address") or ""
            if name:
                add_buyer(db, name.strip(), contact.strip(), "imported list", source="csv")
                n += 1
        return n
    p = _pipe(db)
    seen = {x["address"].lower() for x in p}
    for r in rows:
        a = r.get("Address") or r.get("Property Address") or r.get("address")
        if not a or a.lower() in seen:
            continue
        prop = {"address": a.strip(), "city": r.get("City", ""), "state": (r.get("State") or "").upper()[:2],
                "zip": r.get("Zip", ""), "type": r.get("Lead Type") or "imported", "source": "csv import",
                "seller": {"owner": r.get("Owner Name") or r.get("Owner 1 Full Name"),
                           "mailing_address": r.get("Mailing Address") or r.get("Owner Mailing Address")}}
        prop["ptype"] = property_type(prop)
        p.append(dict(prop, id=f"re{int(time.time())}{n}", stage="lead", ts=time.time()))
        seen.add(a.lower())
        n += 1
    _save(db, p)
    return n


def title_companies(db, market):
    key = f"{market.get('state')}|{market.get('city')}"
    book = db.get_setting("re_title") or {}
    if key in book:
        return book[key]
    hits = _search(f"{market.get('city')} {market.get('state')} investor friendly title company assignment double close", 6)
    book[key] = [{"name": re.split(r"[|\-–:]", h.get("title", ""))[0].strip()[:80], "url": h.get("url", "")}
                 for h in hits if h.get("title")][:3]
    db.set_setting("re_title", book)
    return book[key]


def call_script(deal, cfg):
    owner = (deal.get("seller") or {}).get("owner") or "there"
    return (f"(Only call numbers that are NOT on the Do Not Call list. You call; never an AI voice.)\n"
            f"1. Hi {owner}, this is {cfg['signer']} with {cfg['company']}. Is this a good time for a quick question "
            f"about {deal['address']}?\n"
            "2. Would you consider an as-is cash offer, no repairs or commissions, closing when you want?\n"
            "3. What's going on with the property? What would you do with the money? What timeline works?\n"
            "4. If the numbers worked, what price would you need? (Listen. Don't argue.)\n"
            f"5. I work with cash buyers who close at a title company; I'm paid a fee by the buyer, so it doesn't come out "
            "of your price. I'll send a written offer and a value report so you can see the sales I used.\n"
            "6. Thank them. If no: 'May I check back in a few months?' If they say stop, stop.")
