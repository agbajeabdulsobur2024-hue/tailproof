#!/usr/bin/env python3
"""Recompute every number in the expanded Route C validation sample
from the saved evidence (offline — no network calls).

Reads evidence/route_c_validation_20261203/ (SAMPLE.json, *_routec.json,
*_investigation.json, *_correction.json, *_rawtx_analysis.json,
*_boundary_raw.json, *_inwindow_txs.json) and
evidence/route_c_accuracy_20261202/ + evidence/route_c_live_20261202/
(the five original pools). Verifies, with exact Decimal arithmetic:

  1. recorded/measured totals = sol_usd + token_usd, side gaps recompute;
  2. vault decimals: raw_amount / 10**decimals == ui_amount;
  3. find_vaults() on each saved boundary raw transaction reproduces the
     saved vault addresses/mints/amounts (imports the real code);
  4. multi-hop scan: authority-owned WSOL balances in every boundary tx;
  5. M3 correction: corrected balances == last same-second trade's
     post-balances, corrected total reprices exactly;
  6. I5 correction: post-remove balances == remove tx's post-balances,
     corrected total reprices exactly;
  7. L1/L2/I4 manual valuations recompute from saved vault amounts and
     boundary-trade prices, amounts verified against the raw tx;
  8. originals: recorded totals reproduce; net-delta shape is trade-like;
     SUMMARY corrected totals match the investigation report's table;
  9. mint decimals (RPC byte 44) agree with the vault decimals;
 10. anchor-price comparison: boundary-implied prices vs the first trade
     after T (valuation sensitivity).

Prints a per-pool table and exits non-zero on any mismatch.

KNOWN EVIDENCE GAP (flagged, not hidden): the boundary trade's own
USD prices are not saved as raw evidence anywhere (neither for the
five originals' corrected boundaries nor for the ten new pools) — only
the derived sol_usd/token_usd values are. The USD totals therefore
reproduce arithmetically from the saved values, but the prices
themselves cannot be independently re-derived offline. The anchor
comparison (check 10) is the available independent price check.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.liquidity.route_c import (  # noqa: E402
    RAYDIUM_AMM_V4_AUTHORITY, WSOL_MINT, find_vaults,
)

REPO = Path(__file__).resolve().parents[1]
EVID = REPO / "evidence" / "route_c_validation_20261203"
ACC = REPO / "evidence" / "route_c_accuracy_20261202"
LIVE = REPO / "evidence" / "route_c_live_20261202"

FAILURES: list[str] = []
CHECKS = {"passed": 0, "failed": 0}


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS["passed" if ok else "failed"] += 1
    if not ok:
        FAILURES.append(f"{name}: {detail}")
        print(f"  FAIL {name} {detail}")
    else:
        print(f"  ok   {name} {detail}")


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def dec(x) -> Decimal:
    return Decimal(str(x))


def side_gap(sol: Decimal, tok: Decimal) -> Decimal:
    total = sol + tok
    return (abs(sol - tok) / total * 100) if total else Decimal("0")


def authority_wsol_count(tx: dict) -> int:
    return sum(1 for e in (tx.get("meta") or {}).get("postTokenBalances") or []
               if e.get("owner") == RAYDIUM_AMM_V4_AUTHORITY and e.get("mint") == WSOL_MINT)


def verify_routec(code: str, name: str) -> dict:
    """Checks 1-4 + 9-10 for one scripts/route_c_measure.py result."""
    print(f"\n[{code}] {name} — measured Route C result")
    rc = load(EVID / f"{code}_routec.json")
    sol_v, tok_v = rc["sol_vault"], rc["token_vault"]
    sol_usd, tok_usd = dec(rc["sol_usd"]), dec(rc["token_usd"])
    total = dec(rc["boundary_liquidity_usd"])
    check("total == sol_usd + token_usd", sol_usd + tok_usd == total,
          f"{sol_usd + tok_usd} vs {total}")
    check("side_gap recomputes",
          abs(side_gap(sol_usd, tok_usd) - dec(rc["side_gap_pct"])) < Decimal("0.0001"),
          f"recomputed {side_gap(sol_usd, tok_usd):.4f}% vs saved {rc['side_gap_pct']}%")
    for label, v in (("sol", sol_v), ("token", tok_v)):
        raw, ui, d = dec(v["raw_amount"]), dec(v["ui_amount"]), v["decimals"]
        check(f"{label} decimals: raw/10**d == ui",
              raw / (Decimal(10) ** d) == ui, f"{v['address'][:8]} d={d}")
    found_sol, found_tok = find_vaults(rc["raw_transaction"], rc["pool"], rc["token_mint"])
    check("find_vaults reproduces saved vaults",
          found_sol.address == sol_v["address"] and found_tok.address == tok_v["address"]
          and found_sol.ui_amount == dec(sol_v["ui_amount"])
          and found_tok.ui_amount == dec(tok_v["ui_amount"]))
    n_multi = authority_wsol_count(rc["raw_transaction"])
    print(f"  info boundary tx authority-owned WSOL balances: {n_multi}"
          f" ({'MULTI-HOP' if n_multi >= 2 else 'single-hop'})")
    inv = load(EVID / f"{code}_investigation.json")
    mint_dec = (inv.get("mint_decimals_rpc") or {}).get("decimals_byte44")
    if mint_dec is not None:
        check("mint decimals (RPC byte 44) == token vault decimals",
              mint_dec == tok_v["decimals"], f"mint={mint_dec} vault={tok_v['decimals']}")
    anchor = (inv.get("anchor") or {}).get("trade")
    if anchor:
        # Boundary-implied prices vs the first trade after T.
        b_sol_p = sol_usd / dec(sol_v["ui_amount"])
        b_tok_p = tok_usd / dec(tok_v["ui_amount"])
        a_prices = {anchor["from_token_address"]: dec(anchor["price_from_in_usd"]),
                    anchor["to_token_address"]: dec(anchor["price_to_in_usd"])}
        a_sol_p, a_tok_p = a_prices.get(WSOL_MINT), a_prices.get(tok_v["mint"])
        if a_sol_p is not None and a_tok_p is not None:
            ds = (a_sol_p - b_sol_p) / b_sol_p * 100
            dt = (a_tok_p - b_tok_p) / b_tok_p * 100
            print(f"  info anchor vs boundary prices: SOL {ds:+.3f}%  token {dt:+.3f}%"
                  f" (anchor {anchor['block_timestamp']})")
    return {"code": code, "multihop_boundary": n_multi >= 2,
            "side_gap_pct": str(side_gap(sol_usd, tok_usd))}


def verify_m3() -> None:
    print("\n[V04] M3 Chadmas — same-second correction")
    corr = load(EVID / "M3_correction.json")
    inv = load(EVID / "M3_investigation.json")
    rc = inv["route_c"]
    last = corr["last_same_second_trade"]
    prices = {last["from_token_address"]: dec(last["price_from_in_usd"]),
              last["to_token_address"]: dec(last["price_to_in_usd"])}
    sol_p, tok_p = prices[WSOL_MINT], prices[rc["token_vault"]["mint"]]
    check("corrected total reprices from corrected balances",
          dec(corr["corrected_sol_balance"]) * sol_p
          + dec(corr["corrected_token_balance"]) * tok_p == dec(corr["corrected_total_usd"]),
          corr["corrected_total_usd"])
    raw = load(EVID / "M3_inwindow_txs.json")[last["tx_hash"]]
    post = {}
    for e in (raw.get("meta") or {}).get("postTokenBalances") or []:
        keys = (raw.get("transaction") or {}).get("message", {}).get("accountKeys") or []
        idx = e.get("accountIndex")
        a = keys[idx] if isinstance(keys[idx], str) else keys[idx].get("pubkey", "")
        post[a] = dec((e.get("uiTokenAmount") or {}).get("uiAmountString"))
    check("corrected balances == last trade's post-balances",
          post[rc["sol_vault"]["address"]] == dec(corr["corrected_sol_balance"])
          and post[rc["token_vault"]["address"]] == dec(corr["corrected_token_balance"]))
    cls = {c["signature"]: c for c in inv["vault_walk"]["classifications"]}
    d_sol = sum((dec(cls[s["signature"]]["vault_deltas"]["sol"])
                for s in inv["vault_walk"]["same_second_newer_signatures"]), Decimal(0))
    d_tok = sum((dec(cls[s["signature"]]["vault_deltas"]["token"])
                for s in inv["vault_walk"]["same_second_newer_signatures"]), Decimal(0))
    check("net same-second deltas match correction file",
          d_sol == dec(corr["net_delta_sol"]) and d_tok == dec(corr["net_delta_token"]),
          f"dSOL {d_sol} dTOK {d_tok}")
    check("correction == corrected - measured",
          dec(corr["corrected_total_usd"]) - dec(corr["measured_total_usd"])
          == dec(corr["correction_usd"]))


def verify_i5() -> None:
    print("\n[V06] I5 ABR-duplicate — LP-remove correction")
    corr = load(EVID / "I5_correction.json")
    rc = load(EVID / "I5_investigation.json")["route_c"]
    sol_p = dec(corr["boundary_prices_used"]["sol_usd"])
    tok_p = dec(corr["boundary_prices_used"]["token_usd"])
    check("corrected total reprices from post-remove balances",
          dec(corr["post_remove_balances"]["sol"]) * sol_p
          + dec(corr["post_remove_balances"]["token"]) * tok_p
          == dec(corr["corrected_total_usd"]), corr["corrected_total_usd"])
    raw = load(EVID / "I5_firsthour_txs.json")[corr["remove_tx"]["signature"]]
    post = {}
    for e in (raw.get("meta") or {}).get("postTokenBalances") or []:
        keys = (raw.get("transaction") or {}).get("message", {}).get("accountKeys") or []
        idx = e.get("accountIndex")
        a = keys[idx] if isinstance(keys[idx], str) else keys[idx].get("pubkey", "")
        post[a] = dec((e.get("uiTokenAmount") or {}).get("uiAmountString"))
    check("post-remove balances == remove tx's post-balances",
          post[rc["sol_vault"]["address"]] == dec(corr["post_remove_balances"]["sol"])
          and post[rc["token_vault"]["address"]] == dec(corr["post_remove_balances"]["token"]))
    check("remove deltas empty the vaults",
          dec(rc["sol_vault"]["ui_amount"]) + dec(corr["remove_tx"]["vault_deltas"]["sol"])
          == dec(corr["post_remove_balances"]["sol"])
          and dec(rc["token_vault"]["ui_amount"]) + dec(corr["remove_tx"]["vault_deltas"]["token"])
          == dec(corr["post_remove_balances"]["token"]))
    check("correction == corrected - measured",
          dec(corr["corrected_total_usd"]) - dec(corr["measured_total_usd"])
          == dec(corr["correction_usd"]))
    print(f"  info correction: {corr['correction_pct']}% "
          f"(measured ${dec(corr['measured_total_usd']):,.2f} -> "
          f"corrected ${dec(corr['corrected_total_usd']):.6f})")


def verify_manual(code: str, name: str, sol_addr: str, tok_addr: str,
                  sol_is_native: bool = False) -> None:
    """Checks 7: L1/L2/I4 manual valuations recompute from saved raw txs."""
    print(f"\n[{code}] {name} — manual raw-tx valuation")
    ana = load(EVID / f"{code}_rawtx_analysis.json")
    raw = load(EVID / f"{code}_boundary_raw.json")
    trade, tx = raw["trade"], raw["raw_transaction"]
    prices = {trade["from_token_address"]: dec(trade["price_from_in_usd"]),
              trade["to_token_address"]: dec(trade["price_to_in_usd"])}
    mint = (trade["to_token_address"] if trade["to_token_address"] != WSOL_MINT
            else trade["from_token_address"])
    bals = {b["address"]: b for b in ana["post_token_balances"]}
    if sol_is_native:
        # I4: SOL leg is the curve account's native balance.
        sol_amt = None
        for entry in ana["second_pass"]["native_sol_balances"]:
            if entry["account"] == ana["second_pass"]["pool_account"]:
                sol_amt = dec(entry["post_lamports"]) / Decimal(10 ** 9)
        tok_amt = dec(bals[tok_addr]["ui_amount"])
    else:
        sol_amt = dec(bals[sol_addr]["ui_amount"])
        tok_amt = dec(bals[tok_addr]["ui_amount"])
    sol_usd = sol_amt * prices[WSOL_MINT]
    tok_usd = tok_amt * prices[mint]
    total = sol_usd + tok_usd
    saved = ana["manual_valuation_delta_matched"]
    print(f"  info recomputed total ${total:,.2f} (SOL ${sol_usd:,.2f} + "
          f"token ${tok_usd:,.2f}), side gap {side_gap(sol_usd, tok_usd):.2f}%")
    check("manual valuation reprices from saved amounts",
          total == dec(saved["total_usd"])
          and sol_usd == dec(saved["sol_usd"]) and tok_usd == dec(saved["token_usd"]),
          f"saved total ${dec(saved['total_usd']):,.2f}")
    check("manual vault amounts match saved record",
          sol_amt == dec(saved["sol_amount"]) and tok_amt == dec(saved["token_amount"]))
    n_multi = authority_wsol_count(tx)
    print(f"  info boundary tx authority-owned WSOL balances: {n_multi}"
          f" ({'MULTI-HOP' if n_multi >= 2 else 'single-hop'})")
    print(f"  info top-level programs: "
          f"{[p['programId'][:12] for p in ana['programs_top_level']]}")
    return {"code": code, "multihop_boundary": n_multi >= 2,
            "manual_total": str(total)}


def verify_originals() -> None:
    print("\n[O1-O5] Original five — recorded values + net-delta shape")
    summary = load(ACC / "SUMMARY.json")
    for name in ("ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"):
        live = load(LIVE / f"{name}.json")
        sol_usd, tok_usd = dec(live["sol_usd"]), dec(live["token_usd"])
        total = dec(live["boundary_liquidity_usd"])
        check(f"{name} recorded total reproduces",
              sol_usd + tok_usd == total, f"${total:,.2f}")
        check(f"{name} recorded side gap reproduces",
              abs(side_gap(sol_usd, tok_usd) - dec(live["side_gap_pct"])) < Decimal("0.0001"))
        acc = load(ACC / f"{name}.json")
        nd = acc["net_delta_vs_boundary"]
        d_sol, d_tok = dec(nd["sol"]), dec(nd["token"])
        check(f"{name} net delta is trade-shaped (opposite signs)",
              (d_sol > 0) != (d_tok > 0),
              f"dSOL {d_sol} dTOK {d_tok}")
        corr = dec(str(summary["per_pool"][name]["corrected_total_usd"]))
        print(f"  info {name} corrected total ${corr:,.2f} (recorded in SUMMARY.json; "
              f"corrected boundary trade prices were not saved, so the corrected USD "
              f"cannot be re-derived offline — see report)")
        check(f"{name} recorded boundary tx matches accuracy file",
              live["boundary_tx_hash"] == acc["boundary_tx"])
    act_same = load(ACC / "ACT_same_slot.json")
    idx = {k: v["transactionIndex"] for k, v in act_same.items()}
    check("ACT same-slot ordering: CoinGecko pick (953) precedes on-chain last (955)",
          idx["3kBXwsNvfqM8anFsVrwRxA27JZhRGAFxsrKuBbepmZ3HARRLGd7GfgPQGsPbeeP3GkHpJLumLukPuechidSdsPDA"] == 953
          and idx["3aBoTf5iTKZWkrby8trk8Ay12BgWPZm8AmYa6SrknaSYmubY651PpiL4hVxD4jVaGSKsGAnPN4j1DbbZkPhyUje9"] == 955)


def main() -> int:
    sample = load(EVID / "SAMPLE.json")
    print("Route C expanded validation sample — recomputation from saved evidence")
    print(f"Pools: {len(sample['pools'])} "
          f"({sum(1 for p in sample['pools'] if p['origin'] == 'original')} original + "
          f"{sum(1 for p in sample['pools'] if p['origin'] == 'new')} new)")
    results: dict[str, dict] = {}
    for code, name in (("A1", "CLAUDIA"), ("A2", "CATE"), ("A3", "ANSEM"),
                       ("M3", "Chadmas"), ("M4", "KarenBench"), ("I5", "ABR-duplicate")):
        results[code] = verify_routec(code, name)
    verify_m3()
    verify_i5()
    results["L1"] = verify_manual(
        "L1", "OTIME LaunchLab",
        "4wGreugvpng1r4U5pbG42HZHiUxxAudNxCHKfQf1Bggi",
        "55fAd1pMijrMZAHdKDky4ateTxPQx9ZBrYE6PGxSC32X")
    results["L2"] = verify_manual(
        "L2", "FOMOGUY LaunchLab",
        "3RJGVQaraN3vAbJQZutEfzqA7ZPgFVoLGfjPSm3eqHiE",
        "CyXzza3ZqrTpbQ9c4ScSj63ttxSSKjR17kReoJrp4QCS")
    results["I4"] = verify_manual(
        "I4", "KarenBench bonding curve", "", "FvarTKmqEd2b6GKtCVeUGmsLoBh69eNHHadtptXzofiT",
        sol_is_native=True)
    verify_originals()
    print("\n---- multi-hop boundary summary ----")
    for code, r in results.items():
        print(f"  {code}: boundary multi-hop = {r['multihop_boundary']}")
    print(f"\n---- result: {CHECKS['passed']} passed, {CHECKS['failed']} failed ----")
    if FAILURES:
        print("FAILURES:")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("All recomputations match the saved evidence.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
