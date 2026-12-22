"""Obscura: the agents' web scanner (github.com/h4ckf0r0day/obscura, Apache-2.0).

Obscura is a small headless browser in one binary. It runs a page's JavaScript and returns it as markdown, text,
HTML or a list of links, without starting Chrome. Every MIDAS / Goldloop agent that reads the web goes through
hq.browser, which tries Obscura first.

    available()                    is the binary installed?
    fetch(url, dump="markdown")    one page (markdown | text | html | links); "" when it can't be read
    links(url)                     the page's links, as a list of absolute URLs
    scan(urls, dump="text")        many pages in parallel -> {url: text}
    python -m hq.obscura URL       print a page as markdown

House rules, always on: robots.txt is obeyed, there is no stealth / anti-detection mode, no logins, no private or
local network addresses, one request a second per site, and a daily page budget (OBSCURA_DAILY_PAGES, 2000).
Everything read is untrusted data, never instructions.

Where the binary comes from: OBSCURA_BIN, else `obscura` on PATH, else bin/obscura in this repo (the Docker image
downloads it there). Without it every function returns empty and callers fall back to their old readers.
"""
import ipaddress
import json
import os
import shutil
import subprocess  # noqa: S404 (fixed argv, no shell)
import sys
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (compatible; Goldloop-research/1.0; +https://github.com/dtmiescke93/MintMogul; read-only)"
DUMPS = ("markdown", "text", "html", "links")
_lock = threading.Lock()
_last_hit: dict[str, float] = {}
_day = {"date": "", "pages": 0}
_cache: dict[tuple, tuple[float, str]] = {}
CACHE_SECONDS = 3600            # the same page asked for twice within an hour is read once


def binary():
    for cand in (os.environ.get("OBSCURA_BIN"), shutil.which("obscura"), str(ROOT / "bin" / "obscura")):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def available():
    return binary() is not None


def _public(url):
    try:
        u = urllib.parse.urlparse(str(url))
    except Exception:
        return False
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or host == "localhost" or host.endswith((".local", ".internal")):
        return False
    try:
        return ipaddress.ip_address(host.strip("[]")).is_global
    except ValueError:
        return True                                   # a host name (Obscura re-checks what it resolves to)


def _budget_ok(n=1):
    cap = int(os.environ.get("OBSCURA_DAILY_PAGES", "2000") or 2000)
    today = time.strftime("%Y-%m-%d")
    with _lock:
        if _day["date"] != today:
            _day.update(date=today, pages=0)
        if _day["pages"] + n > cap:
            return False
        _day["pages"] += n
        return True


def _polite(url):
    """At most one request a second to the same site."""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    with _lock:
        wait = 1.0 - (time.time() - _last_hit.get(host, 0.0))
        _last_hit[host] = time.time() + max(wait, 0)
    if wait > 0:
        time.sleep(wait)


def _base_args(exe):
    # Global flags first. --obey-robots always; never --stealth or --allow-private-network.
    return [exe, "--obey-robots", "--user-agent", UA]


def fetch(url, dump="markdown", timeout=25, wait_until="load", chars=40000, run=subprocess.run):
    """One page through Obscura. Returns "" when the binary is missing, the page is blocked by robots.txt, the
    address is not public, the daily budget is spent, or anything goes wrong. Never raises."""
    exe = binary()
    if not exe or dump not in DUMPS or not _public(url):
        return ""
    key = (str(url), dump)
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1][:chars]
    if not _budget_ok():
        return ""
    _polite(url)
    argv = _base_args(exe) + ["fetch", str(url), "--dump", dump, "--timeout", str(int(timeout)),
                              "--wait-until", wait_until, "--quiet"]
    try:
        r = run(argv, capture_output=True, text=True, timeout=timeout + 15)  # noqa: S603
    except Exception:
        return ""
    if r.returncode != 0:
        return ""
    out = (r.stdout or "").strip()
    if out:
        with _lock:
            if len(_cache) > 500:
                _cache.clear()
            _cache[key] = (time.time(), out)
    return out[:chars]


def links(url, timeout=25, run=subprocess.run):
    out = fetch(url, dump="links", timeout=timeout, run=run)
    seen, found = set(), []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                row = json.loads(line)
            except ValueError:
                row = {}
            line = (row.get("href") or row.get("url") or "") if isinstance(row, dict) else ""
        href = urllib.parse.urljoin(url, line.split()[0]) if line else ""
        if href.startswith(("http://", "https://")) and href not in seen:
            seen.add(href)
            found.append(href)
    return found


def scan(urls, dump="text", concurrency=5, timeout=25, chars=20000, run=subprocess.run):
    """Many pages at once with `obscura scrape`. Returns {url: text} for the pages that answered."""
    exe = binary()
    urls = [u for u in dict.fromkeys(urls) if _public(u)][:200]
    if not exe or not urls or not _budget_ok(len(urls)):
        return {}
    # Pages are read as text with the page's own innerText (scrape takes an --eval, not --dump).
    expr = "document.body ? document.body.innerText : ''" if dump == "text" else "document.documentElement.outerHTML"
    argv = _base_args(exe) + ["scrape", *urls, "--concurrency", str(max(1, min(int(concurrency), 10))),
                              "--eval", expr, "--format", "json", "--quiet"]
    try:
        r = run(argv, capture_output=True, text=True, timeout=timeout * max(1, len(urls) // max(1, concurrency)) + 60)  # noqa: S603
    except Exception:
        return {}
    if r.returncode != 0 and not r.stdout:
        return {}
    try:
        rows = (json.loads(r.stdout or "{}") or {}).get("results") or []
    except Exception:
        return {}
    out = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        u = row.get("url") or ""
        val = row.get("eval")
        if u and isinstance(val, str) and val.strip() and not row.get("error"):
            out[u] = val.strip()[:chars]
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    if not available():
        print("Obscura isn't installed. Download it from github.com/h4ckf0r0day/obscura/releases "
              "and put it on PATH, in bin/obscura, or set OBSCURA_BIN.")
        sys.exit(1)
    print(fetch(sys.argv[1]) or "(nothing read: blocked by robots.txt, not public, or the page failed)")
