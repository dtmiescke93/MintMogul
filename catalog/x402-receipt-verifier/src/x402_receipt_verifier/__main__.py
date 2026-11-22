import argparse
import json
import sys

from . import verify_payment


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="x402-receipt-verifier", description="Verify an ERC-20/USDC payment on-chain.")
    p.add_argument("--tx", required=True)
    p.add_argument("--pay-to", required=True)
    p.add_argument("--min-amount", type=int, required=True, help="atomic units (USDC has 6 decimals)")
    p.add_argument("--network", default="eip155:8453")
    p.add_argument("--token")
    p.add_argument("--confirmations", type=int, default=2)
    a = p.parse_args(argv)
    v = verify_payment(a.tx, a.pay_to, a.min_amount, a.network, a.token, a.confirmations)
    print(json.dumps(v.to_dict(), indent=2))
    return 0 if v.ok else 1


if __name__ == "__main__":
    sys.exit(main())
