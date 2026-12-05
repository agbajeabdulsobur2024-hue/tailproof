"""WS3 — report-level evidence classification (agent spec §7, §16 WS3).

Founder decision 5 (FD-2026-12-04-05) makes VERIFIED / OBSERVED /
INFERRED / UNKNOWN explicit report-level classifications:

- VERIFIED — the required verification process ran and passed.
- OBSERVED — directly returned or recorded by a source, without
  implying independent verification.
- INFERRED — a reasoned conclusion from available observations,
  with the inference and its basis stated explicitly.
- UNKNOWN — insufficient or unavailable evidence; never a
  negative finding.

This module consumes the WS2 evaluator's output
(:func:`backend.agent_evaluator.evaluate` ->
:class:`backend.agent_evaluator.Evaluation`, via ``to_dict()``)
and the deterministic engine's structured report JSON. It does
NOT change the evaluator (which deliberately emits no
classifications) and it does NOT change existing finding labels:
classification is additive. An engine finding keeps its label;
the classifier enriches it with a stable claim id, evidence
status, observation time, source/unit/methodology for its
numerical values, and a rule check against acceptance C18–C25.
Rule breaches are recorded in ``violations`` — never silently
fixed by relabelling — with exactly one exception, stated in
:func:`classify_claim`: an INFERRED claim with no stated basis
is not a valid inference under decision 5, so it is emitted as
UNKNOWN with the violation recorded. Nothing is invented to
fill a category: where no current finding qualifies as
INFERRED, the output says so explicitly (``inferred_claims``
is empty and ``inferred_note`` states why).
"""

from __future__ import annotations

import re

__all__ = [
    "CLASSIFICATIONS",
    "classify_claim",
    "classify_report",
]

CLASSIFICATIONS = ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")

_COIN_GECKO_ATTRIBUTION = "Powered by CoinGecko"

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _slug(text: str) -> str:
    slug = _NON_ALNUM.sub("-", (text or "claim").lower()).strip("-")
    return slug or "claim"


def _attribution_status(report: dict) -> dict:
    """C25: CoinGecko attribution present in relevant outputs.

    The real report carries ``attribution`` as a dict
    (``{"market_data": ..., "on_chain_evidence": ...}``); older
    fixtures carry it as a plain string. Both shapes are read.
    Attribution is required only when CoinGecko-derived data is
    actually presented (identity pools, market summaries, or a
    token name from the token endpoint).
    """
    identity = report.get("identity") or {}
    has_coingecko_data = bool(
        report.get("market")
        or identity.get("pools")
        or identity.get("name") is not None
    )
    attribution = report.get("attribution")
    if isinstance(attribution, dict):
        market_data = attribution.get("market_data") or ""
    elif isinstance(attribution, str):
        market_data = attribution
    else:
        market_data = ""
    if _COIN_GECKO_ATTRIBUTION in market_data:
        return {
            "market_data": market_data,
            "status": "present",
        }
    if not has_coingecko_data:
        return {
            "market_data": market_data or (
                "CoinGecko data unavailable in this check"
            ),
            "status": "not_applicable",
        }
    return {"market_data": market_data, "status": "absent"}


def classify_claim(finding: dict, *, index: int,
                   generated_at: str | None) -> tuple[dict, list[dict]]:
    """Classify one engine structured finding.

    Returns ``(claim, violations)``. The finding's label is
    preserved as the claim classification, except for an
    INFERRED finding with no stated inference basis: decision 5
    requires the inference and its basis to be stated
    explicitly, so a baseless INFERRED is emitted as UNKNOWN
    with a ``C18`` violation recorded — the relabel is explicit
    in the output, never silent. A VERIFIED/OBSERVED finding
    with no evidence refs keeps its label and gains a ``C18``
    violation: the classifier never silently downgrades an
    engine finding (the identity artifact fix in WS3 means no
    current engine finding should trip this).
    """
    violations: list[dict] = []
    label = (finding.get("label") or "UNKNOWN").upper()
    subject = finding.get("subject") or "unspecified"
    refs = list(finding.get("evidence_refs") or [])
    basis = finding.get("inference_basis") or finding.get("basis")
    if label not in CLASSIFICATIONS:
        violations.append({
            "rule": "C18",
            "detail": (
                f"finding {subject!r} carries unknown classification "
                f"{label!r}; treated as UNKNOWN."
            ),
        })
        label = "UNKNOWN"
    if label == "INFERRED" and not basis:
        violations.append({
            "rule": "C18",
            "detail": (
                f"finding {subject!r} is labelled INFERRED with no "
                "stated inference basis; an inference without its "
                "basis stated is emitted as UNKNOWN, not as a "
                "verified observation."
            ),
        })
        label = "UNKNOWN"
    if label in ("VERIFIED", "OBSERVED") and not refs:
        violations.append({
            "rule": "C18",
            "detail": (
                f"{label} finding {subject!r} has no evidence "
                "reference; every material claim needs evidence "
                "refs or an explicit inference explanation."
            ),
        })
        evidence_status = "missing"
    elif label == "UNKNOWN":
        # UNKNOWN needs an explanation (the finding text), not refs:
        # missing evidence is never described as evidence of
        # absence (C24).
        evidence_status = "not_applicable"
    else:
        evidence_status = "present"
    claim = {
        "id": f"claim-{index + 1:02d}-{_slug(subject)}",
        "subject": subject,
        "classification": label,
        "text": finding.get("text") or "",
        "evidence_refs": refs,
        "evidence_status": evidence_status,
        "inference_basis": basis if label == "INFERRED" else None,
        "observed_at": generated_at,
        "limitation": finding.get("limitation"),
    }
    return claim, violations


def _numeric_values(report: dict) -> tuple[list[dict], list[str],
                                           list[dict]]:
    """C19/C20: every numerical value with source, unit,
    observation time, methodology/version — and a freshness
    label (C21). Values the engine reports as missing are not
    numbers: they go to ``unknowns`` (missing is never zero).
    """
    values: list[dict] = []
    unknowns: list[str] = []
    violations: list[dict] = []
    generated_at = report.get("generated_at_utc")
    for obs in report.get("liquidity_observations") or []:
        if not isinstance(obs, dict):
            continue
        pool = obs.get("pool") or "unknown pool"
        version = obs.get("classification_version") or "current rules"
        horizon = obs.get("horizon_iso")
        liquidity = obs.get("boundary_liquidity_usd")
        if liquidity is None:
            unknowns.append(
                f"boundary liquidity for {pool}: UNKNOWN (missing "
                "data is never zero)"
            )
        else:
            values.append({
                "id": f"numeric-boundary-liquidity-{_slug(pool)}",
                "subject": f"boundary liquidity for {pool}",
                "value": str(liquidity),
                "unit": "USD",
                "source": (
                    "Route C measurement (CoinGecko trades/range + "
                    "Solana RPC vault walk)"
                ),
                "observed_at": horizon,
                "freshness": (
                    "boundary balance seconds before T "
                    f"(horizon {horizon})"
                    if horizon else "observation time not recorded"
                ),
                "methodology": (
                    "boundary-trade vault balance, verified by the "
                    f"intervening walk; classification rules {version}"
                ),
                "classification": (
                    "VERIFIED" if obs.get("classification") == "EXACT"
                    else "OBSERVED"
                ),
            })
        gap = obs.get("side_gap_pct")
        if gap is not None:
            values.append({
                "id": f"numeric-side-gap-{_slug(pool)}",
                "subject": f"side gap for {pool}",
                "value": str(gap),
                "unit": "percent",
                "source": (
                    "Route C measurement (CoinGecko trades/range + "
                    "Solana RPC vault walk)"
                ),
                "observed_at": horizon,
                "freshness": (
                    f"measured at horizon {horizon}"
                    if horizon else "observation time not recorded"
                ),
                "methodology": (
                    "two-sided vault balance disagreement; "
                    f"classification rules {version}"
                ),
                "classification": (
                    "VERIFIED" if obs.get("classification") == "EXACT"
                    else "OBSERVED"
                ),
            })
        if horizon is None and liquidity is not None:
            violations.append({
                "rule": "C19",
                "detail": (
                    f"boundary liquidity for {pool} has no horizon "
                    "(observation time) recorded."
                ),
            })
    for summary in report.get("market") or []:
        if not isinstance(summary, dict):
            continue
        pool = summary.get("pool") or "unknown pool"
        window = (
            f"{summary.get('from_iso')} → {summary.get('to_iso')}"
        )
        volume = summary.get("volume_usd")
        if summary.get("trade_count") is None:
            unknowns.append(
                f"market volume for {pool}: UNKNOWN (missing data "
                "is never zero)"
            )
        elif volume is not None:
            completeness = (
                "complete"
                if summary.get("volume_complete")
                else "PARTIAL lower bound"
            )
            values.append({
                "id": f"numeric-market-volume-{_slug(pool)}",
                "subject": f"market volume for {pool}",
                "value": str(volume),
                "unit": "USD",
                "source": "CoinGecko trades/range",
                "observed_at": window,
                "freshness": (
                    f"window {window}; {completeness}"
                    + (
                        " (page-capped fetch; the true window total "
                        "is unknown)"
                        if not summary.get("volume_complete") else ""
                    )
                ),
                "methodology": (
                    "windowed trade fetch, "
                    f"{summary.get('pages_fetched') or '?'} page(s); "
                    "volume is a lower bound when PARTIAL"
                ),
                "classification": "OBSERVED",
            })
        trades = summary.get("trade_count")
        if trades is not None:
            values.append({
                "id": f"numeric-trade-count-{_slug(pool)}",
                "subject": f"trade count for {pool}",
                "value": str(trades),
                "unit": "trades",
                "source": "CoinGecko trades/range",
                "observed_at": window,
                "freshness": f"window {window}",
                "methodology": (
                    "count of trades retrieved in the windowed fetch"
                ),
                "classification": "OBSERVED",
            })
        for field, label in (
            ("current_price_usd", "current price"),
            ("current_fdv_usd", "current FDV"),
        ):
            current = summary.get(field)
            if current is None:
                continue
            values.append({
                "id": f"numeric-{_slug(label)}-{_slug(pool)}",
                "subject": f"{label} for {pool}",
                "value": str(current),
                "unit": "USD",
                "source": "CoinGecko pool state",
                "observed_at": generated_at,
                "freshness": (
                    "CURRENT pool state at check time "
                    f"(as of {generated_at}); never used as history"
                ),
                "methodology": "provider-reported current pool state",
                "classification": "OBSERVED",
            })
    return values, unknowns, violations


def _coverage_matrix(report: dict) -> list[dict]:
    """§7.5 item 8: structured evidence coverage and freshness.

    Statuses: available / partial / unavailable / not_collected.
    A missing area is reported as missing — never as evidence
    that the thing does not exist (C24).
    """
    generated_at = report.get("generated_at_utc")
    identity = report.get("identity") or {}
    confidence = identity.get("confidence")
    pools = identity.get("pools") or []
    market = report.get("market") or []
    observations = report.get("liquidity_observations") or []
    solana_mint = report.get("solana_mint")
    matrix: list[dict] = [
        {
            "area": "token_identity",
            "status": (
                "available" if confidence in ("HIGH", "MEDIUM")
                else "partial" if confidence == "LOW"
                else "unavailable"
            ),
            "source": "CoinGecko token endpoint + token→pools",
            "observed_at": generated_at,
            "freshness": "resolved at check time",
            "note": f"identity confidence {confidence or 'UNKNOWN'}",
        },
        {
            "area": "pool_discovery",
            "status": (
                "unavailable" if identity.get("pools_error")
                else "partial" if not identity.get("pools_complete", True)
                else "available" if pools else "not_collected"
            ),
            "source": "CoinGecko token→pools",
            "observed_at": generated_at,
            "freshness": (
                f"{len(pools)} pool(s) discovered"
                + (
                    "; pool list may be incomplete"
                    if not identity.get("pools_complete", True) else ""
                )
            ),
            "note": (
                identity.get("pools_error")
                or "pool discovery result for this mint"
            ),
        },
        {
            "area": "market_context",
            "status": (
                "available" if market and all(
                    s.get("volume_complete")
                    for s in market if isinstance(s, dict)
                )
                else "partial" if market
                else "not_collected"
            ),
            "source": "CoinGecko trades/range",
            "observed_at": generated_at,
            "freshness": (
                "market window(s) as reported in §3"
                if market else "no market summary produced"
            ),
            "note": (
                "market volume is a PARTIAL lower bound where "
                "page-capped"
                if market and not all(
                    s.get("volume_complete")
                    for s in market if isinstance(s, dict)
                )
                else "market context as collected"
            ),
        },
        {
            "area": "liquidity_measurement",
            "status": (
                "available" if observations and all(
                    o.get("classification") == "EXACT"
                    for o in observations if isinstance(o, dict)
                )
                else "partial" if observations
                else "not_collected"
            ),
            "source": "Route C (CoinGecko trades/range + Solana RPC)",
            "observed_at": generated_at,
            "freshness": (
                f"{len(observations)} measurement(s)"
                if observations else "no measurement performed"
            ),
            "note": (
                "non-EXACT measurements cannot support a "
                "conclusion beyond insufficient evidence"
                if observations and not all(
                    o.get("classification") == "EXACT"
                    for o in observations if isinstance(o, dict)
                )
                else "measurements as classified"
            ),
        },
        {
            "area": "on_chain_evidence",
            "status": (
                "available" if any(
                    o.get("boundary_tx_hash")
                    for o in observations if isinstance(o, dict)
                ) or (solana_mint and not solana_mint.get("error"))
                else "not_collected"
            ),
            "source": "Solana RPC (getTransaction / getAccountInfo)",
            "observed_at": generated_at,
            "freshness": (
                "boundary transaction + vault walk where measured"
                if observations else "no on-chain evidence produced"
            ),
            "note": "independent Solana evidence; complements CoinGecko",
        },
    ]
    return matrix


def _normalise_action_trace(action_trace: list | None) -> list[dict]:
    """§7.5 item 11: concise action trace.

    Accepts WS1 action records (``{action_id, kind, status,
    payload: {tool, arguments}, created_at}``) or WS2 observation
    envelopes (``{action_id, tool_name, status, completed_at}``).
    The trace states what the agent did; it never carries model
    chain-of-thought. Recovery checkpoints (``kind:
    "checkpoint"``) are not agent actions and are omitted — the
    trace is the concise §7.5 item 11 record, not the full
    recovery log.
    """
    trace: list[dict] = []
    for entry in action_trace or []:
        if not isinstance(entry, dict):
            continue
        payload = entry.get("payload") or {}
        tool = payload.get("tool") or entry.get("tool_name")
        if tool is None:
            continue
        trace.append({
            "action_id": entry.get("action_id"),
            "tool": tool,
            "kind": entry.get("kind") or "tool_call",
            "status": entry.get("status"),
            "created_at": (
                entry.get("created_at") or entry.get("completed_at")
            ),
        })
    return trace


def _completion_from_evaluation(evaluation: dict | None) -> dict:
    """§7.5 item 12: partial completion status with reason.

    The evaluator's decision is the completion status:
    complete / partial / failed / needs_input. Without an
    evaluator record, completion is unknown — stated as such,
    never assumed complete.
    """
    if not evaluation:
        return {
            "status": "unknown",
            "reason": (
                "No evaluator record was supplied with this report; "
                "completion was not established."
            ),
        }
    decision = evaluation.get("decision") or "unknown"
    reason = evaluation.get("reason") or ""
    if decision == "needs_input":
        return {
            "status": "partial",
            "reason": reason + " (awaiting user input)",
        }
    if decision in ("complete", "partial", "failed"):
        return {"status": decision, "reason": reason}
    return {"status": "unknown", "reason": reason or str(decision)}


def classify_report(report: dict | None, evaluation: dict | None = None,
                    *, action_trace: list | None = None) -> dict:
    """Classify one engine report at report level (decision 5).

    ``report`` is the engine's JSON report dict (``report.data``);
    ``None`` when no report exists (investigation failed or never
    started) — the output then carries zero claims and the gaps
    as UNKNOWNs. ``evaluation`` is the WS2 evaluator's
    ``to_dict()`` output. ``action_trace`` is the WS1 action
    records (or observation envelopes) for §7.5 item 11.

    The engine verdict is carried unchanged: classification
    never upgrades or downgrades it. Conflicts from the
    evaluation are surfaced as UNKNOWN conflict claims (C22),
    never silently reconciled. Gaps become UNKNOWN claims whose
    text states what was not established — never a claim that
    the thing does not exist (C24).
    """
    report = dict(report or {})
    evaluation = dict(evaluation or {})
    generated_at = report.get("generated_at_utc")
    violations: list[dict] = []
    claims: list[dict] = []
    for index, finding in enumerate(report.get("findings") or []):
        if not isinstance(finding, dict):
            continue
        claim, claim_violations = classify_claim(
            finding, index=index, generated_at=generated_at,
        )
        claims.append(claim)
        violations.extend(claim_violations)
    numeric_values, numeric_unknowns, numeric_violations = (
        _numeric_values(report)
    )
    violations.extend(numeric_violations)
    # Conflicts (C22): surfaced, with an UNKNOWN claim each.
    conflicts = list(evaluation.get("conflicts") or [])
    for conflict in conflicts:
        if not isinstance(conflict, dict):
            continue
        detail = conflict.get("detail") or str(conflict)
        claims.append({
            "id": f"claim-{len(claims) + 1:02d}-conflict-"
                  f"{_slug(conflict.get('kind') or 'conflict')}",
            "subject": "conflicting observations",
            "classification": "UNKNOWN",
            "text": (
                f"{detail} Unresolved: neither source is treated "
                "as authoritative."
            ),
            "evidence_refs": [],
            "evidence_status": "not_applicable",
            "inference_basis": None,
            "observed_at": generated_at,
            "limitation": "conflict unresolved; no reconciliation applied.",
        })
    # Gaps (C24): UNKNOWN claims — what was not established.
    unknowns: list[str] = list(numeric_unknowns)
    for gap in evaluation.get("gaps") or []:
        if isinstance(gap, dict):
            unknowns.append(
                f"{gap.get('what') or gap.get('criterion')}: "
                f"{gap.get('why') or 'not established'} — this is "
                "not evidence that it does not exist."
            )
    for unknown in evaluation.get("unknowns") or []:
        if unknown not in unknowns:
            unknowns.append(str(unknown))
    inferred = [c for c in claims if c["classification"] == "INFERRED"]
    attribution = _attribution_status(report)
    if attribution["status"] == "absent":
        violations.append({
            "rule": "C25",
            "detail": (
                "CoinGecko-derived market data is presented but "
                "CoinGecko attribution is absent from the report."
            ),
        })
    return {
        "mint": report.get("mint"),
        "generated_at_utc": generated_at,
        # The verdict is the engine's, unchanged: classification
        # describes evidence; it never re-decides the verdict.
        "verdict": report.get("verdict"),
        "verdict_source": "deterministic engine report (unchanged)",
        "completion": _completion_from_evaluation(evaluation),
        "claims": claims,
        "numeric_values": numeric_values,
        "inferred_claims": inferred,
        "inferred_note": (
            "No finding in this report qualifies as INFERRED under "
            "founder decision 5: the deterministic engine emits "
            "VERIFIED / OBSERVED / UNKNOWN only, and no reasoned "
            "conclusion from observations was presented. Nothing "
            "was invented to fill the INFERRED category."
            if not inferred else
            f"{len(inferred)} INFERRED claim(s); each states its "
            "inference and its basis explicitly."
        ),
        "coverage": _coverage_matrix(report),
        "conflicts": conflicts,
        "unknowns": unknowns,
        "action_trace": _normalise_action_trace(action_trace),
        "attribution": attribution,
        "violations": violations,
    }
