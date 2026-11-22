"""Trend intelligence for creative products (NFT / 3D collections).

Source: CoinGecko's public trending endpoint (free, no key), which includes trending NFT collections with 24h floor
change and volume, plus trending market categories. Trends become `trend` signals in the demand engine.

The creative director turns trends into ORIGINAL work. Trending collections are other people's brands and IP,
so their names, symbols and characters are never used. Only generic motifs (penguin, mushroom, robot...) that appear
in several trending names, or in a strongly rising one, become themes, and prompts pass an IP filter.
"""
from __future__ import annotations

import json
import re

from .discovery import Adapter, Signal

COINGECKO_TRENDING = "https://api.coingecko.com/api/v3/search/trending"

# Generic motifs MintMogul may draw from. Brand-like words (pudgy, pepe, doge, bored...) are deliberately absent.
MOTIFS = {
    "penguin": ["penguin"], "ape": ["ape", "monkey", "chimp"], "cat": ["cat", "kitty", "feline"],
    "dog": ["dog", "puppy"], "frog": ["frog", "toad"], "mushroom": ["mushroom", "shroom"],
    "robot": ["robot", "bot", "mech", "android"], "dragon": ["dragon", "wyrm"], "wizard": ["wizard", "mage", "witch"],
    "alien": ["alien", "ufo"], "skull": ["skull", "skeleton"], "punk": ["punk"], "pixel": ["pixel", "8bit"],
    "bear": ["bear"], "owl": ["owl"], "fox": ["fox"], "samurai": ["samurai", "ninja", "ronin"], "angel": ["angel"],
    "demon": ["demon", "devil"], "car": ["car", "racer"], "planet": ["planet", "galaxy", "space", "cosmic"],
}


class CoinGeckoTrends(Adapter):
    name = "coingecko_trends"
    kind = "market_trends"
    reliability = 0.7

    def fetch(self) -> list[Signal]:
        d = self.http.get_json(COINGECKO_TRENDING, self.name)
        out = []
        for n in d.get("nfts") or []:
            chg = float(n.get("floor_price_24h_percentage_change") or 0)
            vol = (n.get("data") or {}).get("h24_volume", "")
            out.append(Signal(self.name, f"nft:{n.get('id')}", f"https://www.coingecko.com/en/nft/{n.get('id')}",
                              n.get("name", ""), f"Trending NFT collection; 24h floor change {chg:.1f}%; volume {vol}",
                              author="coingecko", signal_type="trend",
                              metrics={"kind": "nft_collection", "name": n.get("name"), "symbol": n.get("symbol"),
                                       "floor_change_24h": chg, "volume_24h": vol}))
        for c in d.get("categories") or []:
            out.append(Signal(self.name, f"cat:{c.get('id')}", "https://www.coingecko.com/en/categories",
                              c.get("name", ""), "Trending market category", author="coingecko", signal_type="trend",
                              metrics={"kind": "category", "name": c.get("name")}))
        return out


def motif_of(name: str) -> str | None:
    low = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    for motif, words in MOTIFS.items():
        if any(re.search(rf"\b{w}(s|es)?\b", low) for w in words):  # whole words only ("cat" != "application")
            return motif
    return None


def hot_motifs(db, min_score: float = 2.0) -> list[dict]:
    """Score motifs from current NFT trends: each trending collection adds 1, plus 1 per +20% floor move."""
    scores, blocked = {}, set()
    for r in db.q("SELECT title, metrics FROM signals WHERE source='coingecko_trends' ORDER BY id DESC LIMIT 60"):
        m = json.loads(r["metrics"] or "{}")
        if m.get("kind") != "nft_collection":
            continue
        for w in re.findall(r"[a-z0-9]+", (m.get("name") or "").lower()) + [str(m.get("symbol") or "").lower()]:
            if len(w) > 2:
                blocked.add(w)
        motif = motif_of(m.get("name", ""))
        if motif:
            s = scores.setdefault(motif, {"motif": motif, "score": 0.0, "examples": 0})
            s["score"] += 1 + max(0.0, float(m.get("floor_change_24h") or 0)) / 20
            s["examples"] += 1
    # Every other trend source (3D, social, search, news, music...) adds 0.5 per distinct source mentioning a motif:
    # agreement across independent sources is what makes a motif hot.
    since_rows = db.q("SELECT source, title, body FROM signals WHERE signal_type='trend' AND source!='coingecko_trends' "
                      "ORDER BY id DESC LIMIT 600")
    seen_pairs = set()
    for r in since_rows:
        motif = motif_of(f"{r['title']} {r['body']}")
        if motif and (motif, r["source"]) not in seen_pairs:
            seen_pairs.add((motif, r["source"]))
            s = scores.setdefault(motif, {"motif": motif, "score": 0.0, "examples": 0})
            s["score"] += 0.5
            s["examples"] += 1
            s.setdefault("sources", set()).add(r["source"])
    for v in scores.values():
        v["sources"] = sorted(v.get("sources", set()))
    generic = {w for words in MOTIFS.values() for w in words} | set(MOTIFS)
    out = [dict(v, blocked_terms=sorted(blocked - generic)) for v in scores.values() if v["score"] >= min_score]
    return sorted(out, key=lambda v: -v["score"])


def original_prompts(motif: str, blocked_terms: list[str]) -> list[str]:
    styles = ("low-poly", "stylized toy", "cyberpunk", "watercolor-inspired", "voxel", "minimal geometric")
    prompts = [f"original {s} {motif} character, full body, game-ready, clean topology" for s in styles]
    return [p for p in prompts if not ip_violation(p, blocked_terms)]


def ip_violation(text: str, blocked_terms: list[str]) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{re.escape(t)}\b", low) for t in blocked_terms if t)
