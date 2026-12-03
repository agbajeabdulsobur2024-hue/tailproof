"""Re-measure the pools track (b) queued after track (a)'s vault fix.

Track (b) (research/signal_a/expanded_validation.md) queued three pools
for re-measurement once track (a)'s vault-by-address fix landed:
L1 OTIME and L2 FOMOGUY (Jupiter multi-hop boundaries through
LaunchLab pools) and I4 KarenBench bonding curve (no WSOL vault).

This script runs the fixed ``identify_vaults`` (commit 3e7ab60) against
the saved boundary transactions in evidence/route_c_validation_20261203/
and records the outcome. It makes no network calls and spends no
CoinGecko calls. Run from the repo root:

    .venv/bin/python scripts/remeasure_queued_pools.py

Outcome (3 Dec 2026, recorded in
evidence/route_c_validation_20261203/remeasure_L1_L2_I4_20261203T041500Z.json
and research/signal_a/expanded_validation_ADDENDUM_2026-12-03.md):
L1/L2 still REFUSED — LaunchLab instruction shapes are not in
``_layout_for`` and no vault is owned by the pool or the Raydium AMM V4
authority. I4 still REFUSED — bonding curve, no WSOL vault. The fix
covers Raydium AMM V4 + PumpSwap only; LaunchLab and bonding curves
need their own instruction shapes / methodology decisions (D-17).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tailproof.liquidity.route_c import VaultIdentificationError, identify_vaults

REPO = Path(__file__).resolve().parent.parent
EVIDENCE = REPO / "evidence" / "route_c_validation_20261203"

CASES = [
    ("L1", "AJrxQgRskBFfwz4TkQQcqUNzFsJe6G1f76NvJz2uwZWP",
     "Fv5S2NZbYFC8mT21BaZQ8iw5GRiwjRLmoWxookyR6rZR"),
    ("L2", "5MgC5q1wPQQqNkf4ms7nZCjvgK5dC3MaifB1tN6Uvy5a",
     "3fHNF75ArhodnM4ojtNWBtBZ5fv7vh7ZpLoKac3Ezp5x"),
    ("I4", "HgqBvdmsoZfMEAwK2NQeK92p9QLLnf6qLgF8pu83BdpM",
     "6wypr7QfYzmN3aQ7JnCXLgBWCQZDJ2uGGHuw3Kq7pump"),
]


def main() -> dict:
    results = {"code_version": "3e7ab60", "method": "identify_vaults", "cases": []}
    for code, pool, mint in CASES:
        raw = json.loads((EVIDENCE / f"{code}_boundary_raw.json").read_text())
        tx = raw.get("raw_transaction", raw)
        if isinstance(tx, dict) and "result" in tx:
            tx = tx["result"]
        entry = {"code": code, "pool": pool, "token_mint": mint,
                 "boundary_tx": raw.get("trade", {}).get("tx_hash")
                 or tx.get("transaction", {}).get("signatures", [None])[0]}
        try:
            r = identify_vaults(tx, pool, mint)
            entry["outcome"] = "IDENTIFIED"
            entry["method"] = r.method
            entry["sol_vault"] = {"address": r.sol_vault.address,
                                  "ui_amount": r.sol_vault.ui_amount}
            entry["token_vault"] = {"address": r.token_vault.address,
                                    "ui_amount": r.token_vault.ui_amount}
            entry["checks"] = r.checks
        except VaultIdentificationError as e:
            entry["outcome"] = "REFUSED"
            entry["error"] = str(e)
        results["cases"].append(entry)
        print(code, entry["outcome"], entry.get("error", entry.get("method", "")))
    out = EVIDENCE / "remeasure_L1_L2_I4_20261203T041500Z.json"
    out.write_text(json.dumps(results, indent=1) + "\n")
    print("wrote", out)
    return results


if __name__ == "__main__":
    main()
