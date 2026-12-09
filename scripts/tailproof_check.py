#!/usr/bin/env python3
"""Check one memecoin mint and write a static report (Markdown + JSON).

Usage:
  python3 scripts/tailproof_check.py <mint> [--pool <pool-address>] [--out-dir DIR]

This CLI is a thin caller of the shared intelligence engine
(``tailproof.service.check_mint``) — the website, Telegram, API
and MCP interfaces must call that same service, never rebuild
this pipeline. All investigation logic lives in
``src/tailproof/``; this script only parses arguments, builds the
provider clients, prints progress and usage, and maps the
outcome to an exit code.

The report's verdict is ONLY "INSUFFICIENT EVIDENCE" (missing
identity, missing evidence, failed retrieval, or any non-EXACT
measurement) or a plain-language summary of the checks actually
run. There is no numeric score, no Signal A outcome, and no risk
tier: no signal is validated.

Exit codes: 0 = a report was written for a check that ran to
completion (even when the verdict is INSUFFICIENT EVIDENCE);
2 = the check could not run (bad input, pool discovery failed,
or the requested pool is not a discovered base-side pool for
this mint) — a report is still written when pool discovery
failed, so the failure is on the record. A report is never
presented as successful when required data retrieval failed.

CoinGecko access goes through the registered helper by default
(``COINGECKO_API_KEY`` set in the environment switches to the
direct transport). Request counts (before/after, from /key) are
printed at the end.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.config.client import load_config  # noqa: E402
from tailproof.experiments.evidence import EvidenceStore  # noqa: E402
from tailproof.providers.coingecko.client import build_client  # noqa: E402
from tailproof.providers.coingecko.errors import CoinGeckoError  # noqa: E402
from tailproof.providers.jupiter.client import JupiterClient  # noqa: E402
from tailproof.providers.solana_rpc.client import SolanaRpcClient  # noqa: E402
from tailproof.service import check_mint, validate_mint_address  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mint", help="token mint address")
    parser.add_argument("--pool", default=None,
                        help="pool address to measure (must be a discovered "
                             "base-side pool for this mint)")
    parser.add_argument("--out-dir", default="evidence/checks",
                        help="evidence-store directory for the report")
    args = parser.parse_args()

    try:
        mint = validate_mint_address(args.mint)
    except ValueError as exc:
        print(f"error: invalid mint address: {exc}", file=sys.stderr)
        return 2

    cfg = load_config()
    cg = build_client(accounting_path=cfg.accounting_path)
    rpc = SolanaRpcClient(cfg.solana_rpc_url)
    store = EvidenceStore(args.out_dir)

    print("[1/6] CoinGecko usage before:", end=" ", flush=True)
    try:
        before = cg.key_info()
        print(f"{before.get('current_total_monthly_calls')} / "
              f"{before.get('monthly_call_credit')} calls used this month")
    except CoinGeckoError as exc:
        print(f"key lookup failed: {exc}")

    def _progress(message: str) -> None:
        print("      " + message, flush=True)

    try:
        outcome = check_mint(
            mint, coingecko=cg, rpc=rpc, store=store,
            pool=args.pool, progress=_progress,
            jupiter=JupiterClient(),
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report = outcome.report
    assert report is not None  # the service always stores a report
    md_entry, json_entry = outcome.report_entries
    print(f"      verdict: {report.verdict}")
    print(f"      markdown: {md_entry['filename']} "
          f"(sha256 {md_entry['sha256'][:16]}...)")
    print(f"      json: {json_entry['filename']} "
          f"(sha256 {json_entry['sha256'][:16]}...)")

    print("CoinGecko usage after:", end=" ", flush=True)
    try:
        after = cg.key_info()
        print(f"{after.get('current_total_monthly_calls')} / "
              f"{after.get('monthly_call_credit')} calls used this month")
    except CoinGeckoError as exc:
        print(f"key lookup failed: {exc}")
    print("CoinGecko calls this run (local accounting):",
          cg.usage_summary()["total_calls"])
    selected = outcome.selected_pool
    print(json.dumps({
        "mint": mint,
        "pool": getattr(selected, "address", None),
        "verdict": report.verdict,
        "classification": (
            outcome.observations[0].classification
            if outcome.observations else None
        ),
        "coingecko_calls_this_run": cg.usage_summary()["total_calls"],
        "rpc_calls": rpc.calls_made,
    }, indent=2))
    return outcome.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
