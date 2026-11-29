"""Polite HTTP client: stdlib only, per-source daily quotas, robots.txt respect for
non-API pages, generic User-Agent (no owner identity leaked), bounded retries."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import UTC, datetime

USER_AGENT = "MintMogulBot/0.1 (+autonomous agent-commerce research; respects robots.txt)"


class QuotaExceeded(Exception):
    pass


class HttpError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(f"HTTP {status}: {msg}")
        self.status = status


class Http:
    def __init__(self, db=None, timeout: float = 20, daily_limit: int = 2000, per_run_limit: int = 25,
                 opener=None):
        self.db = db
        self.timeout = timeout
        self.daily_limit = daily_limit
        self.per_run_limit = per_run_limit
        self._run_calls: dict[str, int] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._open = opener or urllib.request.urlopen

    def _count(self, source: str) -> None:
        n = self._run_calls.get(source, 0)
        if n >= self.per_run_limit:
            raise QuotaExceeded(f"{source}: per-run limit {self.per_run_limit}")
        if self.db is not None:
            day = datetime.now(UTC).date().isoformat()
            r = self.db.one("SELECT COALESCE(SUM(calls),0) FROM api_usage WHERE day=?", (day,))
            if r[0] >= self.daily_limit:
                raise QuotaExceeded(f"daily API limit {self.daily_limit}")
            self.db.x("INSERT INTO api_usage(day,source,calls) VALUES(?,?,1) "
                      "ON CONFLICT(day,source) DO UPDATE SET calls=calls+1", (day, source))
        self._run_calls[source] = n + 1

    def robots_allowed(self, url: str) -> bool:
        p = urllib.parse.urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
            try:
                rp.read()
            except Exception:
                rp = None
            self._robots[base] = rp
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    def request(self, method: str, url: str, source: str, *, headers=None, body=None, check_robots=False,
                retries: int = 2) -> tuple[int, dict, bytes]:
        local_ok = url.startswith("http://127.0.0.1") or (
            source in ("ollama", "media3d", "colibri")
            and url.split("/")[2].split(":")[0] in ("localhost", "ollama", "media3d", "colibri"))
        if not url.startswith("https://") and not local_ok:
            raise ValueError("only https URLs are allowed")
        host = url.split("/")[2].split(":")[0].lower() if "://" in url else ""
        if host == "github.com" or host.endswith((".github.com", ".githubusercontent.com")):
            # owner rule: MintMogul never collects data from GitHub (no search API, no raw files, no scraping)
            raise PermissionError("GitHub data access is disabled by the owner")
        if check_robots and not self.robots_allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        self._count(source)
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        last = None
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, data=data, method=method, headers=h)  # noqa: S310 (https enforced above)
            try:
                with self._open(req, timeout=self.timeout) as resp:
                    return resp.status, dict(resp.headers), resp.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(min(2 ** attempt, 8))
                    last = e
                    continue
                raise HttpError(e.code, e.read()[:300].decode(errors="replace")) from e
            except (urllib.error.URLError, TimeoutError) as e:
                last = e
                if attempt < retries:
                    time.sleep(min(2 ** attempt, 8))
                    continue
        raise HttpError(0, f"network failure: {last}")

    def get_json(self, url: str, source: str, **kw):
        status, _, raw = self.request("GET", url, source, **kw)
        return json.loads(raw)

    def post_json(self, url: str, source: str, payload: dict, **kw):
        status, _, raw = self.request("POST", url, source, body=payload, **kw)
        return json.loads(raw)
