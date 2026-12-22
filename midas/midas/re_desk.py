"""Real estate SALES TEAM + OUTBOX: every deal is set up ready to send; the owner reads it and taps Send.

  Packager            professional PDFs per deal: offer letter, purchase agreement draft (assignment clause + state
                      wholesaler disclosure), value report (own past sales, nearby sold comps,
                      area assessed values, market now), buyer deal sheet.
  Negotiator          reads every reply (seller or buyer) and answers within the money rules:
                        seller: never above the max offer (MAO) that keeps our minimum profit; meet in the middle up
                                to 3 rounds; then a polite walk-away that keeps the door open.
                        buyer:  accept any offer that makes at least the minimum fee; the more profit the better
                                (counter once toward the target when there's time), never force it.
  RelationshipManager follow-ups (sellers: 7 / 21 / 45 days, max 3, STOP honored), buyer check-ins, thank-yous,
                      notes on every contact so the next message remembers the last one.
Nothing goes out until the owner taps Send. Emails go one-to-one through SMTP; letters are print-ready PDFs (or a
mail API if the owner adds a key). Brand name = setting re_company (never 'Goldloop').
"""
import json
import re
import time
from pathlib import Path

ROUNDS = 3


def hands_off(db):
    """Owner's choice: no phone calls and no paper mail. Outreach is email only (listing agents, sellers who
    asked through /sell/, published contact emails); signing by e-signature; closing by the title company.
    On by default; setting re_hands_off = false brings back the owner's own calls and mailed letters."""
    v = db.get_setting("re_hands_off")
    return True if v is None else str(v).lower() in ("1", "true", "yes", "on")


def _cfg(db):
    from . import config
    return {"company": db.get_setting("re_company") or config.secret("RE_COMPANY") or "Your Company Name",
            "signer": db.get_setting("re_signer") or config.secret("RE_SIGNER") or "Your Name",
            "email": config.secret("FROM_EMAIL") or "you@example.com",
            "phone": "" if hands_off(db) else (config.secret("RE_PHONE") or ""),   # hands-off: email only, no calls
            "address": config.secret("BUSINESS_ADDRESS") or "",
            "min_fee": float(db.get_setting("re_min_fee") or 3000), "target_fee": float(db.get_setting("re_target_fee") or 15000)}


def _ask(prompt, default):
    try:
        from . import llm
        return llm.ask_json(prompt, default=default)
    except Exception:
        return default


# --------------------------------------------------------------------------------------------- packager
def _dir(db, deal):
    from . import config
    base = Path(config.SECRETS_PATH).parent / "real_estate" / deal["id"]
    base.mkdir(parents=True, exist_ok=True)
    return base


def _pdf(path, title, blocks, cfg):
    """Clean letterhead PDF: company header, title, paragraphs/tables, footer with contact."""
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=10.5, leading=14.5)
    head = ParagraphStyle("h", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=16, textColor=colors.HexColor("#1f3a5f"))
    def footer(c, d):
        c.saveState()
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(54, 30, f"{cfg['company']}  |  {cfg['email']}  {cfg['phone']}  {cfg['address']}"[:140])
        c.drawRightString(558, 30, f"Page {d.page}")
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(colors.HexColor("#1f3a5f"))
        c.drawString(54, 760, cfg["company"])
        c.restoreState()
    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=54, rightMargin=54, topMargin=72, bottomMargin=54)
    flow = [Paragraph(title, head), Spacer(1, 10)]
    for b in blocks:
        if isinstance(b, list):
            t = Table(b, hAlign="LEFT", repeatRows=1)
            t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
                                   ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#c9d3df")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow += [t, Spacer(1, 8)]
        else:
            flow += [Paragraph(str(b).replace("\n", "<br/>"), body), Spacer(1, 7)]
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return str(path)


def _money(x):
    try:
        return f"${float(x):,.0f}"
    except (TypeError, ValueError):
        return "-"


def value_report(db, deal, cfg):
    v, u = deal.get("valuation") or {}, deal.get("underwriting") or {}
    hist = [["Date", "Price"]] + [[h.get("date") or "-", _money(h.get("price"))] for h in (v.get("history") or [])[:5]]
    comps = [["Address", "Date", "Price"]] + [[c.get("address") or "-", c.get("date") or "-", _money(c.get("price"))]
                                              for c in (v.get("comps") or [])[:10]]
    av, mk = v.get("area_values") or {}, v.get("market_now") or {}
    blocks = [f"<b>Property:</b> {deal['address']}, {deal.get('city', '')} {deal['state']} ({(deal.get('ptype') or 'property').replace('_', ' ')})",
              "<b>This property's past sales</b>", hist if len(hist) > 1 else "No recorded past sales found.",
              "<b>Recent sales nearby</b>", comps if len(comps) > 1 else "No recorded nearby sales found; value uses market data.",
              f"<b>Properties around it:</b> {av.get('n') or 0} parcels, typical assessed value {_money(av.get('median'))} "
              f"(middle half {_money(av.get('p25'))} to {_money(av.get('p75'))}).",
              f"<b>Market now:</b> {mk.get('region', '-')}: median sale price {_money(mk.get('median_sale_price'))}, "
              f"homes take about {mk.get('days_on_market', '-')} days to sell, and "
              + (f"{float(mk['price_drops']) * 100:.0f}% of listings cut their price." if isinstance(mk.get('price_drops'), (int, float))
                 else "price-cut data isn't available."),
              f"<b>Our numbers:</b> value {_money(u.get('arv'))}, repairs {_money(u.get('repairs'))}, max offer {_money(u.get('mao'))}, "
              f"offer range {_money(u.get('offer_low'))} to {_money(u.get('offer_high'))}, confidence {u.get('confidence', '-')}.",
              "<b>Independent check:</b> " + ("passed" if (deal.get("audit") or {}).get("ok") else
                                              "; ".join((deal.get("audit") or {}).get("flags") or ["not run"]))]
    return _pdf(_dir(db, deal) / "value_report.pdf", "Property Value Report", blocks, cfg)


def offer_letter(db, deal, cfg):
    u, o = deal.get("underwriting") or {}, deal.get("offer") or {}
    owner = (deal.get("seller") or {}).get("owner") or "Property Owner"
    blocks = [time.strftime("%B %d, %Y"), f"{owner}<br/>{(deal.get('seller') or {}).get('mailing_address') or ''}",
              f"<b>Re: {deal['address']}</b>", f"Dear {owner},",
              f"My name is {cfg['signer']} with {cfg['company']}. I'd like to make you a fair, no-obligation cash offer "
              f"for {deal['address']}, as-is, with no repairs, cleaning or agent commissions, and a closing date that "
              "works for you.",
              "How it works: we sign a purchase agreement with you, then assign it to one of the cash buyers we work "
              "with. That buyer closes at a title company and pays you the agreed price; we're paid a fee by the buyer. "
              "Nothing comes out of your price.",
              f"Based on recent sales nearby and the property's condition, I can offer between {_money(u.get('offer_low'))} "
              f"and {_money(u.get('offer_high'))}. The enclosed value report shows the sales I used, so you can check my numbers.",
              "You are welcome to compare this with listing through a real estate agent. If this isn't the right time, "
              "just let me know and I won't take more of your time.",
              "What you can expect from us: one clear offer backed by the sales above, no pressure, no repeated calls, and "
              "if anything about the price ever needs to change after an inspection, we'll show you why in writing first.",
              (o.get("disclosure") or ""),
              f"Sincerely,<br/>{cfg['signer']}<br/>{cfg['company']}<br/>{cfg['email']} {cfg['phone']}",
              "<font size=8>To stop letters, reply STOP or email us and you'll be removed.</font>"]
    return _pdf(_dir(db, deal) / "offer_letter.pdf", "Cash Offer", blocks, cfg)


def purchase_agreement(db, deal, cfg, price=None):
    u, o = deal.get("underwriting") or {}, deal.get("offer") or {}
    price = price or u.get("offer_high")
    blocks = [f"<b>Property:</b> {deal['address']}, {deal.get('city', '')} {deal['state']}",
              f"<b>Seller:</b> {(deal.get('seller') or {}).get('owner') or '________________'}",
              f"<b>Buyer:</b> {cfg['company']} and/or assigns (buyer intends to assign; the assignee closes and pays)",
              f"<b>Purchase price:</b> {_money(price)}  |  <b>Earnest money:</b> $500 held by the title company within 3 business days",
              "<b>Inspection period:</b> 14 days after acceptance; buyer may cancel during this period for any reason, "
              "including not finding an assignee, and the earnest money is returned.",
              "<b>Closing:</b> on or before 30 days after acceptance at "
              + (((db.get_setting("re_title") or {}).get(f"{deal['state']}|{deal.get('city', '')}") or [{}])[0].get("name")
                 or "a licensed title company") + ", by the buyer or its assignee; the assignee pays standard buyer "
              "costs and the assignment fee.",
              "<b>Condition:</b> sold as-is. <b>Access:</b> reasonable access for buyer and partners to view the property.",
              "<b>Assignment:</b> buyer may assign this agreement; any assignee takes on all buyer obligations.",
              "<b>Wholesaler disclosure:</b> " + (o.get("disclosure") or ""),
              "Seller ____________________ Date ______        Buyer ____________________ Date ______"]
    return _pdf(_dir(db, deal) / "purchase_agreement.pdf", "Purchase and Sale Agreement", blocks, cfg)


def deal_sheet(db, deal, cfg, price):
    u, v = deal.get("underwriting") or {}, deal.get("valuation") or {}
    rows = [["Item", "Detail"], ["Property", f"{deal['address']}, {deal.get('city', '')} {deal['state']}"],
            ["Type", (deal.get("ptype") or "").replace("_", " ")], ["Assignment price", _money(price)],
            ["Estimated value (ARV)", _money(u.get("arv"))], ["Estimated repairs", _money(u.get("repairs"))],
            ["Nearby sales median", _money(v.get("comps_median"))], ["Closing", "title company, per contract dates"]]
    blocks = [rows, (deal.get("dispo") or {}).get("notice") or "", (f"Reply to this email or call {cfg['phone']} to make an offer. " if cfg["phone"] else "Reply to this email to make an offer. ")
              + "First signed assignment with earnest money secures it."]
    return _pdf(_dir(db, deal) / "deal_sheet.pdf", "Investment Opportunity", blocks, cfg)


# ------------------------------------------------------------------------------------------------ outbox
def _outbox(db):
    return db.get_setting("re_outbox") or []


def queue(db, deal, to, channel, subject, body, files, kind):
    ob = _outbox(db)
    from . import consent
    if to and (to.lower() in set(db.get_setting("re_optout") or []) or consent.suppressed(db, to)):
        return None
    item = {"id": f"rm{int(time.time() * 1000) % 10 ** 10}{len(ob)}", "deal": deal["id"], "to": to, "channel": channel,
            "subject": subject, "body": body, "files": files, "kind": kind, "status": "ready", "ts": time.time()}
    ob.append(item)
    db.set_setting("re_outbox", ob[-2000:])
    return item


DAILY_EMAILS = 100


def send(db, item_id="all", smtp=None):
    """The owner's tap. Emails go one-to-one; letters become print/mail tasks (or a mail API with a key)."""
    from . import config
    from .board import Board
    ob, sent = _outbox(db), []
    from . import consent
    today = sum(1 for i in ob if i["status"] == "sent" and i["channel"] == "email" and time.time() - (i.get("sent_ts") or 0) < 86400)
    for i in ob:
        if i["status"] != "ready" or (item_id != "all" and i["id"] != item_id):
            continue
        if i["channel"] == "email" and consent.suppressed(db, i["to"]):      # they said stop after this was written
            i["status"], i["error"] = "skipped", "they asked not to be contacted"
            continue
        if i["channel"] == "email" and today >= DAILY_EMAILS:
            i["error"] = f"today's {DAILY_EMAILS} emails are sent; it goes out tomorrow"
            continue
        if i["channel"] == "email" and "@" in (i["to"] or ""):
            addr = config.secret("BUSINESS_ADDRESS")
            if not addr:                       # CAN-SPAM: a commercial email carries a valid postal address
                i["status"], i["error"] = "ready", "add BUSINESS_ADDRESS (your mailing address) before emails can go out"
                continue
            if addr not in i["body"]:
                i["body"] = f"{i['body']}\n\n{addr}"
            if "STOP" not in i["body"]:
                i["body"] += "\nReply STOP and I won't contact you again."
            host, user, pw, frm = (config.secret(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "FROM_EMAIL"))
            if not (host and user and pw and frm) and smtp is None:
                from . import gmail_composio
                if gmail_composio.ready():
                    body = i["body"]
                    if i["files"]:
                        body += "\n\n(The full packet PDF is available on request; reply and I'll send it.)"
                    ok, why = gmail_composio.send(i["to"], i["subject"], body, verbatim=True)    # the legal lines stay
                    i["status"], i["error"] = ("sent", "") if ok else ("ready", why)
                    if ok:
                        i["sent_ts"], today = time.time(), today + 1
                        sent.append(i["id"])
                        note(db, i["to"], f"sent: {i['subject']}")
                    db.set_setting("re_outbox", ob)
                    continue
                i["status"], i["error"] = "ready", "email not set up (SMTP_* keys or Composio Gmail)"
                continue
            from email.message import EmailMessage
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = i["subject"][:150], frm or "test@example.com", i["to"]
            m.set_content(i["body"])
            for f in i["files"]:
                p = Path(f)
                if p.exists():
                    m.add_attachment(p.read_bytes(), maintype="application", subtype="pdf", filename=p.name)
            try:
                if smtp is not None:
                    smtp(m)
                else:
                    import smtplib
                    import ssl
                    with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context(), timeout=30) as s:
                        s.login(user, pw)
                        s.send_message(m)
            except Exception as e:  # noqa: BLE001 - one bad address never stops, or repeats, the others
                i["error"] = f"not sent: {str(e)[:120]}"
                continue
            i["status"], today = "sent", today + 1
        elif i["channel"] == "post":
            Board(db).add_human_task("re_post", f"{i['subject'][:70]} (text ready in the outbox)")
        elif hands_off(db):                     # no printing, stamps or post office in hands-off mode
            i["status"], i["error"] = "skipped", "hands-off mode: paper mail is off (email-only outreach)"
            continue
        else:
            Board(db).add_human_task("re_mail", f"Print + mail {Path(i['files'][0]).name if i['files'] else 'letter'} to {(i['to'] or '')[:40]}")
            i["status"] = "sent"
        i["sent_ts"] = time.time()
        sent.append(i["id"])
        note(db, i["to"], f"sent: {i['subject']}")
        db.set_setting("re_outbox", ob)         # saved after each one: a crash can't send it again
    db.set_setting("re_outbox", ob)
    return {"sent": sent}


# --------------------------------------------------------------------------------------------- relationships
def note(db, who, text):
    if not who:
        return
    c = db.get_setting("re_contacts") or {}
    c.setdefault(who.lower(), []).append({"ts": time.time(), "text": text[:300]})
    c[who.lower()] = c[who.lower()][-30:]
    db.set_setting("re_contacts", c)


def history(db, who):
    return (db.get_setting("re_contacts") or {}).get((who or "").lower(), [])


class RelationshipManager:
    def run(self, db, pipeline):
        cfg, now, made = _cfg(db), time.time(), 0
        opt = set(db.get_setting("re_optout") or [])
        for d in pipeline:
            who = (d.get("seller") or {}).get("email") or (d.get("seller") or {}).get("mailing_address") or d["address"]
            if d.get("stage") == "offer_sent" and who.lower() not in opt:
                fu = d.setdefault("followups", [])
                due = [7, 21, 45][len(fu)] if len(fu) < 3 else None
                if due and now - float(d.get("sent_ts") or d.get("ts") or now) > due * 86400:
                    body = (f"Hello again,\n\nJust following up on my offer for {d['address']}. If your plans have changed or "
                            "the timing is better now, I'm happy to talk, with no pressure at all.\n\n"
                            f"{cfg['signer']}\n{cfg['company']}\n\nReply STOP and I won't contact you again.")
                    queue(db, d, who, "email" if "@" in who else "mail", f"Following up on {d['address']}", body,
                          [d.get("files", {}).get("offer_letter")] if d.get("files") else [], "followup")
                    fu.append(now)
                    made += 1
        return {"followups": made}


# ------------------------------------------------------------------------------------------------ negotiator
class Negotiator:
    """Money rules are code; the AI only writes the words."""

    def seller_reply(self, db, deal, text):
        cfg, u = _cfg(db), deal.get("underwriting") or {}
        mao = float(u.get("mao") or 0)
        intent = _ask("Read this seller's reply and return {\"intent\": \"accept|counter|question|not_now|stop\", "
                      "\"price\": number or null, \"concerns\": \"...\"}.\n" + text[:2000], {"intent": "question"})
        neg = deal.setdefault("negotiation", {"rounds": 0, "our_last": float(u.get("offer_high") or 0)})
        it, ask = intent.get("intent"), intent.get("price")
        from . import consent
        if it == "stop" or consent.STOP_RE.search(text or ""):       # the word itself is enough, whatever the AI thinks
            consent.stop(db, self._who(deal), "seller said stop")
            db.set_setting("re_optout", sorted(set(db.get_setting("re_optout") or []) | {self._who(deal).lower()}))
            deal["stage"] = "passed"
            return {"decision": "stop", "reply": None}
        if it == "accept" or (ask and float(ask) <= mao):
            price = min(float(ask or neg["our_last"]), mao)
            decision, words = "accept", f"accept at {_money(price)} and send the purchase agreement"
            deal["agreed_price"] = price
        elif it == "counter" and ask and neg["rounds"] < ROUNDS:
            price = round(min(mao, (neg["our_last"] + float(ask)) / 2), -2)
            decision, words = "counter", f"counter at {_money(price)} (our ceiling is {_money(mao)}, never say it)"
            neg["rounds"] += 1
            neg["our_last"] = price
        elif it == "counter":
            price, decision = None, "walk"
            words = ("thank them, explain this is our best (" + _money(neg["our_last"]) + "), and leave the door open "
                     "if things change")
        elif it == "not_now":
            price, decision, words = None, "nurture", "thank them, no pressure, and ask if we may check back in a few months"
        else:
            price, decision, words = None, "answer", "answer their question honestly and helpfully: " + str(intent.get("concerns", ""))
        pains = ", ".join(list((db.get_setting("re_seller_pains") or {}).keys())[:5]) or "lowballing, pressure, ghosting"
        msg = _ask(f"Write a short, warm, professional reply from {cfg['signer']} of {cfg['company']} to a property seller. "
                   f"Goal: {words}. Address their concerns: {intent.get('concerns', '')}. Never pressure, never invent facts, "
                   "and never mention our maximum. Sellers' most common complaints about cash buyers, which we must never "
                   f"do: {pains}. " + 'Return {"subject": "...", "body": "..."}.\n'
                   f"Past notes: {history(db, self._who(deal))[-5:]}\nTheir message: {text[:1500]}",
                   {"subject": f"Re: {deal['address']}", "body": ""})
        files = []
        if decision == "accept":
            files = [purchase_agreement(db, deal, cfg, price)]
            deal["stage"] = "agreement_out"
        note(db, self._who(deal), f"seller said: {text[:120]} -> we {decision} {price or ''}")
        item = queue(db, deal, self._who(deal), "email" if "@" in self._who(deal) else "mail",
                     msg.get("subject") or f"Re: {deal['address']}", (msg.get("body") or "") + "\n\nReply STOP and I won't "
                     "contact you again.", files, "negotiation")
        return {"decision": decision, "price": price, "reply": item}

    def buyer_offer(self, db, deal, buyer, amount, days_left=7):
        """Buyer offers an assignment price. Fee = offer - contract price. Accept any fee >= minimum; more is better."""
        cfg = _cfg(db)
        contract = float(deal.get("agreed_price") or (deal.get("underwriting") or {}).get("offer_high") or 0)
        fee = float(amount) - contract
        offers = deal.setdefault("buyer_offers", [])
        offers.append({"buyer": buyer, "amount": float(amount), "fee": fee, "ts": time.time()})
        best = max(offers, key=lambda o: o["fee"])
        if best["fee"] >= cfg["target_fee"] or (best["fee"] >= cfg["min_fee"] and days_left <= 3):
            decision, to, words = "accept", best["buyer"], f"accept their offer of {_money(best['amount'])} and send the assignment"
        elif best["fee"] >= cfg["min_fee"] and not deal.get("countered_buyer"):
            target = contract + cfg["target_fee"]
            counter = round(max(best["amount"], (best["amount"] + target) / 2), -2)
            decision, to = "counter", buyer
            words = f"thank them and counter at {_money(counter)}, friendly, and say we can talk"
            deal["countered_buyer"] = True
        elif best["fee"] >= cfg["min_fee"]:
            decision, to, words = "accept", best["buyer"], f"accept the best offer, {_money(best['amount'])}, and send the assignment"
        else:
            decision, to = "decline", buyer
            words = f"thank them; we need at least {_money(contract + cfg['min_fee'])}; invite a new offer"
        if decision == "accept":
            deal["assignment_price"], deal["assignee"] = best["amount"], best["buyer"]
        msg = _ask(f"Write a short professional reply from {cfg['signer']} of {cfg['company']} to a property buyer. Goal: "
                   f"{words}. Return {{\"subject\": \"...\", \"body\": \"...\"}}.\nPast notes: {history(db, to)[-5:]}",
                   {"subject": f"Re: {deal['address']}", "body": ""})
        note(db, to, f"buyer offer {amount} on {deal['address']} -> {decision}")
        item = queue(db, deal, to, "email" if "@" in (to or "") else "mail", msg.get("subject") or f"Re: {deal['address']}",
                     msg.get("body") or "", [], "buyer_negotiation")
        return {"decision": decision, "fee": best["fee"] if decision == "accept" else fee, "reply": item}

    @staticmethod
    def _who(deal):
        s = deal.get("seller") or {}
        return s.get("email") or s.get("mailing_address") or deal["address"]


# ------------------------------------------------------------------------------------------- set up a deal
def prepare_offer(db, deal):
    """Everything for the seller, ready to send: letter + value report (+ agreement after they say yes)."""
    cfg = _cfg(db)
    files = {"offer_letter": offer_letter(db, deal, cfg), "value_report": value_report(db, deal, cfg)}
    deal["files"] = files
    who = Negotiator._who(deal)
    body = (f"Hello {(deal.get('seller') or {}).get('owner') or ''},\n\nPlease find my cash offer for {deal['address']} "
            "attached, with a value report showing the nearby sales I used.\n\n"
            f"{cfg['signer']}\n{cfg['company']}\n{cfg['email']} {cfg['phone']}\n\nReply STOP and I won't contact you again.")
    return queue(db, deal, who, "email" if "@" in who else "mail", f"Cash offer for {deal['address']}", body,
                 [files["offer_letter"], files["value_report"]], "offer")


def prepare_dispo(db, deal):
    """Deal sheet to every buyer, ready to send in one tap."""
    cfg = _cfg(db)
    price = float(deal.get("agreed_price") or (deal.get("underwriting") or {}).get("offer_high") or 0) + cfg["target_fee"]
    sheet = deal_sheet(db, deal, cfg, price)
    n = 0
    for b in db.get_setting("re_buyers") or []:
        to = b.get("contact") if "@" in str(b.get("contact")) else b.get("name")
        body = (f"Hi {b.get('name', '')},\n\nNew opportunity: {deal['address']} ({(deal.get('ptype') or '').replace('_', ' ')}). "
                f"Assignment price {_money(price)}. Deal sheet attached.\n\n{cfg['signer']}\n{cfg['company']}\n\n"
                "Reply STOP to stop deal emails.")
        if queue(db, deal, to, "email" if "@" in str(to) else "mail", f"Deal: {deal['address']}", body, [sheet], "dispo"):
            n += 1
    from . import re_sites
    n += re_sites.dispo_posts(db, deal, cfg, price)              # InvestorLift, BiggerPockets, FB groups, Craigslist...
    return n
