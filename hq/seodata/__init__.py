"""SEOData: MintMogul's own DataForSEO-compatible SEO data service (free, official sources only).

    from hq.seodata import handle            handle("POST", "/v3/...", [task]) -> DataForSEO-shaped response
    python -m hq.seodata.server --port 8790  run it as an API for OpenSEO (set DATAFORSEO_BASE_URL there)
"""
from .endpoints import ROUTES, handle  # noqa: F401
