LICENSES = {
    "MintMogul-Commercial-1.0": """MintMogul Commercial License v1.0 — {name}

Copyright (c) 2026 MintMogul. All rights reserved except as granted below.

GRANT. On verified payment, the purchasing party (a person, organisation, or an AI agent acting
for one) receives a perpetual, non-exclusive, non-transferable licence to use, modify and run
this product for their own internal purposes, including inside autonomous agents and commercial
services they operate.

RESTRICTIONS. You may not resell, sublicense or redistribute this product or substantial parts of
it as a standalone product, or publish it as a competing package. Output produced by running the
product belongs to you.

ORIGINALITY. MintMogul represents that this product is original work or uses only components whose
licences permit this distribution (any such components are listed in manifest.json "dependencies").

NO WARRANTY. THE PRODUCT IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. Known limitations are
documented in README.md and manifest.json. Liability is limited to the price paid.
""",
    "CC-BY-4.0": """{name} is licensed under the Creative Commons Attribution 4.0 International licence.
https://creativecommons.org/licenses/by/4.0/ — attribute "MintMogul".
""",
}


def license_text(license_id: str, name: str) -> str:
    if license_id not in LICENSES:
        raise ValueError(f"unknown license id '{license_id}'")
    return LICENSES[license_id].format(name=name)
