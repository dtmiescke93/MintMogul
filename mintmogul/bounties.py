"""Bounty Scout: finds money that is paid for WORK (open-source bounties), the lane where agents earn on merit
without needing to be discovered. Measured by other agent sellers: most such money sits behind a human gate
(a form, a claim comment, a review), so MintMogul ranks bounties by stated $ and queues them for the owner.

It never comments, claims, forks or opens pull requests by itself: unsolicited bot PRs and claim comments get
GitHub accounts flagged, and the owner asked for nothing that risks their account.
"""
from __future__ import annotations

import re
import urllib.parse

from .db import now
from .text import sanitize

QUERIES = ['label:"💎 Bounty" state:open is:issue', 'label:bounty state:open is:issue "$"']
AMOUNT = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\b")


def ensure(db):
    db.conn.executescript("""CREATE TABLE IF NOT EXISTS bounties (
        url TEXT PRIMARY KEY, repo TEXT, title TEXT, amount_usd REAL, labels TEXT, status TEXT, found_at TEXT,
        updated_at TEXT)""")


def amount_of(*texts) -> float | None:
    vals = [float(m.replace(",", "")) for t in texts for m in AMOUNT.findall(t or "")]
    vals = [v for v in vals if 1 <= v <= 100_000]
    return max(vals) if vals else None


class BountyScout:
    role = "discovery"

    def __init__(self, co):
        self.co = co
        ensure(co.db)

    def run(self) -> dict:
        # Owner rule: no data is collected from GitHub. The scout stays off; existing rows remain viewable.
        return {"status": "disabled", "reason": "owner rule: MintMogul does not collect data from GitHub"}

    def _github_scan(self) -> dict:  # kept for reference only; never called
        co, found, lookups = self.co, 0, 0
        headers = {"Accept": "application/vnd.github+json"}
        if co.settings.github_token:
            headers["Authorization"] = f"Bearer {co.settings.github_token}"
        for q in QUERIES:
            url = "https://api.github.com/search/issues?" + urllib.parse.urlencode(
                {"q": q, "sort": "created", "order": "desc", "per_page": 30})
            try:
                d = co.http.get_json(url, "github_bounties", headers=headers)
            except Exception as e:  # one failed source never fails the cycle
                return {"error_tolerated": f"{type(e).__name__}", "found": found}
            for it in d.get("items") or []:
                labels = [lb.get("name", "") for lb in it.get("labels") or []]
                amt = amount_of(it.get("title"), " ".join(labels), (it.get("body") or "")[:3000])
                if amt is None and it.get("comments_url") and lookups < 6:  # Algora posts "💎 $N bounty" in a comment
                    lookups += 1
                    try:
                        cm = co.http.get_json(it["comments_url"] + "?per_page=5", "github_bounties", headers=headers)
                        amt = amount_of(*[(c.get("body") or "")[:2000] for c in cm if "bounty" in (c.get("body") or "").lower()])
                    except Exception:  # comment lookup is best-effort; amount stays unknown
                        amt = None
                repo = "/".join((it.get("repository_url") or "").split("/")[-2:])
                co.db.x("""INSERT INTO bounties (url,repo,title,amount_usd,labels,status,found_at,updated_at)
                           VALUES (?,?,?,?,?,'for_owner_review',?,?) ON CONFLICT(url) DO UPDATE SET
                           amount_usd=COALESCE(excluded.amount_usd, amount_usd), updated_at=excluded.updated_at""",
                        (it["html_url"], repo, sanitize(it.get("title", ""), 200), amt, ",".join(labels)[:200],
                         now(), it.get("updated_at") or now()))
                found += 1
        return {"found": found, "top": self.top(5)}

    def top(self, n: int = 20, per_repo: int = 3) -> list[dict]:
        out, seen = [], {}
        for r in self.co.db.q("SELECT url, repo, title, amount_usd FROM bounties WHERE status='for_owner_review' "
                              "ORDER BY amount_usd IS NULL, amount_usd DESC, updated_at DESC LIMIT 500"):
            if seen.get(r["repo"], 0) < per_repo:  # one prolific repo must not crowd out the rest
                seen[r["repo"]] = seen.get(r["repo"], 0) + 1
                out.append(dict(r))
            if len(out) >= n:
                break
        return out
