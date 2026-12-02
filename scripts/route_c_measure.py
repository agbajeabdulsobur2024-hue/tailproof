#!/usr/bin/env python3
"""Run Route C for one pool and save the evidence JSON.

Usage:
  python3 scripts/route_c_measure.py <pool> <token-mint> <creation-iso> [--horizon-iso ISO] [--out PATH]

The creation time must be the pool's CoinGecko ``pool_created_at``.
The result's ``boundary_liquidity_usd`` is the liquidity seconds
before T, NOT proven exact L(T) — see the Route C limitation note in
``src/tailproof/liquidity/route_c.py``.

CoinGecko access goes through the registered helper by default
(``COINGECKO_API_KEY`` set in the environment switches to the direct
transport). Request counts are printed at the end.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.config.client import load_config  # noqa: E402
from tailproof.liquidity.route_c import (  # noqa: E402
    measure_boundary_liquidity,
    save_evidence,
)
from tailproof.providers.coingecko.client import build_client  # noqa: E402
from tailproof.providers.solana_rpc.client import SolanaRpcClient  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pool")
    parser.add_argument("token_mint")
    parser.add_argument("creation_iso", help="pool_created_at, e.g. 2026-10-27T19:13:28Z")
    parser.add_argument("--horizon-iso", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    cfg = load_config()
    cg = build_client()
    rpc = SolanaRpcClient(cfg.solana_rpc_url)
    result = measure_boundary_liquidity(
        pool_address=args.pool,
        token_mint=args.token_mint,
        creation_iso=args.creation_iso,
        horizon_iso=args.horizon_iso,
        coingecko=cg,
        rpc=rpc,
    )
    out = args.out or (
        f"evidence/route_c_{args.pool[:8]}_{result.horizon_iso[:10]}.json"
    )
    save_evidence(result, out)
    print(json.dumps({
        "pool": result.pool,
        "horizon": result.horizon_iso,
        "boundary_tx": result.boundary_tx_hash,
        "boundary_seconds_before_t": result.boundary_seconds_before_t,
        "sol_usd": str(result.sol_usd),
        "token_usd": str(result.token_usd),
        "boundary_liquidity_usd": str(result.boundary_liquidity_usd),
        "side_gap_pct": str(result.side_gap_pct),
        "data_quality": result.data_quality,
        "limitation": result.limitation,
        "evidence": out,
        "coingecko_calls": cg.usage_summary()["total_calls"],
        "rpc_calls": rpc.calls_made,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
