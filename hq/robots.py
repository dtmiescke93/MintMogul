"""Owner rule: never scan a site that blocks bots.

Before any page is read, the site's robots.txt is checked for our honest agent name; a page it disallows is never
fetched. A site that answers with a block / CAPTCHA page is added to BLOCKED and never read again (callers persist it).
If robots.txt can't be reached, the site is skipped this run (no guessing). APIs we hold keys for are not scraping
and don't come through here."""
import re
import time
import urllib.error
import urllib.parse as up
import urllib.request
import urllib.robotparser as rp

AGENT = "MintMogulResearch"
UA = {"User-Agent": f"{AGENT}/1.0 (read-only product research; respects robots.txt)"}
BLOCK_PAGE = re.compile(r"captcha|robot check|are you a robot|verify you are human|unusual traffic|/sorry/|"
                        r"access denied|press (&amp; |and )?hold|pardon our interruption", re.I)
TTL = 86400
BLOCKED = set()        # hosts that blocked us: never read again
_cache = {}            # host -> (parser, fetched_at)


def host(url):
    return up.urlparse(str(url)).netloc.lower()


def _load(scheme, h):
    p = rp.RobotFileParser()
    try:
        req = urllib.request.Request(f"{scheme}://{h}/robots.txt", headers=UA)
        with urllib.request.urlopen(req, timeout=15) as r:      # noqa: S310 robots.txt only
            p.parse(r.read(500_000).decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            p.disallow_all = True                              # robots.txt itself refused: treat as "no bots"
        elif 400 <= e.code < 500:
            p.allow_all = True                                 # no robots.txt: nothing disallowed
        else:
            return None
    except Exception:
        return None
    return p


def allowed(url, load=None):
    """True only if the site hasn't blocked us and its robots.txt allows our agent to read this URL."""
    if not str(url).startswith(("https://", "http://")):
        return False
    h = host(url)
    if h in BLOCKED:
        return False
    p, ts = _cache.get(h, (None, 0))
    if p is None or time.time() - ts > TTL:
        p = (load or _load)(up.urlparse(url).scheme, h)
        if p is None:                                          # unreachable robots.txt: skip for 15 min
            p = rp.RobotFileParser()
            p.disallow_all = True
            p.unreachable = True
            _cache[h] = (p, time.time() - TTL + 900)
            return False
        _cache[h] = (p, time.time())
    return p.can_fetch(AGENT, url)


def unreachable(url):
    return getattr(_cache.get(host(url), (None, 0))[0], "unreachable", False)


def is_block_page(page, marker=None):
    page = page or ""
    return bool(BLOCK_PAGE.search(page[:8000])) and not (marker and marker in page)


def block(url):
    BLOCKED.add(host(url))
