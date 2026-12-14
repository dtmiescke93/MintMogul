"""Product factory: modular builders -> QA gates (with auto-fix + retest) -> deterministic
package -> versioned storage -> priced product record.

Adding a new product type = add a Builder subclass and register it. Nothing else changes.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..db import DB, dumps, now
from .licenses import license_text

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
REQUIRED_MANIFEST = ["name", "slug", "version", "category", "product_type", "description", "buyer_problem",
                     "license", "delivery_formats", "usage", "known_limitations", "files", "price_usd",
                     "validation", "experimental"]


@dataclass
class ProductSpec:
    name: str
    slug: str
    version: str
    product_type: str
    category: str
    buyer_problem: str
    description: str
    license: str = "MintMogul-Commercial-1.0"
    delivery_formats: list = field(default_factory=lambda: ["download"])
    dependencies: list = field(default_factory=list)
    known_limitations: list = field(default_factory=list)
    claims: list = field(default_factory=list)
    demand_terms: list = field(default_factory=list)
    usage_example: str = ""
    api_example: dict | None = None
    module: str = ""
    api_handler: str = ""
    source_dir: str = ""
    experimental_reason: str = ""
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        from ..text import stem
        self.demand_terms = [stem(t.lower()) for t in self.demand_terms]

    @classmethod
    def from_json(cls, path: Path) -> "ProductSpec":
        d = json.loads(path.read_text())
        known = set(cls.__dataclass_fields__)
        spec = cls(**{k: v for k, v in d.items() if k in known})
        spec.source_dir = str(path.parent)
        return spec

    @classmethod
    def from_toml(cls, path: Path) -> "ProductSpec":
        d = tomllib.loads(path.read_text())
        known = {f for f in cls.__dataclass_fields__}
        extra = {k: v for k, v in d.items() if k not in known}
        spec = cls(**{k: v for k, v in d.items() if k in known}, extra=extra)
        spec.source_dir = str(path.parent)
        return spec


@dataclass
class GateResult:
    gate: str
    passed: bool
    critical: bool
    detail: str = ""
    weight: float = 1.0


class Builder:
    product_type = "base"
    keywords: frozenset = frozenset()
    unit_cost_usd = 0.001      # marginal cost to deliver one unit (compute/bandwidth)
    build_cost_usd = 0.0       # cash cost to build (0 with free-tier compute)
    support_burden = 0.2       # 0..1 expected support load
    default_price = 1.0
    automatic = True           # can build without human-written source

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        raise NotImplementedError

    def validate(self, spec: ProductSpec, out: Path, ctx: dict) -> list[GateResult]:
        return []

    def usage(self, spec: ProductSpec) -> str:
        return spec.usage_example.strip()


class Registry:
    def __init__(self):
        self.builders: dict[str, Builder] = {}
        self.catalog_specs: list[ProductSpec] = []

    def register(self, b: Builder) -> None:
        self.builders[b.product_type] = b

    def get(self, t: str) -> Builder:
        if t not in self.builders:
            raise KeyError(f"no builder registered for product_type '{t}'")
        return self.builders[t]

    def load_catalog(self, root: Path = CATALOG) -> list[ProductSpec]:
        self.catalog_specs = [ProductSpec.from_toml(p) for p in sorted(root.glob("*/product.toml"))]
        return self.catalog_specs

    def load_generated(self, data_dir: Path) -> list[ProductSpec]:
        """Products MintMogul created on demand (composer / LLM builder) live in data_dir/generated."""
        have = {s.slug for s in self.catalog_specs}
        for p in sorted((Path(data_dir) / "generated").glob("*/product.json")):
            try:
                spec = ProductSpec.from_json(p)
            except (ValueError, TypeError, json.JSONDecodeError):
                continue
            if spec.slug not in have:
                self.catalog_specs.append(spec)
                have.add(spec.slug)
        return self.catalog_specs

    def best_for(self, terms: list[str]):
        """Return a builder-like match for an opportunity's terms: a catalog product whose demand
        terms overlap, else an automatic builder whose keywords overlap, else None."""
        s = set(terms)
        best, n = None, 1
        for spec in self.catalog_specs:
            k = len(s & set(spec.demand_terms))
            if k > n:
                best, n = self.builders.get(spec.product_type), k
        if best:
            return best
        for b in self.builders.values():
            if b.automatic and len(s & b.keywords) >= 2:
                return b
        return None

    def spec_for_terms(self, terms: list[str]) -> ProductSpec | None:
        s = set(terms)
        scored = sorted(((len(s & set(sp.demand_terms)), sp) for sp in self.catalog_specs), key=lambda x: -x[0])
        return scored[0][1] if scored and scored[0][0] >= 2 else None


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def deterministic_zip(src: Path, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc") \
                    and ".pytest_cache" not in p.parts:
                zi = zipfile.ZipInfo(str(p.relative_to(src)), date_time=(2020, 1, 1, 0, 0, 0))
                zi.external_attr = 0o644 << 16
                z.writestr(zi, p.read_bytes(), zipfile.ZIP_DEFLATED)
    return sha256_file(dest)


def bump_patch(v: str) -> str:
    parts = v.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


class Factory:
    def __init__(self, db: DB, settings, registry: Registry, qa, pricing, guard, agent: str = "builder"):
        self.db, self.settings, self.registry, self.qa, self.pricing, self.guard = db, settings, registry, qa, pricing, guard
        self.agent = agent

    def build(self, spec: ProductSpec, ctx: dict | None = None, opportunity: dict | None = None) -> dict:
        ctx = ctx or {}
        self.guard.require(self.agent, "build_product", spec.slug, product_type=spec.product_type)
        builder = self.registry.get(spec.product_type)
        work = self.settings.data_dir / "build" / spec.slug
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        builder.build(spec, work, ctx)
        (work / "LICENSE").write_text(license_text(spec.license, spec.name))

        price, pricing_note = self.pricing.price(spec, builder, opportunity)
        experimental = bool(spec.experimental_reason) or not opportunity or \
            opportunity.get("evidence_level") == "prediction"
        manifest = self._manifest(spec, builder, work, price, experimental, opportunity, pricing_note)
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))

        self.guard.require("qa", "validate_product", spec.slug)
        results = self.qa.run(spec, builder, work, ctx)
        if not self.qa.accept(results):
            fixed = self.qa.autofix(spec, builder, work, results)
            if fixed:
                manifest = self._manifest(spec, builder, work, price, experimental, opportunity, pricing_note)
                (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
                results = self.qa.run(spec, builder, work, ctx)
        score = self.qa.score(results)
        accepted = self.qa.accept(results)
        review = [r for r in results if r.gate.startswith("licensing") and not r.passed and not r.critical]
        status = "rejected" if not accepted else ("needs_owner_review" if review else "validated")
        if status == "validated" and spec.extra.get("requires_owner_review"):
            approved = self.db.one("SELECT 1 FROM approvals WHERE action='approve_product' AND status='approved' "
                                   "AND payload LIKE ?", (f'%"slug": "{spec.slug}"%',))
            if not approved:
                status = "needs_owner_review"  # LLM-built: a human looks before anything is listed
        validation = {"score": score, "accepted": accepted, "gates": [r.__dict__ for r in results],
                      "validated_at": now()}
        manifest["validation"] = {"score": score, "status": status,
                                  "gates_passed": sum(r.passed for r in results), "gates_total": len(results)}
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))

        # versioning: same version + different content => bump patch
        version = spec.version
        tmp_zip = self.settings.data_dir / "build" / f"{spec.slug}.zip"
        digest = deterministic_zip(work, tmp_zip)
        while True:
            row = self.db.one("SELECT sha256 FROM products WHERE slug=? AND version=?", (spec.slug, version))
            if row is None or row["sha256"] == digest:
                break
            version = bump_patch(version)
            manifest["version"] = version
            (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
            digest = deterministic_zip(work, tmp_zip)
        final = self.settings.products_dir / spec.slug / version / f"{spec.slug}-{version}.zip"
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp_zip, final)
        shutil.copyfile(work / "manifest.json", final.parent / "manifest.json")
        (final.parent / "validation.json").write_text(json.dumps(validation, indent=2, default=str))

        existing = self.db.one("SELECT id FROM products WHERE slug=? AND version=?", (spec.slug, version))
        vals = (manifest["name"], spec.category, spec.product_type, status,
                opportunity.get("id") if opportunity else None, dumps(manifest), str(final), digest, price,
                builder.unit_cost_usd, score, dumps(validation), int(experimental))
        if existing:
            self.db.x("""UPDATE products SET name=?,category=?,product_type=?,status=?,opportunity_id=?,manifest=?,
                         package_path=?,sha256=?,price_usd=?,unit_cost_usd=?,quality_score=?,validation=?,experimental=?
                         WHERE id=?""", (*vals, existing["id"]))
            pid = existing["id"]
        else:
            pid = self.db.x("""INSERT INTO products (name,category,product_type,status,opportunity_id,manifest,package_path,
                               sha256,price_usd,unit_cost_usd,quality_score,validation,experimental,slug,version,created_at)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*vals, spec.slug, version, now()))
        self.guard.audit(self.agent, "product_built", f"{spec.slug}@{version}", True, status=status, score=score)
        # instant cleanup: the scratch build folder and temp zip are finished with (the package was copied out),
        # and an older version this one replaces loses its package file unless someone bought it
        shutil.rmtree(work, ignore_errors=True)
        tmp_zip.unlink(missing_ok=True)
        try:
            from ..janitor import sweep_slug_packages
            sweep_slug_packages(self.db, self.settings.data_dir, spec.slug)
        except Exception:  # cleanup must never fail a build
            self.guard.audit(self.agent, "cleanup_skipped", spec.slug, False)
        return {"id": pid, "slug": spec.slug, "version": version, "status": status, "score": score,
                "price_usd": price, "sha256": digest, "path": str(final), "gates": results}

    def _manifest(self, spec, builder, work: Path, price, experimental, opportunity, pricing_note) -> dict:
        files = {str(p.relative_to(work)): sha256_file(p) for p in sorted(work.rglob("*"))
                 if p.is_file() and p.name != "manifest.json" and "__pycache__" not in p.parts}
        return {
            "schema": "mintmogul.product/1", "name": spec.name, "slug": spec.slug, "version": spec.version,
            "category": spec.category, "product_type": spec.product_type, "description": spec.description,
            "buyer_problem": spec.buyer_problem, "license": spec.license, "delivery_formats": spec.delivery_formats,
            "dependencies": spec.dependencies, "usage": builder.usage(spec), "known_limitations": spec.known_limitations,
            "claims": spec.claims, "demand_terms": spec.demand_terms, "files": files,
            "api_price_multiplier": spec.extra.get("api_price_multiplier", 1.0),
            "api_price_min_usd": spec.extra.get("api_price_min_usd", 0),
            "generated_by": spec.extra.get("generated_by", "engineered"), "price_usd": price, "currency": "USDC",
            "pricing_rationale": pricing_note, "unit_cost_usd": builder.unit_cost_usd,
            "experimental": experimental,
            "experimental_reason": spec.experimental_reason or (
                "" if not experimental else "no independent paid or requested demand linked yet"),
            "evidence": ({"opportunity": opportunity.get("cluster_key"), "evidence_level": opportunity.get("evidence_level"),
                          "sources": opportunity.get("source_urls", [])[:5]} if opportunity else None),
            "api": ({"handler": spec.api_handler, "example_request": spec.api_example} if spec.api_handler else None),
            "publisher": "MintMogul", "validation": {"status": "pending"},
        }
