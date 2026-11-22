"""Hosted services (no downloadable code): e.g. the Service Router and featured listings. The package is the
service's documentation and terms, so a buyer always gets a precise description of what they pay for."""
from __future__ import annotations

from pathlib import Path

from .. import Builder, GateResult, ProductSpec


class ServiceBuilder(Builder):
    product_type = "service"
    unit_cost_usd = 0.0001
    support_burden = 0.1
    default_price = 0.001

    def build(self, spec: ProductSpec, out: Path, ctx: dict) -> None:
        (out / "README.md").write_text(f"# {spec.name}\n\n{spec.description}\n\n**Buyer problem:** {spec.buyer_problem}\n\n"
                                       f"## Usage\n{spec.usage_example}\n\n## Terms\n{spec.extra.get('terms', '')}\n\n"
                                       "## Known limitations\n" + "\n".join(f"- {x}" for x in spec.known_limitations) + "\n")
        (out / "service.json").write_text('{"kind": "hosted_service"}')

    def validate(self, spec, out, ctx):
        return [GateResult("service_terms_documented", bool(spec.extra.get("terms")), True, "terms present")]
