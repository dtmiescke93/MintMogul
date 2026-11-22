"""3D asset collections (game-ready GLB models + ERC-721 metadata) from a FREE self-hosted open-source generator.

Generator: any HTTP server that wraps an open-source image/text-to-3D model and returns a binary glTF (.glb):
    POST {MEDIA3D_URL}/generate  {"prompt": "...", "seed": 7}  ->  200, body = GLB bytes
Recommended models (open weights, commercial use allowed per their repos; verify before shipping):
    TRELLIS.2 (Microsoft, MIT): best open quality, native PBR, needs a GPU
    TripoSR (Stability/Tripo, MIT): lightest, runs on 6-8 GB VRAM
A paid hosted generator (e.g. Hitem3D via fal.ai, roughly $0.60-$3.60 per model) is deliberately NOT wired in:
MintMogul runs with `zero_spend_mode = true`.

Every model is validated before packaging (real glTF 2.0 binary, parseable JSON chunk, at least one mesh, size
bounds), every token gets ERC-721 metadata (animation_url -> GLB), and the collection states minting_status =
not_minted. Nothing is minted: NFT minting stays off in policy.
"""
from __future__ import annotations

import json
import os
import re
import struct
from pathlib import Path

from .. import Builder, GateResult, ProductSpec

MAX_GLB = 25 * 1024 * 1024
LOCAL = re.compile(r"^(https://|http://(127\.0\.0\.1|localhost|media3d)(:\d+)?(/|$))")


def validate_glb(data: bytes) -> tuple[bool, str, dict]:
    """Structural check of a binary glTF 2.0 file."""
    if len(data) < 20:
        return False, "too small", {}
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        return False, "not a glTF 2.0 binary", {}
    if length != len(data) or length > MAX_GLB:
        return False, f"declared length {length} != actual {len(data)} or too large", {}
    clen, ctype = struct.unpack_from("<II", data, 12)
    if ctype != 0x4E4F534A or 20 + clen > len(data):
        return False, "first chunk is not JSON", {}
    try:
        doc = json.loads(data[20:20 + clen].decode("utf-8").rstrip(" \x00"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, "JSON chunk does not parse", {}
    if (doc.get("asset") or {}).get("version") != "2.0":
        return False, "asset.version must be 2.0", {}
    meshes = doc.get("meshes") or []
    if not meshes or not any(m.get("primitives") for m in meshes):
        return False, "no mesh primitives", {}
    return True, "ok", {"meshes": len(meshes), "materials": len(doc.get("materials") or []), "bytes": len(data)}


class SelfHostedGenerator:
    """Free: talks to your own TRELLIS.2 / TripoSR server."""
    name = "self_hosted"

    def __init__(self, url: str | None = None, http=None, model: str | None = None):
        self.url = (url or os.environ.get("MEDIA3D_URL", "")).rstrip("/")
        self.model = model or os.environ.get("MEDIA3D_MODEL", "TRELLIS.2 (MIT)")
        self.http = http

    def available(self) -> tuple[bool, str]:
        if not self.url:
            return False, "MEDIA3D_URL not set (run a free TRELLIS.2/TripoSR server; see docs/MEDIA3D.md)"
        if not LOCAL.match(self.url):
            return False, "MEDIA3D_URL must be https or a local/compose host"
        return True, "ok"

    def generate(self, prompt: str, seed: int) -> bytes:
        ok, why = self.available()
        if not ok:
            raise RuntimeError(why)
        status, _, raw = self.http.request("POST", self.url + "/generate", "media3d",
                                           body={"prompt": prompt[:500], "seed": seed},
                                           headers={"Accept": "model/gltf-binary"})
        return raw


class Model3DCollectionBuilder(Builder):
    product_type = "model3d_collection"
    keywords = frozenset({"3d", "glb", "gltf", "mesh", "model", "asset", "nft", "collectible", "game", "avatar"})
    unit_cost_usd = 0.0
    build_cost_usd = 0.0   # free self-hosted generator
    support_burden = 0.3
    default_price = 5.0

    def __init__(self, generator=None):
        self.generator = generator

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        gen = self.generator or ctx.get("media3d") or SelfHostedGenerator(http=ctx.get("http"))
        ok, why = gen.available()
        if not ok:
            raise RuntimeError(why)
        prompts = [str(p)[:300] for p in spec.extra.get("prompts", [])][:50]
        if not prompts:
            raise RuntimeError("collection needs at least one prompt")
        (out / "models").mkdir()
        (out / "metadata").mkdir()
        report = []
        for i, prompt in enumerate(prompts):
            data = gen.generate(prompt, seed=i)
            okg, why, info = validate_glb(data)
            report.append({"id": i, "valid": okg, "reason": why, **info})
            if okg:
                (out / "models" / f"{i}.glb").write_bytes(data)
                (out / "metadata" / f"{i}.json").write_text(json.dumps({
                    "name": f"{spec.name} #{i}", "description": f"{spec.description} Prompt: {prompt}",
                    "animation_url": f"models/{i}.glb",
                    "attributes": [{"trait_type": "generator", "value": gen.model},
                                   {"trait_type": "seed", "value": i},
                                   {"trait_type": "meshes", "value": info["meshes"]}]}, indent=2))
        (out / "generation_report.json").write_text(json.dumps(report, indent=2))
        (out / "collection.json").write_text(json.dumps({
            "name": spec.name, "symbol": spec.extra.get("symbol", "MM3D"), "standard": "ERC-721",
            "size": sum(r["valid"] for r in report), "creator": "MintMogul", "minting_status": "not_minted",
            "contract": None, "token_ids": [],
            "rights": f"AI-generated with {gen.model} from MintMogul's own prompts; no third-party IP. "
                      "Buyer receives the licence in LICENSE. Check the generator model's licence before resale."},
            indent=2))
        (out / "README.md").write_text(
            f"# {spec.name}\n\n{spec.description}\n\n**Buyer problem:** {spec.buyer_problem}\n\n"
            f"{sum(r['valid'] for r in report)} game-ready 3D models (`models/<id>.glb`, glTF 2.0) with ERC-721 metadata "
            "(`metadata/<id>.json`, `animation_url` points to the model) and `collection.json`.\n\n"
            "**Minting status: NOT MINTED.** These are off-chain files, ready to upload and mint if the owner enables "
            "minting.\n\n## Usage\nLoad the GLB files in any glTF viewer or engine (Blender, three.js, Unity, Godot).\n\n"
            "## Known limitations\n" + "\n".join(f"- {x}" for x in spec.known_limitations) + "\n")

    def usage(self, spec):
        return "Open models/<id>.glb in Blender, three.js, Unity or Godot; metadata/<id>.json is ERC-721 metadata."

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        report = json.loads((out / "generation_report.json").read_text())
        col = json.loads((out / "collection.json").read_text())
        glbs = sorted((out / "models").glob("*.glb"))
        bad = [g.name for g in glbs if not validate_glb(g.read_bytes())[0]]
        meta_ok = all((out / "metadata" / f"{g.stem}.json").exists() for g in glbs)
        valid_share = (sum(r["valid"] for r in report) / len(report)) if report else 0
        return [
            GateResult("model3d_files_valid", bool(glbs) and not bad, True, f"{len(glbs)} models, bad={bad}", 2.0),
            GateResult("model3d_generation_yield", valid_share >= 0.8, True, f"{valid_share:.0%} of prompts produced valid GLB"),
            GateResult("model3d_metadata", meta_ok and col["size"] == len(glbs), True, "metadata per model"),
            GateResult("nft_minting_status_truthful", col["minting_status"] == "not_minted" or bool(col.get("contract")),
                       True, col["minting_status"]),
            GateResult("nft_rights_declared", "third-party" in col.get("rights", ""), True, col.get("rights", "")[:80]),
        ]
