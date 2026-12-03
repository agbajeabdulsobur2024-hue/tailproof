"""Static check report: one Markdown + one JSON report per mint.

Sections: 1. Token identity. 2. Pool overview. 3. Market activity.
4. Liquidity observations. 5. Relevant on-chain evidence.
6. Findings. 7. Unknowns and limitations. 8. Evidence references.

Verdict rules (frozen: no signal is validated):

- ``INSUFFICIENT EVIDENCE`` when the identity is UNRESOLVED or
  LOW, when required evidence is missing, when a required retrieval
  failed, when no pool could be measured, or when any liquidity
  measurement is not EXACT. APPROXIMATE is never presented as
  EXACT, and a Route C measurement keeps its actual classification
  and limitations.
- Otherwise the verdict is a plain-language summary of the checks
  actually run — never a numeric score, never a Signal A outcome,
  never a risk tier.

Findings use VERIFIED / OBSERVED / INFERRED / UNKNOWN, with the
evidence and limitations stated for INFERRED. Every substantive
finding carries its evidence reference (transaction signature,
pool address, source record, evidence filename + sha256).

Jupiter link-out only (full mint shown), never a swap, and never
on insufficient/unresolved identity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .identity.lineage import Confidence
from .identity.resolve import TokenResolution
from .market import MarketSummary

__all__ = ["CheckReport", "build_report"]

INSUFFICIENT_EVIDENCE = "INSUFFICIENT EVIDENCE"

# Claims this report never makes (no signal is validated).
FORBIDDEN_VERDICTS = ("LOWER CONCERN", "CAUTION", "HIGH RISK")


@dataclass
class LiquidityObservation:
    """One Route C measurement as it appears in the report."""

    pool: str
    token_mint: str
    horizon_iso: str | None = None
    boundary_tx_hash: str | None = None
    boundary_liquidity_usd: str | None = None
    side_gap_pct: str | None = None
    data_quality: str | None = None
    classification: str | None = None
    classification_reasons: list[str] = field(default_factory=list)
    classification_version: str | None = None
    limitation: str | None = None
    walk_complete: bool | None = None
    deposit_detection_verified: bool | None = None
    boundary_verified_onchain_last: bool | None = None
    lp_event_count: int | None = None
    unknown_event_count: int | None = None
    error: str | None = None
    evidence_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "pool": self.pool,
            "token_mint": self.token_mint,
            "horizon_iso": self.horizon_iso,
            "boundary_tx_hash": self.boundary_tx_hash,
            "boundary_liquidity_usd": self.boundary_liquidity_usd,
            "side_gap_pct": self.side_gap_pct,
            "data_quality": self.data_quality,
            "classification": self.classification,
            "classification_reasons": list(self.classification_reasons),
            "classification_version": self.classification_version,
            "limitation": self.limitation,
            "walk_complete": self.walk_complete,
            "deposit_detection_verified": self.deposit_detection_verified,
            "boundary_verified_onchain_last": self.boundary_verified_onchain_last,
            "lp_event_count": self.lp_event_count,
            "unknown_event_count": self.unknown_event_count,
            "error": self.error,
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass
class CheckReport:
    """A rendered report: Markdown text + JSON-serialisable data."""

    mint: str
    verdict: str
    verdict_reason: str
    markdown: str
    data: dict


def _verdict(
    resolution: TokenResolution,
    observations: list[LiquidityObservation],
    errors: list[str],
) -> tuple[str, str]:
    """Decide the report verdict from what the check established."""
    if resolution.confidence is Confidence.UNRESOLVED:
        return INSUFFICIENT_EVIDENCE, (
            "Token identity is UNRESOLVED: the mint could not be "
            "resolved to a single token with attested pools. No "
            "verdict beyond insufficient evidence is possible."
        )
    if resolution.confidence is Confidence.LOW:
        return INSUFFICIENT_EVIDENCE, (
            "Token identity is LOW confidence: the available "
            "evidence does not establish the token's identity "
            "strongly enough to support a conclusion beyond "
            "insufficient evidence."
        )
    if resolution.pools_error is not None:
        # pools_error is a plain-language kind (audit §3), so the
        # reason states it once — the old ": {pools_error}" suffix
        # would duplicate it and used to carry a raw exception.
        return INSUFFICIENT_EVIDENCE, (
            "Pool discovery failed, so the pool set for this mint "
            "was not established."
        )
    if errors:
        return INSUFFICIENT_EVIDENCE, (
            "Required data retrieval failed during this check: "
            + "; ".join(errors)
        )
    if not observations:
        return INSUFFICIENT_EVIDENCE, (
            "No pool was measured: no base-side Raydium AMM V4 or "
            "PumpSwap SOL-quote pool was available to measure, so "
            "there is no liquidity observation to report."
        )
    failed = [o for o in observations if o.error is not None]
    if failed:
        return INSUFFICIENT_EVIDENCE, (
            "A liquidity measurement failed: "
            + "; ".join(f"{o.pool[:8]}: {o.error}" for o in failed)
        )
    non_exact = [o for o in observations if o.classification != "EXACT"]
    if non_exact:
        return INSUFFICIENT_EVIDENCE, (
            "At least one liquidity measurement is not EXACT "
            + "("
            + ", ".join(
                f"{o.pool[:8]}: {o.classification or 'unclassified'}"
                for o in non_exact
            )
            + "). A non-EXACT measurement cannot support a "
            "conclusion beyond insufficient evidence."
        )
    return (
        "Checks run as described below; no risk conclusion is drawn.",
        "Every liquidity measurement in this check classified EXACT "
        "under the current rules, and the identity is resolved. "
        "That states what was checked — it is not a safety claim, "
        "a numeric score, or a Signal A outcome (no signal is "
        "validated).",
    )


def build_report(
    *,
    resolution: TokenResolution,
    market_summaries: list[MarketSummary],
    observations: list[LiquidityObservation],
    evidence_entries: list[dict],
    errors: list[str] | None = None,
    generated_at: str | None = None,
) -> CheckReport:
    """Render the Markdown + JSON report for one mint check."""
    errors = list(errors or [])
    generated_at = generated_at or datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    verdict, verdict_reason = _verdict(resolution, observations, errors)
    for forbidden in FORBIDDEN_VERDICTS:
        assert forbidden not in verdict, "report must never claim a risk tier"

    mint = resolution.mint
    lines: list[str] = []
    lines.append(f"# Tailproof check — `{mint}`")
    lines.append("")
    lines.append(f"Generated (UTC): {generated_at}")
    lines.append(f"Verdict: **{verdict}**")
    lines.append("")
    lines.append(f"> {verdict_reason}")
    lines.append("")

    # 1. Token identity
    lines.append("## 1. Token identity")
    lines.append("")
    lines.append(f"- Mint: `{mint}`")
    lines.append(
        "- Name / symbol (CoinGecko token endpoint, provider-supplied "
        f"metadata — a matching name/symbol is NOT proof of identity): "
        f"{resolution.name or 'UNKNOWN'} / {resolution.symbol or 'UNKNOWN'}"
    )
    lines.append(f"- Decimals: {resolution.decimals if resolution.decimals is not None else 'UNKNOWN'}")
    lines.append(
        "- Identity confidence: "
        f"{resolution.confidence.value if resolution.confidence else 'UNKNOWN'}"
    )
    if resolution.token_lookup_error:
        lines.append(f"- Token lookup: FAILED — {resolution.token_lookup_error}")
    if resolution.launchpad_hint is not None:
        lines.append(
            "- Launchpad hint (CoinGecko `launchpad_details`, hint only — "
            "verified wrong for JOB, never lineage proof): "
            f"{resolution.launchpad_hint}"
        )
    lines.append(f"- LaunchLab lineage: {resolution.launchpad_note}")
    lines.append(
        "- Claim: the token's identity is its mint address. No claim "
        "is made here that the token is original or authentic."
    )
    lines.append("")

    # 2. Pool overview
    lines.append("## 2. Pool overview")
    lines.append("")
    if resolution.pools_error:
        lines.append(f"Pool discovery FAILED: {resolution.pools_error}")
        lines.append(
            "An incomplete pool search is not proof no other pools "
            "exist."
        )
    elif not resolution.pools:
        lines.append("No pools were returned for this mint.")
        lines.append(
            "That is the provider's answer for this query, not proof "
            "no pools exist."
        )
    else:
        lines.append(
            f"Discovered {len(resolution.pools)} pool(s) "
            f"({len(resolution.base_side_pools)} base-side, "
            f"{len(resolution.quote_side_pools)} quote-side)"
            + ("" if resolution.pools_complete else " — POOL LIST MAY BE INCOMPLETE")
            + "."
        )
        lines.append("")
        for pool in resolution.pools:
            status = (
                "measurable candidate (D-19)"
                if pool.measurable_candidate
                else (pool.not_measured_reason or "not measured")
            )
            lines.append(
                f"- `{pool.address}` — {pool.name or 'unnamed'} — "
                f"program/launchpad: {pool.program} — "
                f"created: {pool.pool_created_at or 'UNKNOWN'} — {status}"
            )
    lines.append("")

    # 3. Market activity
    lines.append("## 3. Market activity")
    lines.append("")
    if not market_summaries:
        lines.append("No market summary was produced for this check.")
    for summary in market_summaries:
        lines.append(f"### Pool `{summary.pool}`")
        lines.append("")
        lines.append(f"- Window: {summary.from_iso} → {summary.to_iso}")
        if summary.error:
            lines.append(f"- ERROR: {summary.error}")
        if summary.trade_count is None:
            lines.append("- Trade count: UNKNOWN (missing data is never zero)")
            lines.append("- Window volume: UNKNOWN (missing data is never zero)")
        else:
            completeness = (
                "complete"
                if summary.volume_complete
                else "PARTIAL — page-capped fetch, volume is a lower bound, not the window total"
            )
            lines.append(f"- Trade count: {summary.trade_count} ({completeness})")
            lines.append(
                f"- Window volume (USD): {summary.volume_usd} ({completeness}; "
                f"data quality: {summary.volume_data_quality})"
            )
            if summary.skipped_missing_volume:
                lines.append(
                    f"- Trades skipped for missing volume_in_usd: "
                    f"{summary.skipped_missing_volume} (counted, not treated as $0)"
                )
        lines.append(
            "- Current price (USD): "
            f"{summary.current_price_usd or 'UNKNOWN'} — CURRENT, pool state at "
            "check time, never used as history"
        )
        lines.append(
            "- Current FDV (USD): "
            f"{summary.current_fdv_usd or 'UNKNOWN'} — CURRENT, pool state at "
            "check time, never used as history"
        )
        if summary.current_reserve_in_usd is not None:
            lines.append(
                f"- Current reserve_in_usd: {summary.current_reserve_in_usd} — "
                f"{summary.reserve_warning}"
            )
        lines.append(f"- OHLCV: {summary.ohlcv_status}")
        lines.append("")
    lines.append("")

    # 4. Liquidity observations
    lines.append("## 4. Liquidity observations")
    lines.append("")
    if not observations:
        lines.append("No liquidity measurement was performed in this check.")
    for obs in observations:
        lines.append(f"### Pool `{obs.pool}`")
        lines.append("")
        if obs.error:
            lines.append(f"- Measurement FAILED: {obs.error}")
            lines.append(
                "- Classification: none (a failed measurement has no "
                "classification and contributes no liquidity figure)"
            )
        else:
            lines.append(
                f"- Boundary transaction: `{obs.boundary_tx_hash}` "
                f"(horizon T: {obs.horizon_iso or 'UNKNOWN'})"
            )
            lines.append(
                "- Boundary liquidity (USD, seconds before T — NOT "
                "proven exact L(T)): "
                f"{obs.boundary_liquidity_usd or 'UNKNOWN'}"
            )
            lines.append(f"- Side gap: {obs.side_gap_pct or 'UNKNOWN'}%")
            lines.append(f"- Data quality: {obs.data_quality or 'UNKNOWN'}")
            lines.append(
                f"- Classification: **{obs.classification or 'UNCLASSIFIED'}** "
                f"(rules {obs.classification_version or 'UNKNOWN'})"
            )
            if obs.classification_reasons:
                lines.append(
                    "- Classification reasons: "
                    + "; ".join(obs.classification_reasons)
                )
            lines.append(
                f"- Walk complete: {obs.walk_complete}; "
                f"deposit detection verified: {obs.deposit_detection_verified}; "
                f"boundary verified on-chain-last: {obs.boundary_verified_onchain_last}; "
                f"LP events in (boundary, T]: {obs.lp_event_count}; "
                f"unknown events: {obs.unknown_event_count}"
            )
            if obs.limitation:
                lines.append(f"- Limitation: {obs.limitation}")
            if obs.classification != "EXACT":
                lines.append(
                    "- This measurement is NOT presented as EXACT. "
                    "APPROXIMATE is never presented as EXACT."
                )
        if obs.evidence_refs:
            lines.append("- Evidence: " + "; ".join(obs.evidence_refs))
        lines.append("")
    lines.append("")

    # 5. Relevant on-chain evidence
    lines.append("## 5. Relevant on-chain evidence")
    lines.append("")
    for obs in observations:
        if obs.boundary_tx_hash:
            lines.append(
                f"- Boundary transaction for `{obs.pool}`: "
                f"`{obs.boundary_tx_hash}`"
            )
    if not any(o.boundary_tx_hash for o in observations):
        lines.append("No on-chain transaction evidence was produced.")
    lines.append("")

    # 6. Findings
    lines.append("## 6. Findings")
    lines.append("")
    findings: list[str] = []
    if resolution.confidence is Confidence.UNRESOLVED:
        findings.append(
            "- UNKNOWN — token identity: the mint could not be resolved "
            "to a single token with attested pools. Evidence: pool "
            "discovery result for this mint. Limitation: no downstream "
            "conclusion is possible."
        )
    else:
        findings.append(
            "- VERIFIED — token identity (mint): the mint address is "
            "the token's identity, with "
            f"{len(resolution.base_side_pools)} base-side pool(s) "
            "returned by CoinGecko. Evidence: token→pools response "
            "for this mint. Limitation: name/symbol matching is not "
            "identity proof; no creation signature was available, so "
            "confidence is at most MEDIUM."
        )
    if resolution.pools:
        findings.append(
            "- OBSERVED — pool set: "
            f"{len(resolution.pools)} pool(s) discovered, of which "
            f"{len(resolution.measurable_candidates)} are D-19 "
            "measurable candidates. Evidence: pool addresses listed "
            "in §2. Limitation: the search is provider-bounded; an "
            "incomplete search is not proof no other pools exist."
        )
    for obs in observations:
        if obs.error:
            findings.append(
                f"- UNKNOWN — liquidity for `{obs.pool}`: the "
                f"measurement failed ({obs.error}). No liquidity "
                "figure is reported for this pool."
            )
        elif obs.classification == "EXACT":
            findings.append(
                f"- VERIFIED — boundary liquidity for `{obs.pool}`: "
                f"{obs.boundary_liquidity_usd} USD at the boundary "
                f"transaction `{obs.boundary_tx_hash}`, classified "
                f"EXACT under rules {obs.classification_version}. "
                "Limitation: the boundary balance is the liquidity "
                "seconds before T as verified by the intervening walk; "
                "it is a measurement, not a safety claim."
            )
        else:
            findings.append(
                f"- OBSERVED — boundary liquidity for `{obs.pool}`: "
                f"{obs.boundary_liquidity_usd or 'UNKNOWN'} USD at "
                f"`{obs.boundary_tx_hash or 'no boundary trade'}`, "
                f"classified {obs.classification or 'UNCLASSIFIED'}. "
                "Limitation: a non-EXACT measurement cannot support "
                "a conclusion beyond insufficient evidence."
            )
    if not findings:
        findings.append("- UNKNOWN — no findings: nothing was established.")
    lines.extend(findings)
    lines.append("")

    # 7. Unknowns and limitations
    lines.append("## 7. Unknowns and limitations")
    lines.append("")
    lines.append(
        "- LaunchLab lineage is UNKNOWN (see §1). No destination pool "
        "is asserted or ruled out."
    )
    lines.append(
        "- The pool list is provider-bounded: an incomplete search is "
        "not proof no other pools exist, and pools outside the D-19 "
        "scope were identified but not measured."
    )
    lines.append(
        "- Current reserve_in_usd is unreliable on long-tail pools "
        "and is never used as historical liquidity; historical "
        "liquidity must not be inferred from trading volume."
    )
    lines.append(
        "- OHLCV was not available in this check (see §3)."
    )
    lines.append(
        "- Verdict rule: when token identity is unresolved or LOW, "
        "required evidence is missing, a required retrieval fails, "
        "or any liquidity measurement is not EXACT, the verdict is "
        "INSUFFICIENT EVIDENCE; otherwise the verdict is a "
        "plain-language summary of the checks actually run."
    )
    lines.append(
        "- No signal is validated. This report contains no numeric "
        "score, no Signal A outcome, and no risk tier."
    )
    lines.append(
        "- A matching name/symbol is not proof of identity, and "
        "nothing here declares the token original or authentic."
    )
    for error in errors:
        lines.append(f"- Retrieval failure: {error}")
    lines.append("")

    # 8. Evidence references
    lines.append("## 8. Evidence references")
    lines.append("")
    if not evidence_entries:
        lines.append("No evidence files were stored for this check.")
    for entry in evidence_entries:
        lines.append(
            f"- `{entry.get('filename', '?')}` — sha256 "
            f"`{entry.get('sha256', '?')}` — "
            f"{entry.get('label', '')} ({entry.get('note', '')})"
        )
    if verdict != INSUFFICIENT_EVIDENCE:
        lines.append("")
        lines.append(
            "Jupiter link-out (not a swap): "
            f"https://jup.ag/tokens/{mint} (full mint shown)"
        )
    lines.append("")

    markdown = "\n".join(lines)
    data = {
        "mint": mint,
        "generated_at_utc": generated_at,
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "verdict_rule": (
            "When token identity is unresolved or LOW, required "
            "evidence is missing, a required retrieval fails, or "
            "any liquidity measurement is not EXACT, the verdict "
            "is INSUFFICIENT EVIDENCE; otherwise the verdict is a "
            "plain-language summary of the checks actually run."
        ),
        "sections": [
            "1. Token identity",
            "2. Pool overview",
            "3. Market activity",
            "4. Liquidity observations",
            "5. Relevant on-chain evidence",
            "6. Findings",
            "7. Unknowns and limitations",
            "8. Evidence references",
        ],
        "identity": resolution.to_dict(),
        "market": [s.to_dict() for s in market_summaries],
        "liquidity_observations": [o.to_dict() for o in observations],
        "errors": errors,
        "evidence_entries": evidence_entries,
    }
    return CheckReport(
        mint=mint, verdict=verdict, verdict_reason=verdict_reason,
        markdown=markdown, data=data,
    )
