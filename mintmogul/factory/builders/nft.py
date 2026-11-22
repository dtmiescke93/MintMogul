"""Digital collectibles: original, deterministic generative SVG art with ERC-721 metadata.

Minting is controlled by policy (nft_minting=false by default). This builder NEVER mints; it
records minting_status='not_minted' and validation fails if a package claims otherwise without
an on-chain token reference."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .. import Builder, GateResult, ProductSpec

PALETTES = [("#0b132b", "#5bc0be", "#f4d35e"), ("#1b1b1e", "#d8315b", "#fffaff"), ("#22223b", "#c9ada7", "#f2e9e4"),
            ("#03045e", "#00b4d8", "#caf0f8"), ("#2b2d42", "#ef233c", "#edf2f4")]


def glyph_svg(seed: str) -> tuple[str, dict]:
    h = hashlib.sha256(seed.encode()).digest()
    bg, fg, accent = PALETTES[h[0] % len(PALETTES)]
    cells = []
    n = 5
    for y in range(n):
        for x in range((n + 1) // 2):
            if h[1 + y * 3 + x] % 2:
                for xx in {x, n - 1 - x}:
                    color = accent if h[20 + (y + xx) % 10] % 5 == 0 else fg
                    cells.append(f'<rect x="{40 + xx * 44}" y="{40 + y * 44}" width="40" height="40" rx="6" fill="{color}"/>')
    ring = h[30] % 3
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300"><rect width="300" height="300" fill="{bg}"/>'
           + "".join(cells)
           + (f'<circle cx="150" cy="150" r="140" fill="none" stroke="{accent}" stroke-width="{2 + ring * 2}"/>' if ring else "")
           + "</svg>")
    traits = {"palette": PALETTES.index((bg, fg, accent)), "density": len(cells), "ring": ring}
    return svg, traits


class NftCollectionBuilder(Builder):
    product_type = "nft_collection"
    keywords = frozenset({"nft", "collectible", "art", "erc721", "mint", "pfp"})
    unit_cost_usd = 0.0
    support_burden = 0.2
    default_price = 2.0

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        size = int(spec.extra.get("size", 16))
        (out / "images").mkdir()
        (out / "metadata").mkdir()
        for i in range(size):
            svg, traits = glyph_svg(f"{spec.slug}:{i}")
            (out / "images" / f"{i}.svg").write_text(svg)
            meta = {"name": f"{spec.name} #{i}", "description": spec.description, "image": f"images/{i}.svg",
                    "attributes": [{"trait_type": k, "value": v} for k, v in traits.items()]}
            (out / "metadata" / f"{i}.json").write_text(json.dumps(meta, indent=2))
        (out / "collection.json").write_text(json.dumps({
            "name": spec.name, "symbol": spec.extra.get("symbol", "MMG"), "size": size, "standard": "ERC-721",
            "creator": "MintMogul", "rights": "Original generative work created by MintMogul; no third-party IP. "
                                              "Buyer receives the licence in LICENSE.",
            "minting_status": "not_minted", "chain": None, "contract": None, "token_ids": []}, indent=2))
        (out / "README.md").write_text(f"# {spec.name}\n\n{spec.description}\n\n**Buyer problem:** {spec.buyer_problem}\n\n"
                                       f"{size} original, deterministic generative SVG glyphs with ERC-721 metadata "
                                       "(`metadata/<id>.json`, `images/<id>.svg`) and `collection.json`.\n\n"
                                       "**Minting status: NOT MINTED.** These are off-chain assets plus metadata, ready to mint "
                                       "if the owner enables minting. No on-chain ownership exists yet.\n\n## Known limitations\n"
                                       + "\n".join(f"- {x}" for x in spec.known_limitations) + "\n")

    def usage(self, spec):
        return "Upload images/ and metadata/ to IPFS/Arweave, then mint with any ERC-721 contract (not done by MintMogul)."

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        col = json.loads((out / "collection.json").read_text())
        metas = sorted((out / "metadata").glob("*.json"))
        bad = []
        for m in metas:
            d = json.loads(m.read_text())
            if not all(k in d for k in ("name", "description", "image", "attributes")) or not (out / d["image"]).exists():
                bad.append(m.name)
        minted_claim_ok = col["minting_status"] == "not_minted" or (col.get("contract") and col.get("token_ids"))
        return [
            GateResult("nft_metadata_valid", bool(metas) and not bad and len(metas) == col["size"], True, f"bad={bad}", 2.0),
            GateResult("nft_rights_declared", "rights" in col and "third-party" in col["rights"], True, col.get("rights", "")[:80]),
            GateResult("nft_minting_status_truthful", bool(minted_claim_ok), True, col["minting_status"]),
            GateResult("nft_collection_info", all(col.get(k) for k in ("name", "symbol", "standard")), True, "ok"),
        ]
