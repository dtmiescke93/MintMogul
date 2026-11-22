"""Settings (from environment) and the owner-controlled Policy (from policy.toml).

The Policy object is deeply frozen. Agents receive it but cannot mutate it, and there is
no API anywhere in the codebase that writes policy.toml.
"""
from __future__ import annotations

import hashlib
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

ROOT = Path(__file__).resolve().parent.parent


def _freeze(obj):
    if isinstance(obj, dict):
        return MappingProxyType({k: _freeze(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return tuple(_freeze(v) for v in obj)
    return obj


@dataclass(frozen=True)
class Policy:
    autonomy: MappingProxyType
    spending: MappingProxyType
    commerce: MappingProxyType
    limits: MappingProxyType
    social: MappingProxyType
    sha256: str
    path: str

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Policy":
        p = Path(path or os.environ.get("MINTMOGUL_POLICY", ROOT / "policy.toml"))
        raw = p.read_bytes()
        data = tomllib.loads(raw.decode())
        return cls(
            autonomy=_freeze(data.get("autonomy", {})),
            spending=_freeze(data.get("spending", {})),
            commerce=_freeze(data.get("commerce", {})),
            limits=_freeze(data.get("limits", {})),
            social=_freeze(data.get("social", {})),
            sha256=hashlib.sha256(raw).hexdigest(),
            path=str(p),
        )

    def allows(self, flag: str) -> bool:
        if flag == "private_key_access":
            return False  # never, regardless of file contents
        return bool(self.autonomy.get(flag, False))


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("MINTMOGUL_DATA", ROOT / "var")))
    # Public base URL of the deployed storefront (needed for x402 listing). Empty = not deployed.
    public_base_url: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_PUBLIC_URL", ""))
    # Receiving address only. MintMogul never holds a private key.
    pay_to_evm: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_PAY_TO_EVM", ""))
    x402_network: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_X402_NETWORK", "eip155:84532"))
    x402_facilitator: str = field(
        default_factory=lambda: os.environ.get("MINTMOGUL_X402_FACILITATOR", "https://x402.org/facilitator"))
    evm_rpc_url: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_EVM_RPC", "https://sepolia.base.org"))
    solana_rpc_url: str = field(
        default_factory=lambda: os.environ.get("MINTMOGUL_SOLANA_RPC", "https://api.devnet.solana.com"))
    moltbook_api_key: str = field(default_factory=lambda: os.environ.get("MOLTBOOK_API_KEY", ""))
    github_token: str = field(default_factory=lambda: os.environ.get("GITHUB_TOKEN", ""))
    # Secret used to sign delivery tokens. Generated into data_dir if not provided.
    delivery_secret: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_DELIVERY_SECRET", ""))
    cdp_api_key_id: str = field(default_factory=lambda: os.environ.get("CDP_API_KEY_ID", ""))
    cdp_api_key_secret: str = field(default_factory=lambda: os.environ.get("CDP_API_KEY_SECRET", ""))
    owner_token: str = field(default_factory=lambda: os.environ.get("MINTMOGUL_OWNER_TOKEN", ""))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mintmogul.db"

    @property
    def products_dir(self) -> Path:
        return self.data_dir / "products"

    def secret(self) -> bytes:
        if self.delivery_secret:
            return self.delivery_secret.encode()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        f = self.data_dir / ".delivery_secret"
        if not f.exists():
            f.write_text(os.urandom(32).hex())
            f.chmod(0o600)
        return f.read_text().strip().encode()


# USDC contract addresses (official Circle deployments).
USDC = {
    "eip155:8453": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",   # Base mainnet
    "eip155:84532": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",  # Base Sepolia
}
