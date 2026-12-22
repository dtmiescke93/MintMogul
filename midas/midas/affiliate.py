"""Affiliate tagging at the publish boundary: every Amazon / eBay product link MIDAS posts earns its commission,
and the required disclosure goes with it.

  Amazon Associates     AMAZON_ASSOC_TAG     amazon.com product links get ?tag=...
  eBay Partner Network  EBAY_CAMPAIGN_ID     ebay.com item links get EPN tracking (campid=...)

Disclosure: a post or page with a tagged Amazon link gets Amazon's required line ("As an Amazon Associate I earn from
qualifying purchases."); a post with any tagged link gets "#ad" if it has no disclosure yet (FTC).
Links that are already tagged, or are not product pages, are left alone. No key -> nothing changes.
"""
import re
import urllib.parse

from . import config

AMAZON_LINE = "As an Amazon Associate I earn from qualifying purchases."
EPN = {"mkcid": "1", "mkrid": "711-53200-19255-0", "siteid": "0", "toolid": "10001", "mkevt": "1"}
URL = re.compile(r"https?://[^\s<>\"')\]]+")
AMAZON_PRODUCT = re.compile(r"^https?://(www\.)?amazon\.com/(?:[^/?#]+/)?(?:dp|gp/product)/[A-Z0-9]{10}", re.I)
EBAY_ITEM = re.compile(r"^https?://(www\.)?ebay\.com/itm/", re.I)


def _with(url, params):
    u = urllib.parse.urlsplit(url)
    q = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
    q.update(params)
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, urllib.parse.urlencode(q), u.fragment))


def tag_url(url):
    """(tagged url, network or None)."""
    if not isinstance(url, str):
        return url, None
    tag, camp = config.secret("AMAZON_ASSOC_TAG"), config.secret("EBAY_CAMPAIGN_ID")
    if tag and AMAZON_PRODUCT.match(url) and "tag=" not in url:
        return _with(url, {"tag": tag}), "amazon"
    if camp and EBAY_ITEM.match(url) and "campid=" not in url:
        return _with(url, dict(EPN, campid=camp)), "ebay"
    return url, None


def tag_text(text, add_disclosure=True):
    """Text with its product links tagged and the needed disclosure added. Returns (text, networks used)."""
    if not isinstance(text, str) or "http" not in text:
        return text, set()
    nets = set()

    def sub(m):
        new, net = tag_url(m.group(0))
        if net:
            nets.add(net)
        return new
    out = URL.sub(sub, text)
    if add_disclosure and nets:
        low = out.lower()
        if "amazon" in nets and AMAZON_LINE.lower() not in low:
            out = out.rstrip() + "\n\n" + AMAZON_LINE
        elif "#ad" not in low and "affiliate" not in low and "amazon associate" not in out.lower():
            out = out.rstrip() + " #ad"
    return out, nets


def untag_amazon(text):
    """Amazon Associates links may not go in email, PDFs or DMs (Operating Agreement): strip our tag from any
    Amazon link in text meant for those. Other networks' links are left alone."""
    import re as _re
    if not isinstance(text, str) or "amazon." not in text:
        return text

    def clean(m):
        u = m.group(0)
        if "amazon." not in u:
            return u
        u = _re.sub(r"([?&])tag=[^&\s]+&?", lambda x: x.group(1), u)
        return u.rstrip("?&")
    out = URL.sub(clean, text)
    return out.replace("\n\n" + AMAZON_LINE, "").replace(AMAZON_LINE, "")
