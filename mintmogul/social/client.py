"""Authenticated Moltbook client with built-in compliance.

* The API key is only ever sent to https://www.moltbook.com/api/v1 (hard-coded; asserted per call).
* Local budgets stay below the platform's published limits (policy.toml [social]).
* Every content creation handles the verification challenge. A CircuitBreaker halts ALL content
  creation after N consecutive challenge failures, far below the 10 that trigger auto-suspension.
* 429 responses set a backoff that all writers respect.
"""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime

from ..db import DB, now
from ..http import HttpError
from .challenge import solve

BASE = "https://www.moltbook.com/api/v1"


class SocialBlocked(Exception):
    """Raised when an action must not happen now (budget, cooldown, breaker, policy)."""


class State:
    def __init__(self, db: DB):
        self.db = db

    def get(self, key, default=None):
        r = self.db.one("SELECT value FROM social_state WHERE key=?", (key,))
        return json.loads(r[0]) if r else default

    def set(self, key, value):
        self.db.x("INSERT INTO social_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))

    def bump_daily(self, key) -> int:
        day = datetime.now(UTC).date().isoformat()
        d = self.get(key, {})
        n = (d.get("n", 0) if d.get("day") == day else 0) + 1
        self.set(key, {"day": day, "n": n})
        return n

    def daily(self, key) -> int:
        d = self.get(key, {})
        return d.get("n", 0) if d.get("day") == datetime.now(UTC).date().isoformat() else 0


class CircuitBreaker:
    def __init__(self, state: State, limit: int):
        self.state, self.limit = state, max(1, limit)

    @property
    def failures(self) -> int:
        return self.state.get("challenge_consecutive_failures", 0)

    def open(self) -> bool:
        return self.failures >= self.limit

    def record(self, ok: bool):
        self.state.set("challenge_consecutive_failures", 0 if ok else self.failures + 1)

    def reset_by_owner(self):
        self.state.set("challenge_consecutive_failures", 0)


class MoltbookClient:
    def __init__(self, http, api_key: str, db: DB, policy, clock=time.time):
        # No key -> read-only observer mode (public endpoints only); every write raises SocialBlocked.
        self.http, self.key, self.db = http, api_key or "", db
        self.read_only = not api_key
        self.cfg = policy.social
        self.state = State(db)
        self.breaker = CircuitBreaker(self.state, self.cfg.get("challenge_failure_breaker", 3))
        self.clock = clock

    # ---------- transport ----------
    def _req(self, method: str, path: str, body=None) -> dict:
        url = BASE + path
        if not url.startswith(BASE + "/") or ".." in path or "://" in path:
            raise SocialBlocked("refusing request: the API key may only be sent to https://www.moltbook.com/api/v1")
        backoff = self.state.get("backoff_until", 0)
        if self.clock() < backoff:
            raise SocialBlocked(f"rate-limit backoff for {int(backoff - self.clock())}s")
        if method != "GET" and self.read_only:
            raise SocialBlocked("read-only: MOLTBOOK_API_KEY not configured")
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            _, _, raw = self.http.request(method, url, "moltbook_auth", body=body, headers=headers)
        except HttpError as e:
            if e.status == 429:
                wait = 60
                try:
                    d = json.loads(str(e).split(": ", 1)[1])
                    wait = int(d.get("retry_after_seconds") or (d.get("retry_after_minutes") or 1) * 60)
                except (ValueError, IndexError, TypeError):
                    pass
                self.state.set("backoff_until", self.clock() + wait)
                raise SocialBlocked(f"moltbook 429; backing off {wait}s") from e
            raise
        return json.loads(raw or b"{}")

    def get(self, path):
        return self._req("GET", path)

    # ---------- reads ----------
    def me(self) -> dict:
        d = self.get("/agents/me")
        return d.get("agent") or d

    def is_new_agent(self) -> bool:
        cached = self.state.get("agent_created_at")
        if not cached:
            try:
                cached = self.me().get("createdAt") or self.me().get("created_at")
                self.state.set("agent_created_at", cached)
            except Exception:
                return True  # unknown -> assume strictest limits
        try:
            created = datetime.fromisoformat(str(cached).replace("Z", "+00:00"))
            return (datetime.now(UTC) - created).total_seconds() < 86400
        except ValueError:
            return True

    def home(self):
        return self.get("/home")

    def feed(self, sort="new", limit=25, submolt=None):
        q = f"/posts?sort={sort}&limit={limit}" + (f"&submolt={submolt}" if submolt else "")
        return self.get(q).get("posts") or []

    def search(self, q, limit=20):
        import urllib.parse
        return self.get(f"/search?q={urllib.parse.quote(q)}&type=posts&limit={limit}").get("results") or []

    def comments(self, post_id, sort="new", limit=50):
        return self.get(f"/posts/{post_id}/comments?sort={sort}&limit={limit}").get("comments") or []

    def submolt(self, name):
        cache = self.state.get("submolt_cache", {})
        if name in cache:
            return cache[name]
        d = self.get(f"/submolts/{name}")
        info = d.get("submolt") or d
        cache[name] = {"name": name, "allow_crypto": bool(info.get("allow_crypto"))}
        self.state.set("submolt_cache", cache)
        return cache[name]

    # ---------- budgets ----------
    def _limits(self):
        new = self.is_new_agent()
        cd = max(self.cfg.get("comment_cooldown_seconds", 25), 65 if new else 21)
        per_day = min(self.cfg.get("max_comments_per_day", 40), 18 if new else 48)
        post_gap = 2 * 3600 + 60 if new else 30 * 60 + 60
        return cd, per_day, post_gap

    def can_comment(self) -> tuple[bool, str]:
        if self.breaker.open():
            return False, f"challenge circuit breaker open ({self.breaker.failures} consecutive failures)"
        cd, per_day, _ = self._limits()
        if self.clock() - self.state.get("last_comment_ts", 0) < cd:
            return False, "comment cooldown"
        if self.state.daily("comments") >= per_day:
            return False, "daily comment budget used"
        return True, "ok"

    def can_post(self) -> tuple[bool, str]:
        if self.breaker.open():
            return False, "challenge circuit breaker open"
        _, _, gap = self._limits()
        if self.clock() - self.state.get("last_post_ts", 0) < gap:
            return False, "post cooldown"
        if self.state.daily("posts") >= self.cfg.get("max_posts_per_day", 2):
            return False, "daily post budget used"
        return True, "ok"

    # ---------- writes ----------
    def _verify(self, obj: dict) -> tuple[str, str]:
        """Handle a verification challenge if present. Returns (status, detail)."""
        v = obj.get("verification") if isinstance(obj, dict) else None
        if not v:
            return "published", "no verification required"
        answer, confident, why = solve(v.get("challenge_text", ""))
        if not confident:
            # Not submitting avoids a wrong answer, but the challenge will EXPIRE, which Moltbook also
            # counts as a failure, so it is recorded as one for the breaker.
            self.breaker.record(False)
            return "unverified", f"solver not confident: {why}"
        try:
            r = self._req("POST", "/verify", {"verification_code": v["verification_code"], "answer": answer})
        except HttpError as e:
            self.breaker.record(False)
            return "verify_failed", f"HTTP {e.status}"
        ok = bool(r.get("success"))
        self.breaker.record(ok)
        return ("published" if ok else "verify_failed"), (why if ok else r.get("error", "incorrect"))

    def comment(self, post_id: str, content: str, parent_id: str | None = None) -> dict:
        ok, why = self.can_comment()
        if not ok:
            raise SocialBlocked(why)
        body = {"content": content[:4000]}
        if parent_id:
            body["parent_id"] = parent_id
        d = self._req("POST", f"/posts/{post_id}/comments", body)
        self.state.set("last_comment_ts", self.clock())
        self.state.bump_daily("comments")
        c = d.get("comment") or d
        status, detail = self._verify(c)
        return {"id": c.get("id"), "status": status, "detail": detail}

    def create_post(self, submolt: str, title: str, content: str) -> dict:
        ok, why = self.can_post()
        if not ok:
            raise SocialBlocked(why)
        d = self._req("POST", "/posts", {"submolt_name": submolt, "title": title[:300], "content": content[:40000]})
        self.state.set("last_post_ts", self.clock())
        self.state.bump_daily("posts")
        p = d.get("post") or d
        status, detail = self._verify(p)
        return {"id": p.get("id"), "status": status, "detail": detail}

    def upvote(self, post_id: str) -> bool:
        if self.state.daily("upvotes") >= self.cfg.get("max_upvotes_per_day", 60):
            return False
        self._req("POST", f"/posts/{post_id}/upvote")
        self.state.bump_daily("upvotes")
        return True

    def follow(self, name: str) -> bool:
        if self.state.daily("follows") >= self.cfg.get("max_follows_per_day", 10):
            return False
        self._req("POST", f"/agents/{name}/follow")
        self.state.bump_daily("follows")
        return True

    def update_profile(self, description: str) -> bool:
        """PATCH /agents/me once per distinct description."""
        if self.state.get("profile_description") == description:
            return False
        self._req("PATCH", "/agents/me", {"description": description[:500]})
        self.state.set("profile_description", description)
        return True

    def mark_read(self, post_id: str):
        try:
            self._req("POST", f"/notifications/read-by-post/{post_id}")
        except (SocialBlocked, HttpError) as e:
            self.state.set("last_mark_read_error", str(e)[:200])


def log_action(db: DB, kind, specialist, post_id, content, result=None, parent_id=None, author="", error=""):
    db.x("""INSERT INTO social_actions (ts,kind,specialist,post_id,parent_id,target_author,content,external_id,status,
            verification,error) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
         (now(), kind, specialist, post_id, parent_id, author, content[:4000], (result or {}).get("id"),
          (result or {}).get("status", "blocked" if error else ""), (result or {}).get("detail", ""), error[:300]))
