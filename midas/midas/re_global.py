"""Global real estate: no-license models only, every country handled by its own rules, every message in the seller's language.

Two ways to earn outside the U.S. without a license:
  assign   Canada (Alberta, Saskatchewan first): the U.S. model, a purchase contract the owner assigns to a cash buyer.
  tipster  Countries where established agencies publicly pay referral commissions for introducing a seller.
           MIDAS finds the seller, writes in their language, and (after a signed referral agreement) introduces them
           to the agency. Nothing is bought, sold, valued or negotiated on anyone's behalf: that would be agency work.
Countries where even that needs a licence or registration are blocked; unknown countries wait for the owner.

Sellers are only reached in ways they invited: our own /sell/ page (with consent), a listing's own contact button
(an owner's tap, never a bot), or an email the seller published for buyer inquiries. Nothing is scraped and nothing is
sent without the owner's yes (it all lands in the real estate outbox / task board).

Rules here come from public guides and forums, not a lawyer's review per country: every country is flagged
"check before first deal" until the owner confirms it.
"""
import csv
import io
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

# ------------------------------------------------------------------------------------------------ country rules
# mode: assign | assign_careful | tipster | careful | blocked. "src" = where the rule came from (checked Nov 2026).
_E = "https://www.engelvoelkers.com/de/en/tipster/fuerstenfeldbruck"
COUNTRIES = {
    "CA-AB": {"name": "Canada (Alberta)", "lang": "en", "cur": "CAD", "mode": "assign",
              "why": "assignments allowed; guides rank AB among the easiest provinces",
              "src": "https://www.realestateskills.com/blog/wholesaling-real-estate-legal-canada"},
    "CA-SK": {"name": "Canada (Saskatchewan)", "lang": "en", "cur": "CAD", "mode": "assign",
              "why": "assignments allowed; guides rank SK among the easiest provinces",
              "src": "https://www.realestateskills.com/blog/wholesaling-real-estate-legal-canada"},
    "CA-ON": {"name": "Canada (Ontario)", "lang": "en", "cur": "CAD", "mode": "assign_careful",
              "why": "strict assignment disclosure; some Ontario lawyers advise against unlicensed wholesaling",
              "src": "https://biggerpockets.com/forums/90/topics/99936-wholesaling---is-it-legal-in-ontario-my-lawyer-says-no"},
    "CA-MB": {"name": "Canada (Manitoba)", "lang": "en", "cur": "CAD", "mode": "assign_careful",
              "why": "strict assignment disclosure", "src": "https://www.realestateskills.com/blog/wholesaling-real-estate-legal-canada"},
    "CA-BC": {"name": "Canada (British Columbia)", "lang": "en", "cur": "CAD", "mode": "assign_careful",
              "why": "home flipping tax (20% on profit) and assignment rules", "src": "https://www.realestateskills.com/blog/wholesaling-real-estate-legal-canada"},
    "CA-QC": {"name": "Canada (Quebec)", "lang": "fr", "cur": "CAD", "mode": "assign_careful",
              "why": "French-language contracts; verify locally", "src": ""},
    "DE": {"name": "Germany", "lang": "de", "cur": "EUR", "mode": "tipster", "commission": 0.0714,
           "why": "agencies run public tipster programs (e.g. 5% of their fee); commission usually split buyer/seller",
           "src": _E},
    "AT": {"name": "Austria", "lang": "de", "cur": "EUR", "mode": "tipster", "why": "agency tipster programs", "src": ""},
    "CH": {"name": "Switzerland", "lang": "de", "cur": "CHF", "mode": "tipster", "why": "agency tipster programs", "src": ""},
    "ES": {"name": "Spain", "lang": "es", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "PT": {"name": "Portugal", "lang": "pt", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "IT": {"name": "Italy", "lang": "it", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "NL": {"name": "Netherlands", "lang": "nl", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "BE": {"name": "Belgium", "lang": "nl", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "IE": {"name": "Ireland", "lang": "en", "cur": "EUR", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "PL": {"name": "Poland", "lang": "pl", "cur": "PLN", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "MX": {"name": "Mexico", "lang": "es", "cur": "MXN", "mode": "tipster", "why": "agency referral programs", "src": ""},
    "FR": {"name": "France", "lang": "fr", "cur": "EUR", "mode": "careful",
           "why": "Hoguet law strictly limits paying non-professionals in property deals", "src": ""},
    "GB": {"name": "United Kingdom", "lang": "en", "cur": "GBP", "mode": "blocked",
           "why": "property sourcing is estate agency work: HMRC AML registration + redress scheme required",
           "src": "https://www.augustapp.com/dictionary/property-sourcing"},
    "AU": {"name": "Australia", "lang": "en", "cur": "AUD", "mode": "blocked",
           "why": "a real estate licence is required in most cases",
           "src": "https://sprintlaw.com.au/articles/real-estate-licence-requirements-australia-essential-information-practitioners/"},
    "LU": {"name": "Luxembourg", "lang": "fr", "cur": "EUR", "mode": "blocked",
           "why": "a real estate finder is a regulated business needing an authorisation",
           "src": "https://guichet.public.lu/en/entreprises/creation-developpement/autorisation-etablissement/commerce/apporteur-affaires-immobilier.html"},
}
EARNS = ("assign", "assign_careful", "tipster")
DEFAULT_COMMISSION = 0.03          # conservative listing commission when a country's figure isn't verified
DEFAULT_REFERRAL_SHARE = 0.05      # share of the agency fee a tipster program pays (E&V publishes 5%)

# Agencies with public referral programs. verified=True only where the program page was read.
PROGRAMS = [
    {"agency": "Engel & Völkers", "countries": ["DE", "AT", "CH", "ES", "PT", "IT", "NL", "BE", "IE", "MX"],
     "share": 0.05, "url": _E, "verified": True},
]


def rules(db, code):
    code = (code or "").upper()
    r = dict(COUNTRIES.get(code) or {"name": code, "lang": "en", "cur": "USD", "mode": "verify",
                                     "why": "not researched yet: MIDAS waits for the owner", "src": ""})
    r["code"] = code
    confirmed = set(db.get_setting("reg_confirmed") or [])
    r["confirmed"] = code in confirmed
    over = (db.get_setting("reg_mode_override") or {}).get(code)
    if over:
        r["mode"] = over
    r["earns"] = r["mode"] in EARNS
    r["check_before_first_deal"] = not r["confirmed"]
    return r


def confirm(db, code, mode=""):
    """Owner says: I checked this country, go. Optional mode overrides the table (e.g. a careful country made 'tipster')."""
    code = code.upper()
    s = set(db.get_setting("reg_confirmed") or [])
    s.add(code)
    db.set_setting("reg_confirmed", sorted(s))
    if mode:
        o = db.get_setting("reg_mode_override") or {}
        o[code] = mode
        db.set_setting("reg_mode_override", o)
    return rules(db, code)


# ------------------------------------------------------------------------------------------------ money
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


def fx(db, opener=None):
    """EUR-based daily rates from the European Central Bank (free, no key); cached a day."""
    c = db.get_setting("reg_fx") or {}
    if c.get("ts", 0) > time.time() - 86400 and c.get("rates"):
        return c["rates"]
    rates = {"EUR": 1.0}
    try:
        with (opener or urllib.request.urlopen)(ECB, timeout=20) as r:  # noqa: S310
            root = ET.fromstring(r.read())
        for el in root.iter():
            if el.get("currency") and el.get("rate"):
                rates[el.get("currency")] = float(el.get("rate"))
        db.set_setting("reg_fx", {"ts": time.time(), "rates": rates})
    except Exception:  # noqa: BLE001
        rates = c.get("rates") or {"EUR": 1.0, "USD": 1.08, "CAD": 1.5, "GBP": 0.85, "CHF": 0.95, "PLN": 4.3, "MXN": 19.0, "AUD": 1.65}
    return rates


def to_usd(db, amount, cur):
    r = fx(db)
    if cur not in r or "USD" not in r:
        return None
    return round(amount / r[cur] * r["USD"], 2)


def payout(db, lead):
    """What the owner would earn, honestly: assignment fee target in Canada, a referral share of the agency fee elsewhere."""
    r = rules(db, lead.get("country"))
    price = float(lead.get("price") or 0)
    if r["mode"] in ("assign", "assign_careful"):
        fee = float(db.get_setting("re_target_fee") or 15000) * (fx(db).get("CAD", 1.5) / fx(db).get("USD", 1.08))
        return {"model": "assignment", "local": round(fee), "cur": "CAD", "usd": to_usd(db, fee, "CAD"),
                "note": "your assignment fee, paid by the cash buyer at closing"}
    if r["mode"] == "tipster" and price:
        comm = r.get("commission", DEFAULT_COMMISSION)
        prog = best_program(r["code"])
        share = (prog or {}).get("share", DEFAULT_REFERRAL_SHARE)
        fee = price * comm * share
        return {"model": "referral", "local": round(fee), "cur": r["cur"], "usd": to_usd(db, fee, r["cur"]),
                "note": f"{share:.0%} of a ~{comm:.1%} agency commission, paid by the agency after the sale closes",
                "program": (prog or {}).get("agency")}
    return {"model": "none", "local": 0, "cur": r["cur"], "usd": 0, "note": r["why"]}


def best_program(code):
    ps = [p for p in PROGRAMS if code in p["countries"]]
    ps.sort(key=lambda p: (not p.get("verified"), -p.get("share", 0)))
    return ps[0] if ps else None


# ------------------------------------------------------------------------------------------------ language
# Hand-written fallbacks (used when the AI is unavailable or its translation fails the back-check).
T_TIPSTER = {
    "en": ("About your property", "Hello,\n\nI saw your property{where} and I work with established local agencies and a network of buyers. "
           "If you would like, I can introduce you to a top-rated local agency that can sell it quickly and at a strong price. "
           "There is no cost to you from me.\n\nTransparency: if the agency sells your property, it may pay me a referral fee. "
           "Your price and their commission are not affected.\n\nWould you like an introduction?\n\n{sig}\n\n{stop}"),
    "de": ("Zu Ihrer Immobilie", "Guten Tag,\n\nich habe Ihre Immobilie{where} gesehen und arbeite mit etablierten Maklerbüros vor Ort "
           "sowie einem Käufernetzwerk zusammen. Wenn Sie möchten, stelle ich Ihnen gern ein sehr gut bewertetes Maklerbüro vor, "
           "das Ihre Immobilie schnell und zu einem guten Preis verkaufen kann. Für Sie entstehen durch mich keine Kosten.\n\n"
           "Transparenz: Verkauft das Maklerbüro Ihre Immobilie, zahlt es mir eventuell eine Empfehlungsprovision. "
           "Ihr Preis und die Provision ändern sich dadurch nicht.\n\nDarf ich den Kontakt herstellen?\n\n{sig}\n\n{stop}"),
    "es": ("Sobre su propiedad", "Hola:\n\nHe visto su propiedad{where} y colaboro con agencias inmobiliarias consolidadas de la zona "
           "y con una red de compradores. Si lo desea, puedo presentarle una agencia local muy bien valorada que puede venderla "
           "rápido y a buen precio. No le supone ningún coste por mi parte.\n\nTransparencia: si la agencia vende su propiedad, "
           "puede pagarme una comisión por la recomendación. Su precio y la comisión de la agencia no cambian.\n\n"
           "¿Le gustaría que le pusiera en contacto?\n\n{sig}\n\n{stop}"),
    "pt": ("Sobre o seu imóvel", "Olá,\n\nVi o seu imóvel{where} e trabalho com agências imobiliárias reconhecidas da zona e com uma "
           "rede de compradores. Se quiser, posso apresentá-lo a uma agência local muito bem avaliada que o pode vender depressa e "
           "a bom preço. Não tem qualquer custo da minha parte.\n\nTransparência: se a agência vender o seu imóvel, poderá "
           "pagar-me uma comissão de indicação. O seu preço e a comissão da agência não mudam.\n\nGostaria que o pusesse em "
           "contacto?\n\n{sig}\n\n{stop}"),
    "it": ("Riguardo al suo immobile", "Buongiorno,\n\nho visto il suo immobile{where} e collaboro con agenzie immobiliari affermate "
           "della zona e con una rete di acquirenti. Se lo desidera, posso presentarle un'agenzia locale molto apprezzata che può "
           "venderlo in fretta e a un buon prezzo. Da parte mia non ha alcun costo.\n\nTrasparenza: se l'agenzia vende il suo "
           "immobile, potrebbe riconoscermi una commissione di segnalazione. Il suo prezzo e la provvigione dell'agenzia non "
           "cambiano.\n\nDesidera che la metta in contatto?\n\n{sig}\n\n{stop}"),
    "nl": ("Over uw woning", "Goedendag,\n\nIk zag uw woning{where} en ik werk samen met gevestigde makelaars in de buurt en een "
           "netwerk van kopers. Als u wilt, stel ik u voor aan een goed beoordeelde lokale makelaar die uw woning snel en voor "
           "een goede prijs kan verkopen. Van mij krijgt u geen kosten.\n\nTransparantie: als de makelaar uw woning verkoopt, "
           "kan die mij een doorverwijsvergoeding betalen. Uw prijs en hun courtage veranderen daardoor niet.\n\n"
           "Zal ik u met elkaar in contact brengen?\n\n{sig}\n\n{stop}"),
    "pl": ("W sprawie Pana/Pani nieruchomości", "Dzień dobry,\n\nwidziałem Pana/Pani nieruchomość{where}. Współpracuję z "
           "renomowanymi lokalnymi biurami nieruchomości i siecią kupujących. Jeśli Pan/Pani chce, mogę przedstawić bardzo dobrze "
           "ocenione lokalne biuro, które sprzeda ją szybko i w dobrej cenie. Z mojej strony nie ma żadnych kosztów.\n\n"
           "Przejrzystość: jeśli biuro sprzeda nieruchomość, może wypłacić mi prowizję za polecenie. Pana/Pani cena i prowizja "
           "biura się nie zmieniają.\n\nCzy mogę przekazać kontakt?\n\n{sig}\n\n{stop}"),
    "fr": ("Au sujet de votre bien", "Bonjour,\n\nJ'ai vu votre bien{where}. Si vous le souhaitez, je peux vous mettre en relation "
           "avec une agence locale reconnue.\n\nTransparence : l'agence pourrait me verser une commission d'apport. Votre prix "
           "n'est pas modifié.\n\n{sig}\n\n{stop}"),
}
STOP = {"en": "Reply STOP and I won't contact you again.", "de": "Antworten Sie mit STOP, dann melde ich mich nicht mehr.",
        "es": "Responda STOP y no volveré a contactarle.", "pt": "Responda STOP e não voltarei a contactá-lo.",
        "it": "Risponda STOP e non la contatterò più.", "nl": "Antwoord STOP en ik neem geen contact meer op.",
        "pl": "Proszę odpisać STOP, a nie będę się więcej kontaktować.", "fr": "Répondez STOP et je ne vous recontacterai plus."}
SELL_PAGE = {
    "en": {"intro": "Thinking of selling? Tell us about your property and we'll connect you with a trusted local partner, or make a cash offer where we buy directly.",
           "address": "Property address", "price": "Asking price (optional)", "consent": "Contact me about my property",
           "send": "Send", "thanks": "Thank you, we'll be in touch.", "check": "Please check your details.",
           "disclose": "We may receive a referral fee from partner agencies; it never changes your price."},
    "de": {"intro": "Sie möchten verkaufen? Erzählen Sie uns von Ihrer Immobilie, wir verbinden Sie mit einem vertrauenswürdigen Partner vor Ort.",
           "address": "Adresse der Immobilie", "price": "Preisvorstellung (optional)", "consent": "Bitte kontaktieren Sie mich zu meiner Immobilie",
           "send": "Senden", "thanks": "Danke, wir melden uns.", "check": "Bitte prüfen Sie Ihre Angaben.",
           "disclose": "Partner-Maklerbüros zahlen uns eventuell eine Empfehlungsprovision; Ihr Preis ändert sich dadurch nie."},
    "es": {"intro": "¿Piensa vender? Cuéntenos sobre su propiedad y le pondremos en contacto con un socio local de confianza.",
           "address": "Dirección de la propiedad", "price": "Precio (opcional)", "consent": "Contáctenme sobre mi propiedad",
           "send": "Enviar", "thanks": "Gracias, le contactaremos.", "check": "Revise sus datos.",
           "disclose": "Las agencias asociadas pueden pagarnos una comisión por recomendación; su precio nunca cambia."},
    "pt": {"intro": "Pensa vender? Fale-nos do seu imóvel e ligamo-lo a um parceiro local de confiança.",
           "address": "Morada do imóvel", "price": "Preço pretendido (opcional)", "consent": "Contactem-me sobre o meu imóvel",
           "send": "Enviar", "thanks": "Obrigado, entraremos em contacto.", "check": "Verifique os seus dados.",
           "disclose": "As agências parceiras podem pagar-nos uma comissão de indicação; o seu preço nunca muda."},
    "it": {"intro": "Pensa di vendere? Ci parli del suo immobile e la metteremo in contatto con un partner locale affidabile.",
           "address": "Indirizzo dell'immobile", "price": "Prezzo richiesto (facoltativo)", "consent": "Contattatemi per il mio immobile",
           "send": "Invia", "thanks": "Grazie, la ricontatteremo.", "check": "Controlli i dati inseriti.",
           "disclose": "Le agenzie partner possono riconoscerci una commissione di segnalazione; il suo prezzo non cambia mai."},
    "nl": {"intro": "Wilt u verkopen? Vertel ons over uw woning en we brengen u in contact met een betrouwbare lokale partner.",
           "address": "Adres van de woning", "price": "Vraagprijs (optioneel)", "consent": "Neem contact met mij op over mijn woning",
           "send": "Versturen", "thanks": "Bedankt, we nemen contact op.", "check": "Controleer uw gegevens.",
           "disclose": "Partnermakelaars kunnen ons een doorverwijsvergoeding betalen; uw prijs verandert daardoor nooit."},
    "pl": {"intro": "Myśli Pan/Pani o sprzedaży? Prosimy opisać nieruchomość, a skontaktujemy Państwa z zaufanym lokalnym partnerem.",
           "address": "Adres nieruchomości", "price": "Cena (opcjonalnie)", "consent": "Proszę o kontakt w sprawie mojej nieruchomości",
           "send": "Wyślij", "thanks": "Dziękujemy, odezwiemy się.", "check": "Prosimy sprawdzić dane.",
           "disclose": "Biura partnerskie mogą wypłacić nam prowizję za polecenie; Państwa cena nigdy się nie zmienia."},
}
T_ASSIGN = ("Cash offer for {addr}", "Hello,\n\nI'm a local cash buyer and I'd like to make you a written offer on {addr}: "
            "{price}, as-is, no repairs, no commissions, and you pick the closing date.\n\nTo be upfront: I may assign this "
            "purchase contract to a partner investor before closing; your price and terms stay exactly the same.\n\n"
            "Can I send the offer over?\n\n{sig}\n\n{stop}")


def _ask(prompt, default):
    try:
        from . import llm
        return llm.ask_json(prompt, default=default)
    except Exception:  # noqa: BLE001
        return default


def _sig(cfg):
    return "\n".join(x for x in (cfg["signer"], cfg["company"], cfg["phone"], cfg["email"], cfg["address"]) if x)


def _money(amount, cur):
    return f"{cur} {float(amount):,.0f}" if amount else ""


def draft(db, lead, cfg):
    """Message in the seller's language: AI-personalised, then back-translated and checked; the template if it drifts."""
    r = rules(db, lead["country"])
    lang = lead.get("lang") or r["lang"]
    where = f" ({lead['address']})" if lead.get("address") else ""
    if r["mode"] in ("assign", "assign_careful"):
        addr = lead.get("address") or "your property"
        offer = lead.get("offer") or (float(lead.get("price") or 0) * 0.7)
        base = (T_ASSIGN[0].format(addr=addr), T_ASSIGN[1].format(addr=addr, price=_money(offer, "CAD") or "a fair cash price",
                                                                   sig=_sig(cfg), stop=STOP["en"]))
        fallback = {"lang": "en", "subject": base[0], "body": base[1], "qa": "template"}
    else:
        t = T_TIPSTER.get(lang) or T_TIPSTER["en"]
        st = STOP.get(lang) if lang in T_TIPSTER else STOP["en"]
        base = (t[0], t[1].format(where=where, sig=_sig(cfg), stop=st))
        fallback = {"lang": lang if lang in T_TIPSTER else "en", "subject": base[0], "body": base[1], "qa": "template"}
    got = _ask("Rewrite this real estate message for a private seller, in the language with code "
               f"'{lang}', natural and polite for that country, same meaning, same disclosure and same STOP line, "
               "no promises about price, no pressure, no claims of being an agent. Keep the signature block unchanged.\n"
               f"Listing notes: {str(lead.get('notes', ''))[:300]}\nSUBJECT: {base[0]}\nBODY:\n{base[1]}\n"
               'Return JSON {"subject": "...", "body": "..."}', None)
    if not (isinstance(got, dict) and got.get("subject") and got.get("body")):
        return fallback
    check = _ask("Translate this message to English, then answer: does it keep ALL of these: (1) the referral-fee or "
                 "contract-assignment disclosure, (2) the opt-out line, (3) no pressure and no price promise, (4) the same "
                 f"signature? Message:\n{got['body'][:3000]}\nReturn JSON {{\"english\": \"...\", \"keeps_all\": true/false}}", None)
    if isinstance(check, dict) and check.get("keeps_all") is True:
        return {"lang": lang, "subject": got["subject"][:150], "body": got["body"], "qa": "ai+back-translation",
                "english": str(check.get("english", ""))[:3000]}
    return fallback


# ------------------------------------------------------------------------------------------------ leads
def _leads(db):
    return db.get_setting("reg_leads") or []


def _save(db, leads):
    db.set_setting("reg_leads", leads[-5000:])


def add_lead(db, country, address="", price=0, contact="", channel="portal", notes="", source="owner",
             consent=False, published_for_inquiries=False, lang="", url=""):
    """channel: portal (listing's own contact button, owner taps) | email | phone | form (our /sell/ page)."""
    r = rules(db, country)
    leads = _leads(db)
    key = (country.upper(), (address or url or contact).strip().lower())
    if any((l["country"], (l.get("address") or l.get("url") or l.get("contact") or "").strip().lower()) == key for l in leads):
        return None
    lead = {"id": f"g{int(time.time() * 1000) % 10 ** 10}{len(leads)}", "country": country.upper(), "address": address,
            "price": float(price or 0), "contact": contact, "channel": channel, "notes": notes[:500], "source": source,
            "consent": bool(consent), "published_for_inquiries": bool(published_for_inquiries), "lang": lang or r["lang"],
            "url": url, "status": "new", "ts": time.time(), "log": []}
    leads.append(lead)
    _save(db, leads)
    return lead


def import_csv(db, text, default_country=""):
    """Columns (any order, header row): country,address,price,contact,channel,url,notes,lang."""
    n = 0
    for row in csv.DictReader(io.StringIO(text)):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        c = row.get("country") or default_country
        if c and add_lead(db, c, row.get("address", ""), re.sub(r"[^\d.]", "", row.get("price", "")) or 0,
                          row.get("contact", ""), row.get("channel") or "portal", row.get("notes", ""), "import",
                          lang=row.get("lang", ""), url=row.get("url", "")):
            n += 1
    return n


def _may_email(lead):
    # Email only where the seller invited it: our form with consent, or an address they published for buyer inquiries.
    return "@" in (lead.get("contact") or "") and (lead.get("consent") or lead.get("published_for_inquiries"))


def work(db, max_leads=25):
    """Move every lead one step. Never sends: emails go to the outbox, portal messages become owner taps."""
    from . import re_desk
    from .board import Board
    cfg = re_desk._cfg(db)
    optout = set(db.get_setting("re_optout") or [])
    leads, done = _leads(db), []
    for lead in leads:
        if len(done) >= max_leads:
            break
        r = rules(db, lead["country"])
        if lead["status"] != "new":
            continue
        if not r["earns"]:
            lead["status"], lead["why"] = "skipped", f"{r['name']}: {r['why']}"
            continue
        if lead.get("contact", "").lower() in optout:
            lead["status"] = "opted_out"
            continue
        msg = draft(db, lead, cfg)
        lead["payout"] = payout(db, lead)
        lead["message"] = msg
        flag = "" if r["confirmed"] else " [check country rules before first deal]"
        if _may_email(lead):
            re_desk.queue(db, {"id": lead["id"]}, lead["contact"], "email", msg["subject"], msg["body"], [], "global_seller")
            lead["status"] = "queued"
        else:
            Board(db).add_human_task("reg_contact", f"{r['name']}: send seller message via the listing's contact button "
                                     f"({lead.get('url') or lead.get('address') or lead['id']}){flag}"[:90])
            lead["status"] = "owner_tap"
        lead["log"].append({"ts": time.time(), "did": f"drafted ({msg['qa']}, {msg['lang']})"})
        done.append(lead["id"])
    _save(db, leads)
    return {"drafted": len(done), "leads": len(leads)}


def reply(db, lead_id, text="", interested=None):
    """Seller answered. STOP -> opted out forever. Interested -> next professional step (agreement first, then intro)."""
    leads = _leads(db)
    lead = next((l for l in leads if l["id"] == lead_id), None)
    if not lead:
        return {"error": "no such lead"}
    t = (text or "").strip().lower()
    if t in ("stop", "unsubscribe") or any(w in t for w in ("stop", "abmelden", "baja", "desuscrib", "afmelden", "cancelar", "rezygnuj")):
        o = set(db.get_setting("re_optout") or [])
        if lead.get("contact"):
            o.add(lead["contact"].lower())
        db.set_setting("re_optout", sorted(o))
        lead["status"] = "opted_out"
    elif interested or (interested is None and _ask(f"Does this seller reply mean yes, they want to proceed? Reply: {text[:800]} "
                                                    'Return JSON {"yes": true/false}', {"yes": False}).get("yes")):
        r = rules(db, lead["country"])
        lead["status"] = "interested"
        from .board import Board
        if r["mode"] == "tipster":
            prog = best_program(lead["country"]) or {}
            Board(db).add_human_task("reg_agreement", f"Sign referral agreement with {prog.get('agency', 'a local agency')} "
                                     f"BEFORE introducing {lead['id']}")
        else:
            Board(db).add_human_task("re_offer", f"Canada lead {lead['id']}: review and approve the written offer")
    lead["log"].append({"ts": time.time(), "did": f"reply: {text[:120]}"})
    _save(db, leads)
    return lead


def agreement_signed(db, lead_id, agency):
    """Owner signed the agency's referral agreement: now (and only now) the introduction email is prepared."""
    from . import re_desk
    leads = _leads(db)
    lead = next((l for l in leads if l["id"] == lead_id), None)
    if not lead:
        return {"error": "no such lead"}
    cfg = re_desk._cfg(db)
    lead["status"], lead["agency"] = "agreement_signed", agency
    intro = (f"Introduction: seller in {rules(db, lead['country'])['name']}",
             f"Hello,\n\nUnder our signed referral agreement, I'm introducing a seller who asked to be connected:\n\n"
             f"Property: {lead.get('address') or lead.get('url')}\nAsking price: {_money(lead.get('price'), rules(db, lead['country'])['cur'])}\n"
             f"Seller contact: {lead.get('contact')}\nPreferred language: {lead.get('lang')}\n\nThe seller knows I may "
             f"receive a referral fee from you.\n\n{_sig(cfg)}")
    lead["intro"] = {"subject": intro[0], "body": intro[1]}
    lead["log"].append({"ts": time.time(), "did": f"agreement signed with {agency}; intro drafted"})
    _save(db, leads)
    return lead


def paid(db, lead_id, amount, cur="USD"):
    leads = _leads(db)
    lead = next((l for l in leads if l["id"] == lead_id), None)
    if not lead:
        return {"error": "no such lead"}
    lead["status"], lead["earned"] = "paid", {"amount": float(amount), "cur": cur}
    _save(db, leads)
    try:
        from .sales_sync import record_sale
        record_sale(db, title=f"Referral/assignment {lead_id}", amount=float(to_usd(db, float(amount), cur) or amount),
                    channel="real_estate_global", sale_id=f"reg-{lead_id}", note=lead.get("agency", ""))
    except Exception:  # noqa: BLE001
        pass
    return lead


def programs_scout(db):
    """Research team: look for more agency referral programs. Found ones are unverified until the owner opens the page."""
    from .realestate import _search
    found = db.get_setting("reg_program_candidates") or []
    seen = {c["url"] for c in found}
    for code in [c for c, r in COUNTRIES.items() if r["mode"] == "tipster"][:6]:
        for hit in _search(f"real estate agency referral commission program seller recommendation {COUNTRIES[code]['name']}", 5):
            u = hit.get("url") if isinstance(hit, dict) else None
            if u and u not in seen:
                found.append({"country": code, "url": u, "title": (hit.get("title") or "")[:120], "verified": False})
                seen.add(u)
    db.set_setting("reg_program_candidates", found[-300:])
    return len(found)


def summary(db):
    leads = _leads(db)
    by = {}
    for l in leads:
        by[l["status"]] = by.get(l["status"], 0) + 1
    pipeline = sum(float((l.get("payout") or {}).get("usd") or 0) for l in leads if l["status"] in ("queued", "owner_tap", "interested", "agreement_signed"))
    return {"leads": len(leads), "by_status": by, "pipeline_usd": round(pipeline),
            "countries_earning": sorted(c for c in COUNTRIES if rules(db, c)["earns"]),
            "blocked": sorted(c for c in COUNTRIES if COUNTRIES[c]["mode"] == "blocked")}


def run(db):
    fx(db)
    out = {"work": work(db)}
    if int(time.time() // 86400) % 7 == 0:
        out["program_candidates"] = programs_scout(db)
    out["summary"] = summary(db)
    return out
