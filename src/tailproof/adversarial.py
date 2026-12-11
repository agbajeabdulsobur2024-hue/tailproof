"""Adversarial investigation — bounded first slice (Ko-Rema).

A deterministic pass inside the investigation/report path that
actively tries to disprove the conclusion before it is served.
For each material finding it states the challenge — what evidence
would overturn the finding, and whether that evidence exists in
the record — and records what challenged the conclusion, what
survived, what did not, and why the final interpretation was
retained or must be revised.

Design (founder go-ahead 11 Dec 2026, bounded scope; methodology
proposal §17 decisions D-1 to D-13 — no new thresholds):

- Deterministic authority only. Every challenge is derived from
  evidence already in the record by the stated rules below. No
  free-form model opinion, no invented challenges or evidence, no
  new data sources, no safety score.
- Surviving a challenge never means safe. The wording says so in
  every rendered review, and a survived challenge is always scoped
  to what was actually measured (one pool, one census, one pair of
  observations) — never token-wide beyond coverage.
- Unknowns stay unknown. A challenge that cannot be run for lack
  of evidence is recorded as ``not_run`` with the reason; absence
  of overturning evidence is never presented as proof.
- Assessment and verdict stay independent: the verdict is read
  only to disclose when it sits beside the assessment (for
  example High risk beside INSUFFICIENT EVIDENCE); it never gates
  or alters the assessment, and no verdict gate is introduced.
- This slice is report-only. It never edits the conclusion. When
  a challenge does not survive, the review records the conclusion
  as not retained as stated and names the only revision route:
  the existing R6 mechanism (``revise_conclusion`` /
  ``apply_conclusion_revision`` in :mod:`tailproof.report`), which
  revises the conclusion when a follow-up investigation brings new
  evidence, preserving the previous conclusion in
  ``conclusion_history``. There is no parallel revision path, and
  the stored record is never rewritten: fresh reports carry the
  review from generation time, and records stored before it
  existed gain it at serve time, derived from their own stored
  report dict by this same builder.
- Manipulation-cost findings are challenged only when a
  ``manipulation_cost`` section is present in the record. That
  section is not in main at this slice's integration point, so on
  current records the exclusion is stated plainly in the review
  rather than silently omitted.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .disagreement import PRICE_MATERIAL_BPS, price_verification_records

__all__ = [
    "build_adversarial_review",
    "render_adversarial_lines",
]

# Challenge outcomes. ``survived`` is always scoped to the measured
# basis named in the challenge; it never means safe.
SURVIVED = "survived"
DID_NOT_SURVIVE = "did_not_survive"
NOT_RUN = "not_run"

DOES_NOT_ESTABLISH = (
    "Surviving these challenges does not mean the token is safe. "
    "It means only that the evidence in this record did not "
    "overturn the finding as scoped. A challenge that was not run "
    "establishes nothing, and no challenge here establishes "
    "whether manipulation occurred or whether to trade."
)

_R6_NOTE = (
    "This review does not edit the conclusion. If a challenge "
    "does not survive, the conclusion is recorded here as not "
    "retained as stated, and it is revised only through the "
    "existing R6 mechanism when a follow-up investigation brings "
    "new evidence — the previous conclusion is preserved in the "
    "conclusion history, never silently overwritten."
)


def _dec(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


def _challenge(
    *,
    challenge_id: str,
    subject: str,
    finding: str,
    challenge: str,
    evidence_in_record: str,
    outcome: str,
    outcome_reason: str,
    effect_on_conclusion: str,
    evidence_refs: list[str] | None = None,
) -> dict:
    return {
        "id": challenge_id,
        "subject": subject,
        "finding": finding,
        "challenge": challenge,
        "evidence_in_record": evidence_in_record,
        "outcome": outcome,
        "outcome_reason": outcome_reason,
        "effect_on_conclusion": effect_on_conclusion,
        "evidence_refs": list(evidence_refs or []),
    }


def _risk_fact(report: dict, fact_id: str) -> dict | None:
    for fact in _list(report.get("risk_facts")):
        if isinstance(fact, dict) and fact.get("id") == fact_id:
            return fact
    return None


# ---------------------------------------------------------------------------
# 1. Liquidity lock, challenged by its on-chain basis.
# ---------------------------------------------------------------------------

def _lock_challenge(report: dict) -> dict:
    subject = "Liquidity lock"
    challenge = (
        "The lock finding would be overturned by LP tokens in "
        "circulation (LP mint supply above zero, or an LP holder "
        "with a balance), by an incomplete or unreconciled LP "
        "holder walk, or by pools the check could not determine. "
        "It would also be weakened as a token-wide claim by "
        "discovered pools the lock check never attempted."
    )
    lock = report.get("liquidity_lock")
    fact = _risk_fact(report, "liquidity_lock")
    if not isinstance(lock, dict) or not _list(lock.get("pools")):
        return _challenge(
            challenge_id="liquidity_lock",
            subject=subject,
            finding=(
                "No liquidity-lock finding is stated in this "
                "record; the lock status is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=(
                "No liquidity-lock record is present, so there is "
                "no on-chain basis in this record to test."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: there is no lock finding to challenge. "
                "The unknown lock status stays unknown and is "
                "carried in the conclusion's unresolved questions "
                "where the conclusion lists it."
            ),
            effect_on_conclusion=(
                "None beyond the unknown already recorded; "
                "nothing about lock status is established."
            ),
            evidence_refs=["risk_facts: liquidity_lock"]
            if fact else [],
        )
    pools = [p for p in _list(lock.get("pools")) if isinstance(p, dict)]
    determined = [
        p for p in pools if p.get("status") in ("locked", "unlocked")
    ]
    unresolved = [p for p in pools if p.get("status") == "unresolved"]
    discovered = len(
        _list(_dict(report.get("identity")).get("pools"))
    )
    problems: list[str] = []
    basis: list[str] = []
    for pool in determined:
        name = pool.get("pool") or "unknown pool"
        if pool.get("status") == "locked":
            supply = pool.get("lp_mint_supply")
            holders = pool.get("lp_holder_count")
            if supply is None or holders is None:
                problems.append(
                    f"pool `{name}` is stated locked but its LP "
                    "mint supply / holder count basis is not in "
                    "the record"
                )
            elif supply != 0 or holders != 0:
                problems.append(
                    f"pool `{name}` is stated locked but the "
                    f"record shows LP mint supply {supply} and "
                    f"{holders} LP holder(s)"
                )
            else:
                basis.append(
                    f"pool `{name}` locked: LP mint supply 0, "
                    "no LP holder with a balance"
                )
            if pool.get("lp_walk_complete") is not True:
                problems.append(
                    f"the LP holder walk for pool `{name}` is "
                    "not recorded complete"
                )
            if pool.get("lp_supply_reconciled") is not True:
                problems.append(
                    f"the LP supply for pool `{name}` is not "
                    "recorded reconciled against the holder walk"
                )
        else:  # unlocked
            holders = pool.get("lp_holder_count")
            if not holders:
                problems.append(
                    f"pool `{name}` is stated unlocked but no LP "
                    "holder is recorded"
                )
            else:
                basis.append(
                    f"pool `{name}` unlocked: {holders} LP "
                    "holder(s) can burn LP tokens to withdraw "
                    "liquidity"
                )
    if unresolved:
        problems.append(
            f"{len(unresolved)} pool(s) in the lock check were "
            "unresolved, so nothing is established about their "
            "lock status"
        )
    if fact is not None and determined and (
        fact.get("classification") == "UNKNOWN"
    ):
        problems.append(
            "the risk-relevant facts still call the lock status "
            "UNKNOWN while the lock record determines a pool — "
            "the two parts of the record contradict each other"
        )
    scope = (
        f"The lock check determined {len(determined)} pool(s)"
        + (
            f" of {discovered} discovered pools; the remaining "
            "discovered pools were not determined by this check, "
            "so the finding is pool-scoped, never token-wide."
            if discovered > len(determined)
            else "."
        )
    )
    finding = (
        "; ".join(basis)
        if basis
        else "A liquidity-lock finding is stated for "
        f"{len(determined)} pool(s)."
    )
    if problems:
        return _challenge(
            challenge_id="liquidity_lock",
            subject=subject,
            finding=finding,
            challenge=challenge,
            evidence_in_record="; ".join(problems) + ". " + scope,
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "The on-chain basis in the record does not "
                "support the lock finding as stated: "
                + "; ".join(problems)
                + "."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the lock "
                "finding as stated. It is not edited here; "
                "revision, if the evidence changes, goes through "
                "R6 on a follow-up investigation."
            ),
            evidence_refs=["liquidity_lock", "risk_facts: liquidity_lock"],
        )
    return _challenge(
        challenge_id="liquidity_lock",
        subject=subject,
        finding=finding,
        challenge=challenge,
        evidence_in_record=(
            "The basis is present and consistent: "
            + "; ".join(basis)
            + ", with the holder walk complete and the LP supply "
            "reconciled. " + scope
            + " No recognised locker-program registry is "
            "consulted, so an LP holder that is a locker program "
            "would be reported as a holder, not as a lock."
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "No overturning evidence exists in the record for "
            "the determined pool(s). This survives only as a "
            "pool-scoped statement about LP tokens at the "
            "observation time; it does not mean the token is "
            "safe."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the lock finding for "
            "the determined pool(s) only."
        ),
        evidence_refs=["liquidity_lock", "risk_facts: liquidity_lock"],
    )


# ---------------------------------------------------------------------------
# 2. Concentration, challenged by the holder census.
# ---------------------------------------------------------------------------

def _concentration_challenge(report: dict) -> dict:
    subject = "Holder concentration"
    challenge = (
        "The concentration finding would be overturned by an "
        "incomplete holder census, by a census whose balances do "
        "not reconcile with the token supply, or by internally "
        "inconsistent distribution shares. As a claim about "
        "control it would also be overturned by evidence that "
        "separate owners act together — the census counts owners, "
        "not common control."
    )
    census = _dict(report.get("holder_census"))
    if census.get("status") != "complete":
        reason = census.get("error") or (
            "no completed holder census is in this record"
        )
        return _challenge(
            challenge_id="concentration",
            subject=subject,
            finding=(
                "No concentration finding is established in this "
                "record."
            ),
            challenge=challenge,
            evidence_in_record=(
                f"The holder census is not complete: {reason}."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: without a completed census there is no "
                "concentration finding to challenge, and "
                "concentration stays unknown — it is not treated "
                "as low or as high."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on any "
                "concentration claim from this record."
            ),
            evidence_refs=["holder_census"],
        )
    shares = [
        _dec(census.get(key))
        for key in (
            "top_10_share_pct",
            "top_25_share_pct",
            "top_50_share_pct",
            "top_100_share_pct",
        )
    ]
    problems: list[str] = []
    if census.get("supply_match") is not True:
        problems.append(
            "the census balances are not recorded as reconciling "
            "with the token supply"
        )
    if any(share is None for share in shares):
        problems.append(
            "one or more distribution shares are missing from "
            "the completed census"
        )
    elif shares != sorted(shares) or shares[-1] > 100:
        problems.append(
            "the distribution shares are internally inconsistent "
            "(top-10 / 25 / 50 / 100 must not decrease and must "
            "not exceed 100% of supply)"
        )
    top10 = shares[0]
    finding = (
        f"Top-10 holders hold {top10:.2f}% of supply across "
        f"{census.get('holder_count')} holders (completed census, "
        f"observed {census.get('observed_at_utc') or 'time not recorded'})."
        if top10 is not None
        else "A concentration finding is stated from the census."
    )
    deployer = _risk_fact(report, "deployer_share")
    control_note = (
        "The deployer's total share of supply is UNKNOWN (no "
        "multi-wallet attribution source is wired into this "
        "check), so the census does not establish that separate "
        "owners are independent of each other or of the deployer."
        if deployer is not None
        and deployer.get("classification") == "UNKNOWN"
        else "The census counts owners; it does not by itself "
        "establish whether separate owners act together."
    )
    if problems:
        return _challenge(
            challenge_id="concentration",
            subject=subject,
            finding=finding,
            challenge=challenge,
            evidence_in_record="; ".join(problems) + ".",
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "The census in the record does not support the "
                "concentration finding as stated: "
                + "; ".join(problems)
                + "."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the "
                "concentration finding as stated; revision goes "
                "through R6 on new evidence, not an edit here."
            ),
            evidence_refs=["holder_census"],
        )
    return _challenge(
        challenge_id="concentration",
        subject=subject,
        finding=finding,
        challenge=challenge,
        evidence_in_record=(
            "The census is complete, its balances reconcile "
            "with supply, and the distribution shares are "
            "internally consistent. " + control_note
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "No overturning evidence exists in the record for "
            "the per-owner distribution as measured. This "
            "survives only as a statement about recorded owners "
            "at the census time; it does not establish common "
            "control or its absence, and it does not mean the "
            "token is safe."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the concentration "
            "finding as a per-owner distribution only."
        ),
        evidence_refs=[
            "holder_census",
            "risk_facts: largest_accounts",
        ],
    )


# ---------------------------------------------------------------------------
# 3. Price, challenged by disagreement residuals and comparability.
# ---------------------------------------------------------------------------

def _price_challenge(report: dict) -> dict:
    subject = "Reported price"
    challenge = (
        "Support for the reported price would be overturned by a "
        "material impact-adjusted residual between comparable "
        "observations (material above "
        f"{PRICE_MATERIAL_BPS} bps, the founder-approved D-4 "
        "threshold), or by the observations turning out not to "
        "be comparable — different pools, a route that is not "
        "solely the measured pool, or observation times outside "
        "the comparison window."
    )
    pairs = [
        record
        for record in _list(report.get("disagreements"))
        if isinstance(record, dict)
        and isinstance(record.get("price_verification"), dict)
    ]
    derived_note = ""
    if not pairs:
        # Records stored before the price-verification pairs were
        # carried in §11: derive the pairs from the stored exit
        # tiers with the same builder §11 uses. The spot
        # observation time is not stored in the report, so
        # comparability cannot be established for these records
        # and the residuals stay unassessed arithmetic.
        pairs = price_verification_records(
            report.get("executability")
            if isinstance(report.get("executability"), dict)
            else None
        )
        derived_note = (
            " This record carries no price-verification pair in "
            "its source disagreements, so the pairs were derived "
            "from its stored exit tiers; the spot observation "
            "time is not stored in the report."
        )
    comparable = [
        p for p in pairs if p["price_verification"].get("comparable")
    ]
    residuals = []
    for pair in pairs:
        difference = _dict(pair["price_verification"].get("difference"))
        if difference.get("residual_bps") is not None:
            tier = pair["price_verification"].get("tier_usd")
            residuals.append(
                f"${tier} tier residual "
                f"{difference['residual_bps']} bps"
            )
    residual_text = (
        "Impact-adjusted residuals in the record: "
        + "; ".join(residuals)
        + "."
        if residuals
        else "No impact-adjusted residual is in the record."
    )
    if not comparable:
        reasons = []
        for pair in pairs:
            verification = pair["price_verification"]
            reason = verification.get("resolution_reason")
            if reason and reason not in reasons:
                reasons.append(reason)
        return _challenge(
            challenge_id="price",
            subject=subject,
            finding=(
                "No finding that the reported price is supported "
                "by an independent observation is established in "
                "this record."
            ),
            challenge=challenge,
            evidence_in_record=(
                residual_text
                + " None of the observation pairs is comparable, "
                "so no residual is assessed: "
                + (" ".join(reasons) if reasons else
                   "comparability is not established.")
                + derived_note
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: without comparable observations the "
                "price challenge cannot be assessed. The "
                "residual arithmetic is shown unassessed; it is "
                "neither agreement nor disagreement, and the "
                "absence of a comparison is not evidence the "
                "price is wrong."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the reported "
                "price being independently supported."
            ),
            evidence_refs=[
                "disagreements: pool_price_spot_vs_execution",
                "executability",
            ],
        )
    material = [
        p for p in comparable
        if _dict(p["price_verification"].get("materiality")).get(
            "exceeds_materiality"
        )
    ]
    if material:
        bands = ", ".join(
            f"${p['price_verification'].get('tier_usd')} tier "
            f"{_dict(p['price_verification'].get('difference')).get('residual_bps')} bps "
            f"({_dict(p['price_verification'].get('materiality')).get('band')})"
            for p in material
        )
        return _challenge(
            challenge_id="price",
            subject=subject,
            finding=(
                "The reported price is presented beside an "
                "independent execution price for the measured "
                "pool."
            ),
            challenge=challenge,
            evidence_in_record=(
                f"Comparable observations disagree materially: "
                f"{bands}. {residual_text}"
            ),
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "A material residual between comparable "
                "observations overturns support for the reported "
                "price: neither source is treated as the correct "
                "one. A price disagreement is not, by itself, "
                "evidence that manipulation occurred."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the reported "
                "price; the disagreement stays UNKNOWN until "
                "fresh comparable observations resolve it, and "
                "any conclusion revision goes through R6."
            ),
            evidence_refs=[
                "disagreements: pool_price_spot_vs_execution"
            ],
        )
    return _challenge(
        challenge_id="price",
        subject=subject,
        finding=(
            "The reported price is supported by an independent "
            "execution price for the measured pool."
        ),
        challenge=challenge,
        evidence_in_record=(
            f"{len(comparable)} comparable pair(s) agree within "
            f"materiality after impact adjustment. {residual_text}"
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "No material residual exists between the comparable "
            "observations in the record. Agreement does not "
            "establish the price is correct — two reads can "
            "share a stale pool state — and it does not mean "
            "the token is safe."
        ),
        effect_on_conclusion=(
            "The conclusion may treat the measured pool's price "
            "as supported by an independent observation at the "
            "observation times only."
        ),
        evidence_refs=["disagreements: pool_price_spot_vs_execution"],
    )


# ---------------------------------------------------------------------------
# 4. Executable depth, challenged by coverage and interpolation bounds.
# ---------------------------------------------------------------------------

def _depth_challenge(report: dict) -> dict:
    subject = "Executable depth"
    challenge = (
        "The depth finding would be overturned as a token-wide "
        "claim by unmeasured discovered pools, and as a pool "
        "claim by an estimate extrapolated beyond the measured "
        "tiers or interpolated outside its bracketing tiers. "
        "Between tiers the figure is a linear interpolation — "
        "an estimate from two measurements, not a measurement; "
        "beyond the largest tier only a lower bound is stated."
    )
    depth = _dict(report.get("executable_liquidity"))
    coverage = _dict(depth.get("coverage"))
    measured = coverage.get("pools_measured")
    discovered = coverage.get("pools_discovered")
    if depth.get("status") not in ("ok", "partial") or not measured:
        return _challenge(
            challenge_id="executable_depth",
            subject=subject,
            finding=(
                "No executable-depth finding is established in "
                "this record; exit depth is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=(
                "No usable exit size was quoted for a measured "
                f"pool ({measured or 0} of "
                f"{discovered if discovered is not None else 'unknown'} "
                "discovered pools measured), so there is no "
                "depth figure to test."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: there is no depth finding to "
                "challenge. Unknown depth is not treated as "
                "deep or as shallow."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on any depth or "
                "liquidity figure from this record."
            ),
            evidence_refs=["executable_liquidity"],
        )
    problems: list[str] = []
    token_wide = _dict(depth.get("token_wide"))
    if token_wide.get("statement") is not None and not coverage.get(
        "token_wide_claim_allowed"
    ):
        problems.append(
            "a token-wide liquidity statement is present "
            "although coverage does not allow a token-wide claim"
        )
    estimates = []
    for estimate in _list(depth.get("depth_estimates")):
        if not isinstance(estimate, dict):
            continue
        method = estimate.get("method")
        capital = _dec(estimate.get("capital_usd"))
        brackets = [
            _dec(value)
            for value in _list(estimate.get("bracketing_tiers_usd"))
        ]
        brackets = [value for value in brackets if value is not None]
        estimates.append(
            f"{estimate.get('target_impact_pct')}% impact: "
            f"{method}"
            + (f" ${capital:,.2f}" if capital is not None else "")
        )
        if method not in (
            "interpolated", "lower_bound", "upper_bound",
            "measured_tier", "unknown",
        ):
            problems.append(
                f"a depth estimate uses method {method!r}, "
                "which is not an approved bounded method"
            )
        if (
            method == "interpolated"
            and capital is not None
            and len(brackets) == 2
            and not (min(brackets) <= capital <= max(brackets))
        ):
            problems.append(
                "an interpolated estimate falls outside its "
                "bracketing tiers"
            )
        if (
            method == "lower_bound"
            and capital is not None
            and brackets
            and capital != max(brackets)
        ):
            problems.append(
                "a lower-bound estimate is not the largest "
                "measured tier"
            )
    coverage_text = (
        f"Depth was measured for {measured} of {discovered} "
        "discovered pools"
        + (
            f" ({coverage.get('fraction_pct')}%)"
            if coverage.get("fraction_pct") is not None
            else ""
        )
        + "; the unmeasured pools' depth is UNKNOWN, so no "
        "token-wide or market-wide depth claim survives — the "
        "finding is for the measured pool only. Estimates: "
        + ("; ".join(estimates) if estimates else "none stated")
        + "."
    )
    finding = (
        "Executable exit depth for the measured pool "
        f"`{depth.get('pool')}` at the quote times."
    )
    if problems:
        return _challenge(
            challenge_id="executable_depth",
            subject=subject,
            finding=finding,
            challenge=challenge,
            evidence_in_record=(
                "; ".join(problems) + ". " + coverage_text
            ),
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "The depth evidence does not support the finding "
                "as stated: " + "; ".join(problems) + "."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the depth "
                "finding as stated; revision goes through R6 "
                "on new evidence."
            ),
            evidence_refs=["executable_liquidity"],
        )
    return _challenge(
        challenge_id="executable_depth",
        subject=subject,
        finding=finding,
        challenge=challenge,
        evidence_in_record=coverage_text,
        outcome=SURVIVED,
        outcome_reason=(
            "The pool-scoped depth figures survive: every "
            "estimate is a measured tier, an interpolation "
            "inside its bracketing tiers, or a stated bound, "
            "and no token-wide claim is made. The coverage "
            "challenge overturns any token-wide reading, and "
            "surviving does not mean the token is safe or hard "
            "to move across the market as a whole."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the measured pool's "
            "depth at the quote times only, never on market-wide "
            "liquidity."
        ),
        evidence_refs=["executable_liquidity", "executability"],
    )


# ---------------------------------------------------------------------------
# 5. Source disagreements.
# ---------------------------------------------------------------------------

def _disagreement_challenge(report: dict) -> dict:
    subject = "Source agreement"
    challenge = (
        "Any finding resting on a compared fact would be "
        "overturned by the two sources measuring different "
        "values for it. A pair where one side was not measured "
        "is not agreement; it is an absence of comparison."
    )
    records = [
        record
        for record in _list(report.get("disagreements"))
        if isinstance(record, dict)
    ]
    if not records:
        return _challenge(
            challenge_id="source_agreement",
            subject=subject,
            finding="No source comparison is recorded.",
            challenge=challenge,
            evidence_in_record=(
                "This record carries no source-disagreement "
                "pairs, so agreement was not tested."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: there is no comparison in the record "
                "to challenge findings with."
            ),
            effect_on_conclusion=(
                "No finding gains support from source agreement "
                "in this record."
            ),
            evidence_refs=["disagreements"],
        )
    disagreed = [
        record for record in records
        if record.get("outcome") == "disagree"
    ]
    unmeasured = [
        record for record in records
        if record.get("outcome")
        in ("one_side_unmeasured", "both_unmeasured")
    ]
    agreed = [
        record for record in records
        if record.get("outcome") == "agree"
    ]
    unmeasured_text = (
        " Not compared (one or both sides unmeasured): "
        + ", ".join(
            str(r.get("subject") or r.get("pair_id"))
            for r in unmeasured
        )
        + " — those facts stand on a single source or none, "
        "not on agreement."
        if unmeasured
        else ""
    )
    if disagreed:
        names = ", ".join(
            str(r.get("subject") or r.get("pair_id"))
            for r in disagreed
        )
        return _challenge(
            challenge_id="source_agreement",
            subject=subject,
            finding=(
                "Findings resting on the compared facts as "
                "measured."
            ),
            challenge=challenge,
            evidence_in_record=(
                f"Sources disagree on: {names}. Each disputed "
                "fact is UNKNOWN; neither value is treated as "
                "the correct one." + unmeasured_text
            ),
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "A genuine disagreement overturns any finding "
                "that rests on the disputed fact as settled."
            ),
            effect_on_conclusion=(
                "The conclusion must carry the disputed fact(s) "
                "as unknown; revision goes through R6 when "
                "fresh evidence resolves them."
            ),
            evidence_refs=["disagreements"],
        )
    return _challenge(
        challenge_id="source_agreement",
        subject=subject,
        finding=(
            "Findings resting on the compared facts as measured."
        ),
        challenge=challenge,
        evidence_in_record=(
            f"{len(agreed)} pair(s) agree; no pair disagrees."
            + unmeasured_text
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "No disagreement in the record overturns the "
            "compared facts. Agreement between sources that "
            "read the same underlying data is corroboration, "
            "not independent confirmation, and surviving does "
            "not mean the token is safe."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the agreed facts as "
            "measured; uncompared facts gain no support here."
        ),
        evidence_refs=["disagreements"],
    )


# ---------------------------------------------------------------------------
# 6. The assessment, challenged by every material unknown.
# ---------------------------------------------------------------------------

def _assessment_challenge(report: dict) -> dict:
    subject = "Overall assessment"
    conclusion = _dict(report.get("conclusion"))
    assessment = conclusion.get("assessment")
    challenge = (
        "The assessment would be overturned or changed by "
        "answering a material unknown adversely (for example a "
        "deployer share that turns out to be large), by a "
        "verified finding the assessment does not reflect, or "
        "by reassuring and severity findings that contradict "
        "each other. The verdict does not overturn the "
        "assessment: the two are independent, and neither gates "
        "the other."
    )
    if not assessment:
        return _challenge(
            challenge_id="assessment",
            subject=subject,
            finding="No assessment is stated in this record.",
            challenge=challenge,
            evidence_in_record=(
                "The record carries no conclusion assessment to "
                "challenge."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: there is no assessment to challenge."
            ),
            effect_on_conclusion="None; no assessment is served.",
            evidence_refs=["conclusion"],
        )
    unresolved = [
        item for item in _list(conclusion.get("unresolved"))
        if isinstance(item, str)
    ]
    could_change = [
        item for item in unresolved
        if "could change the assessment" in item
    ]
    unknown_facts = [
        fact.get("id")
        for fact in _list(report.get("risk_facts"))
        if isinstance(fact, dict)
        and fact.get("classification") == "UNKNOWN"
    ]
    severity = [
        item for item in _list(conclusion.get("severity"))
        if isinstance(item, dict)
    ]
    material = [
        item for item in severity
        if item.get("severity_class") == "Material"
    ]
    reassuring_text = " ".join(
        str(item.get("text") or "")
        for item in _list(conclusion.get("reassuring"))
        if isinstance(item, dict)
    )
    problems: list[str] = []
    if material and assessment in (
        "Inconclusive",
        "No major risks identified within the checks completed",
    ):
        problems.append(
            f"{len(material)} Material finding(s) are recorded "
            f"beside an assessment of {assessment!r}, which "
            "does not reflect them"
        )
    if (
        assessment
        == "No major risks identified within the checks completed"
        and (could_change or unknown_facts)
    ):
        problems.append(
            "the top assessment is stated while material "
            "unknowns that could change it remain open"
        )
    for authority in ("mint authority", "freeze authority"):
        present = any(
            authority in str(item.get("finding") or "").lower()
            and "present" in str(item.get("finding") or "").lower()
            for item in material
        )
        disabled = f"{authority} is disabled" in reassuring_text.lower()
        if present and disabled:
            problems.append(
                f"the {authority} is recorded both present "
                "(Material) and disabled (reassuring)"
            )
    verdict = report.get("verdict")
    verdict_note = ""
    if verdict == "INSUFFICIENT EVIDENCE" and assessment not in (
        "Inconclusive",
    ):
        verdict_note = (
            f" The verdict is INSUFFICIENT EVIDENCE beside an "
            f"assessment of {assessment!r}. That is disclosed, "
            "not hidden: the verdict and the assessment are "
            "independent, the verdict does not gate the "
            "assessment, and the assessment rests on the "
            "verified findings recorded above — the unknowns "
            "could refine it but do not cancel verified "
            "findings."
        )
    unknowns_text = (
        "Material unknowns that could change the assessment: "
        + "; ".join(could_change)
        if could_change
        else "No unresolved question in the conclusion is "
        "marked as able to change the assessment."
    )
    if unknown_facts:
        unknowns_text += (
            " Facts classified UNKNOWN in this record: "
            + ", ".join(str(fact) for fact in unknown_facts)
            + "."
        )
    finding = (
        f"Assessment: {assessment} "
        f"(confidence {_dict(conclusion.get('confidence')).get('level') or 'not stated'}; "
        f"stance: {conclusion.get('stance') or 'not stated'})."
    )
    if problems:
        return _challenge(
            challenge_id="assessment",
            subject=subject,
            finding=finding,
            challenge=challenge,
            evidence_in_record=(
                "; ".join(problems) + ". " + unknowns_text
                + verdict_note
            ),
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "The assessment does not survive challenge as "
                "stated: " + "; ".join(problems) + "."
            ),
            effect_on_conclusion=(
                "The assessment is not retained as stated. It "
                "is not edited here; it is revised only through "
                "R6 when a follow-up investigation brings new "
                "evidence, with the previous conclusion "
                "preserved in the history."
            ),
            evidence_refs=["conclusion", "risk_facts"],
        )
    return _challenge(
        challenge_id="assessment",
        subject=subject,
        finding=finding,
        challenge=challenge,
        evidence_in_record=unknowns_text + verdict_note,
        outcome=SURVIVED,
        outcome_reason=(
            "No evidence in the record overturns the assessment "
            "as scoped, and its severity and reassuring "
            "findings do not contradict each other. It is "
            "retained with its open unknowns stated: answering "
            "them could change it, which is why they remain "
            "unresolved questions rather than assumptions. "
            "Retaining the assessment does not mean the token "
            "is safe."
        ),
        effect_on_conclusion=(
            "The assessment is retained as stated, with the "
            "material unknowns above still open."
        ),
        evidence_refs=["conclusion", "risk_facts"],
    )


# ---------------------------------------------------------------------------
# 7. Manipulation cost — only when the section exists in the record.
# ---------------------------------------------------------------------------

def _manipulation_cost_challenge(report: dict) -> dict | None:
    section = report.get("manipulation_cost")
    if not isinstance(section, dict):
        return None
    subject = "Manipulation cost"
    challenge = (
        "A manipulation-cost figure would be overturned as a "
        "token-wide claim by pool coverage below the approved "
        "aggregation gate, and as a pool claim by a precise "
        "figure extrapolated beyond the observed tiers. A low "
        "cost is an economic vulnerability; it never establishes "
        "that manipulation occurred."
    )
    coverage = _dict(section.get("coverage"))
    token_wide = _dict(section.get("token_wide"))
    problems: list[str] = []
    if token_wide.get("statement") is not None and not coverage.get(
        "gate_passed"
    ):
        problems.append(
            "a token-wide manipulation-cost statement is present "
            "although the coverage gate did not pass"
        )
    for estimate in _list(section.get("estimates")):
        if isinstance(estimate, dict) and estimate.get(
            "method"
        ) not in (
            "interpolated", "lower_bound", "upper_bound",
            "measured_tier", "unknown",
        ):
            problems.append(
                "an estimate uses a method that is not an "
                "approved bounded method"
            )
    if problems:
        return _challenge(
            challenge_id="manipulation_cost",
            subject=subject,
            finding="A manipulation-cost figure is stated.",
            challenge=challenge,
            evidence_in_record="; ".join(problems) + ".",
            outcome=DID_NOT_SURVIVE,
            outcome_reason=(
                "The figure does not survive challenge as "
                "stated: " + "; ".join(problems) + "."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the figure as "
                "stated; revision goes through R6 on new "
                "evidence."
            ),
            evidence_refs=["manipulation_cost"],
        )
    return _challenge(
        challenge_id="manipulation_cost",
        subject=subject,
        finding="A manipulation-cost figure is stated.",
        challenge=challenge,
        evidence_in_record=(
            "Coverage and estimate methods in the record stay "
            "inside the approved bounds; no token-wide claim "
            "beyond coverage is made."
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "The figure survives only as scoped to its measured "
            "pool(s) and stated bounds. It does not establish "
            "that manipulation occurred, and it does not mean "
            "the token is safe."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the figure only within "
            "its stated scope."
        ),
        evidence_refs=["manipulation_cost"],
    )


# ---------------------------------------------------------------------------
# The review.
# ---------------------------------------------------------------------------

def build_adversarial_review(report: object) -> dict:
    """Build the adversarial review for one report dict.

    Pure and deterministic over the record's own fields; malformed
    input fails closed — every challenge that cannot be derived
    from well-formed evidence is ``not_run``, and nothing is
    claimed to have survived on malformed evidence. The report
    dict is never mutated and the conclusion is never edited.
    """
    if not isinstance(report, dict):
        report = {}
    challenges = [
        _lock_challenge(report),
        _concentration_challenge(report),
        _price_challenge(report),
        _depth_challenge(report),
        _disagreement_challenge(report),
        _assessment_challenge(report),
    ]
    manipulation = _manipulation_cost_challenge(report)
    excluded: list[str] = []
    if manipulation is not None:
        challenges.append(manipulation)
    else:
        excluded.append(
            "Manipulation-cost findings: no manipulation-cost "
            "section is present in this record, so that "
            "challenge is excluded from this review rather than "
            "run on absent evidence. It is added when the "
            "section exists in the record."
        )
    survived = [c for c in challenges if c["outcome"] == SURVIVED]
    failed = [
        c for c in challenges if c["outcome"] == DID_NOT_SURVIVE
    ]
    not_run = [c for c in challenges if c["outcome"] == NOT_RUN]
    conclusion = _dict(report.get("conclusion"))
    assessment = conclusion.get("assessment")
    if failed:
        disposition = "not_retained_as_stated"
        disposition_reason = (
            "The conclusion is not retained as stated: "
            + "; ".join(
                f"{c['subject']} did not survive challenge"
                for c in failed
            )
            + ". It is not edited here. " + _R6_NOTE
        )
    elif not_run:
        disposition = "retained_with_open_challenges"
        disposition_reason = (
            "The conclusion"
            + (f" (assessment: {assessment})" if assessment else "")
            + " is retained as stated on the evidence that "
            "could be challenged, with open challenges recorded "
            "rather than assumed away: "
            + "; ".join(
                f"{c['subject']} was not run" for c in not_run
            )
            + ". Retained does not mean safe, and the open "
            "challenges remain open until evidence exists to "
            "run them."
        )
    else:
        disposition = "retained"
        disposition_reason = (
            "The conclusion"
            + (f" (assessment: {assessment})" if assessment else "")
            + " is retained: every challenge that the evidence "
            "in this record allows was run and none overturned "
            "the findings as scoped. Retained does not mean "
            "safe."
        )
    return {
        "status": "complete",
        "method": (
            "Deterministic challenges derived from evidence in "
            "this record by stated rules; no new data sources, "
            "no new thresholds, no model opinion."
        ),
        "challenges": challenges,
        "excluded": excluded,
        "summary": {
            "challenges_run": len(survived) + len(failed),
            "survived": len(survived),
            "did_not_survive": len(failed),
            "not_run": len(not_run),
        },
        "conclusion_disposition": disposition,
        "conclusion_disposition_reason": disposition_reason,
        "revision_route": _R6_NOTE,
        "does_not_establish": DOES_NOT_ESTABLISH,
    }


_OUTCOME_LABEL = {
    SURVIVED: "Survived challenge (as scoped)",
    DID_NOT_SURVIVE: "Did not survive challenge",
    NOT_RUN: "Challenge not run",
}


def render_adversarial_lines(review: dict) -> list[str]:
    """Markdown lines for report §12, from the review dict only,
    so the Markdown and the JSON record cannot disagree."""
    lines = [
        "## 12. Adversarial review",
        "",
        "Each material finding was challenged with the evidence "
        "in this record: what would overturn it, and whether "
        "that evidence exists here. "
        + str(review.get("does_not_establish") or DOES_NOT_ESTABLISH),
        "",
    ]
    for item in _list(review.get("challenges")):
        if not isinstance(item, dict):
            continue
        lines.append(f"### {item.get('subject')}")
        lines.append("")
        lines.append(f"- Finding: {item.get('finding')}")
        lines.append(f"- Challenge: {item.get('challenge')}")
        lines.append(
            f"- Evidence in this record: "
            f"{item.get('evidence_in_record')}"
        )
        lines.append(
            "- Outcome: **"
            + _OUTCOME_LABEL.get(
                item.get("outcome"), str(item.get("outcome"))
            )
            + f"** — {item.get('outcome_reason')}"
        )
        lines.append(
            f"- Effect on the conclusion: "
            f"{item.get('effect_on_conclusion')}"
        )
        lines.append("")
    for excluded in _list(review.get("excluded")):
        lines.append(f"- Excluded: {excluded}")
    if _list(review.get("excluded")):
        lines.append("")
    lines.append(
        "- Conclusion disposition: "
        f"**{review.get('conclusion_disposition')}** — "
        f"{review.get('conclusion_disposition_reason')}"
    )
    lines.append(f"- Revision route: {review.get('revision_route')}")
    lines.append("")
    return lines
