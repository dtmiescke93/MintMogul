"""Coinbase Developer Platform (CDP) request auth, per docs.cdp.coinbase.com/get-started/authentication/jwt-authentication.

Each request carries `Authorization: Bearer <JWT>`, where the JWT is:
  header  {"alg": "EdDSA", "typ": "JWT", "kid": <key id>, "nonce": <random hex>}
  claims  {"sub": <key id>, "iss": "cdp", "aud": ["cdp_service"], "nbf": now, "exp": now + 120,
           "uri": "<METHOD> <host><path>"}
signed with the Ed25519 secret key (base64: 32-byte seed + 32-byte public key).

Used for the CDP x402 facilitator (verify/settle). Settling through it is what gets MintMogul's
endpoints indexed in the x402 Bazaar and Agentic.Market. Needs the optional `cryptography` package.
Secrets come only from the environment and are never logged.
"""
from __future__ import annotations

import base64
import json
import secrets
import time
import urllib.parse

CDP_FACILITATOR = "https://api.cdp.coinbase.com/platform/v2/x402"


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def generate_jwt(key_id: str, key_secret_b64: str, method: str, url: str, ttl: int = 120, now: int | None = None) -> str:
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as e:  # pragma: no cover - depends on install
        raise RuntimeError("CDP auth needs the 'cryptography' package: pip install 'mintmogul[cdp]'") from e
    raw = base64.b64decode(key_secret_b64)
    if len(raw) != 64:
        raise ValueError("CDP Ed25519 secret must decode to 64 bytes (seed + public key)")
    key = Ed25519PrivateKey.from_private_bytes(raw[:32])
    p = urllib.parse.urlparse(url)
    t = int(now if now is not None else time.time())
    header = {"alg": "EdDSA", "typ": "JWT", "kid": key_id, "nonce": secrets.token_hex(16)}
    claims = {"sub": key_id, "iss": "cdp", "aud": ["cdp_service"], "nbf": t, "exp": t + ttl,
              "uri": f"{method.upper()} {p.netloc}{p.path}"}
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}." \
                    f"{_b64url(json.dumps(claims, separators=(',', ':')).encode())}"
    return f"{signing_input}.{_b64url(key.sign(signing_input.encode()))}"


def auth_headers(settings, method: str, url: str) -> dict:
    """Bearer header for CDP URLs when keys are configured; empty otherwise (e.g. the free x402.org facilitator)."""
    if "api.cdp.coinbase.com" not in url or not (settings.cdp_api_key_id and settings.cdp_api_key_secret):
        return {}
    return {"Authorization": "Bearer " + generate_jwt(settings.cdp_api_key_id, settings.cdp_api_key_secret, method, url)}
