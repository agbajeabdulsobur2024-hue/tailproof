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
from .executable_liquidity import AGGREGATION_GATE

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


def _count(value: object) -> int | None:
    """A sane non-negative count, or None. Booleans, floats with
    a fractional part, negatives and non-numbers are not counts;
    a malformed count must never read as a measured one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    parsed = _dec(value)
    if parsed is None or parsed < 0 or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _coverage_sane(measured: object, discovered: object) -> bool:
    measured_n = _count(measured)
    discovered_n = _count(discovered)
    return (
        measured_n is not None
        and discovered_n is not None
        and discovered_n >= 1
        and 1 <= measured_n <= discovered_n
    )


def _gate_passes(measured: object, discovered: object) -> bool:
    """Re-derive the D-3 80% aggregation gate from the coverage
    numbers themselves; a stored ``gate_passed`` flag is never
    trusted on its own."""
    if not _coverage_sane(measured, discovered):
        return False
    return (
        Decimal(_count(measured)) / Decimal(_count(discovered))
        >= AGGREGATION_GATE
    )


_BOUNDED_METHODS = (
    "interpolated", "lower_bound", "upper_bound", "measured_tier",
)


def _estimate_problems(estimates: list) -> tuple[list[str], int, int]:
    """Validate depth / manipulation-cost estimates fail-closed.

    Returns (problems, bounded_figures, unknown_figures). A
    bounded figure must carry a positive capital figure and
    bracketing tiers that actually bound it: interpolation
    inside its brackets (at least two), a lower bound equal to
    the largest bracket, an upper bound equal to the smallest,
    a measured tier equal to its bracket. An ``unknown`` method
    with a capital figure is an unbounded figure stated as if
    measured — a problem, never a survival.
    """
    problems: list[str] = []
    bounded = 0
    unknown = 0
    for estimate in estimates:
        if not isinstance(estimate, dict):
            problems.append(
                "an estimate entry is malformed and cannot be "
                "checked against its bracketing tiers"
            )
            continue
        method = estimate.get("method")
        capital = _dec(estimate.get("capital_usd"))
        raw_brackets = _list(estimate.get("bracketing_tiers_usd"))
        brackets = [_dec(value) for value in raw_brackets]
        if method == "unknown":
            unknown += 1
            if capital is not None:
                problems.append(
                    "an estimate with method 'unknown' states a "
                    "capital figure, which is unbounded"
                )
            continue
        if method not in _BOUNDED_METHODS:
            problems.append(
                f"an estimate uses method {method!r}, which is "
                "not an approved bounded method"
            )
            continue
        if capital is None or capital <= 0:
            problems.append(
                f"a {method} estimate states no positive capital "
                "figure to check"
            )
            continue
        if not brackets or any(b is None or b <= 0 for b in brackets):
            problems.append(
                f"a {method} estimate has no usable bracketing "
                "tiers, so its figure is unbounded"
            )
            continue
        if method == "interpolated":
            if len(brackets) < 2:
                problems.append(
                    "an interpolated estimate has fewer than two "
                    "bracketing tiers, so nothing bounds it"
                )
                continue
            if not (min(brackets) <= capital <= max(brackets)):
                problems.append(
                    "an interpolated estimate falls outside its "
                    "bracketing tiers"
                )
                continue
        elif method == "lower_bound" and capital != max(brackets):
            problems.append(
                "a lower-bound estimate is not the largest "
                "measured tier"
            )
            continue
        elif method == "upper_bound" and capital != min(brackets):
            problems.append(
                "an upper-bound estimate is not the smallest "
                "measured tier"
            )
            continue
        elif method == "measured_tier" and capital not in brackets:
            problems.append(
                "a measured-tier estimate does not equal its "
                "measured tier"
            )
            continue
        bounded += 1
    return problems, bounded, unknown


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
    open_items: list[str] | None = None,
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
        # Unknowns this challenge could not close. A survived
        # challenge with open items keeps the conclusion
        # disposition at retained_with_open_challenges; plain
        # retained must never hide an open unknown.
        "open_items": list(open_items or []),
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
    raw_pools = _list(lock.get("pools"))
    pools = [p for p in raw_pools if isinstance(p, dict)]
    determined = [
        p for p in pools if p.get("status") in ("locked", "unlocked")
    ]
    # Unresolved, unrecognised-status and non-dict pool entries
    # are unknowns. An unknown is not a disproved finding: it
    # never makes the challenge did_not_survive on its own.
    unknown_pools = len(raw_pools) - len(determined)
    discovered = len(
        _list(_dict(report.get("identity")).get("pools"))
    )
    if not determined:
        return _challenge(
            challenge_id="liquidity_lock",
            subject=subject,
            finding=(
                "No pool's lock status is determined in this "
                "record; the lock status is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=(
                f"The lock check attempted {len(raw_pools)} "
                "pool(s) and determined none of them (unresolved "
                "or unrecognised status), so there is no "
                "determined lock finding to test."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: an unresolved lock check is an "
                "unknown, not a disproved finding. The unknown "
                "lock status stays unknown and is carried in "
                "the conclusion's unresolved questions where "
                "the conclusion lists it."
            ),
            effect_on_conclusion=(
                "None beyond the unknown already recorded; "
                "nothing about lock status is established."
            ),
            evidence_refs=["liquidity_lock"],
            open_items=[
                "lock status of the attempted pool(s) is "
                "unresolved"
            ],
        )
    problems: list[str] = []
    basis: list[str] = []
    for pool in determined:
        name = pool.get("pool") or "unknown pool"
        if pool.get("status") == "locked":
            supply = _count(pool.get("lp_mint_supply"))
            holders = _count(pool.get("lp_holder_count"))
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
            holders = _count(pool.get("lp_holder_count"))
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
    open_items: list[str] = []
    if unknown_pools:
        open_items.append(
            f"lock status of {unknown_pools} attempted pool(s) "
            "is unresolved, so nothing is established about "
            "their lock status"
        )
    if discovered > len(raw_pools):
        open_items.append(
            f"{discovered - len(raw_pools)} discovered pool(s) "
            "were not attempted by the lock check"
        )
    if (
        fact is not None
        and not unknown_pools
        and fact.get("classification") == "UNKNOWN"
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
    unknown_text = (
        " Open: " + "; ".join(open_items) + "."
        if open_items else ""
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
            evidence_in_record=(
                "; ".join(problems) + ". " + scope + unknown_text
            ),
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
            open_items=open_items,
        )
    return _challenge(
        challenge_id="liquidity_lock",
        subject=subject,
        finding=finding,
        challenge=challenge,
        evidence_in_record=(
            "The basis is present and consistent: "
            + "; ".join(basis)
            + (
                ", with the holder walk complete and the LP "
                "supply reconciled"
                if any(
                    p.get("status") == "locked" for p in determined
                )
                else ""
            )
            + ". " + scope + unknown_text
            + " No recognised locker-program registry is "
            "consulted, so an LP holder that is a locker program "
            "would be reported as a holder, not as a lock."
        ),
        outcome=SURVIVED,
        outcome_reason=(
            "No overturning evidence exists in the record for "
            "the determined pool(s). This survives only as a "
            "pool-scoped statement about LP tokens at the "
            "observation time; unresolved pools stay unknown, "
            "and it does not mean the token is safe."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the lock finding for "
            "the determined pool(s) only."
        ),
        evidence_refs=["liquidity_lock", "risk_facts: liquidity_lock"],
        open_items=open_items,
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
    elif (
        shares != sorted(shares)
        or any(share < 0 or share > 100 for share in shares)
    ):
        problems.append(
            "the distribution shares are internally inconsistent "
            "(top-10 / 25 / 50 / 100 must not decrease and each "
            "must lie within 0–100% of supply)"
        )
    holder_count = _count(census.get("holder_count"))
    if not holder_count:
        problems.append(
            "the completed census records no positive holder "
            "count, so its distribution has no stated basis"
        )
    # Vault-excluded figure (founder ruling 11 Dec 2026): the
    # concentration finding challenged here is the top-10
    # non-vault holders' share, derived from the census
    # distribution with labelled pool vaults (including a
    # discovered pool's own vault, any quote asset) excluded
    # and their share stated. The census top-10/25/50/100
    # shares above remain the census distribution, vaults
    # labelled and visible. A record with no distribution
    # falls back to its stored top-10 figure, stated as stored.
    pool_addresses = set()
    identity = _dict(report.get("identity"))
    for pool in (
        list(identity.get("pools") or [])
        + list(_dict(report.get("owner_scan")).get("pools") or [])
        + list(report.get("solana_pools") or [])
    ):
        if isinstance(pool, dict) and pool.get("address"):
            pool_addresses.add(pool["address"])
    distribution = [
        entry for entry in census.get("distribution") or []
        if isinstance(entry, dict)
        and _dec(entry.get("share_of_supply_pct")) is not None
    ]
    def _is_vault(entry):
        return bool(entry.get("is_pool_vault")) or (
            entry.get("owner") in pool_addresses
        )
    vault_entries = [e for e in distribution if _is_vault(e)]
    non_vault_entries = [
        e for e in distribution if not _is_vault(e)
    ]
    covers_all = len(distribution) < 100 or (
        holder_count is not None
        and holder_count <= len(distribution)
    )
    if distribution and (len(non_vault_entries) >= 10 or covers_all):
        supply_raw = census.get("supply_raw")
        def _pct(entries):
            if (
                isinstance(supply_raw, int)
                and supply_raw > 0
                and all(
                    isinstance(e.get("amount_raw"), int)
                    for e in entries
                )
            ):
                return Decimal(
                    sum(e["amount_raw"] for e in entries)
                ) / Decimal(supply_raw) * 100
            return sum(
                (_dec(e["share_of_supply_pct"]) for e in entries),
                Decimal("0"),
            )
        top10 = _pct(non_vault_entries[:10])
        vault_pct = _pct(vault_entries)
        finding = (
            f"Top-10 non-vault holders hold {top10:.2f}% of "
            f"supply across {holder_count} holders (completed "
            "census, observed "
            f"{census.get('observed_at_utc') or 'time not recorded'}). "
            "Labelled pool vaults are excluded from this figure"
            + (
                f"; labelled pool vaults in the census "
                f"distribution hold {vault_pct:.2f}% of supply "
                f"across {len(vault_entries)} vault owner(s) and "
                "remain labelled in the census."
                if vault_entries
                else "; no labelled pool vault appears in the "
                "census distribution."
            )
        )
    elif _dec(census.get("top_10_non_vault_share_pct")) is not None:
        top10 = _dec(census.get("top_10_non_vault_share_pct"))
        vault_pct = _dec(census.get("pool_vault_share_pct"))
        finding = (
            f"Top-10 non-vault holders hold {top10:.2f}% of "
            f"supply across {holder_count} holders (completed "
            "census, observed "
            f"{census.get('observed_at_utc') or 'time not recorded'}). "
            "Labelled pool vaults are excluded from this figure"
            + (
                f"; labelled pool vaults in the census "
                f"distribution hold {vault_pct:.2f}% of supply "
                "and remain labelled in the census."
                if vault_pct is not None
                else "."
            )
        )
    else:
        # Unprovable fallback (D1, 11 Dec 2026): stated as
        # recorded, vaults not excluded — never titled
        # non-vault.
        top10 = shares[0]
        finding = (
            f"Top-10 holders hold {top10:.2f}% of supply as "
            f"recorded (labelled pool vaults not excluded) "
            f"across {holder_count} holders (completed census, "
            f"observed {census.get('observed_at_utc') or 'time not recorded'}). "
            "This record's census distribution cannot prove "
            "the vault-excluded figure, so this figure does "
            "not establish holder concentration."
            if top10 is not None
            else "A concentration finding is stated from the census."
        )
    deployer = _risk_fact(report, "deployer_share")
    concentration_open = (
        [
            "the deployer's total share of supply is UNKNOWN, "
            "so common control is not established either way"
        ]
        if deployer is not None
        and deployer.get("classification") == "UNKNOWN"
        else []
    )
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
            open_items=concentration_open,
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
        open_items=concentration_open,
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
    def _residual(pair: dict) -> Decimal | None:
        difference = _dict(pair["price_verification"].get("difference"))
        return _dec(difference.get("residual_bps"))

    comparable = [
        p for p in pairs
        if p["price_verification"].get("comparable") is True
    ]
    assessed = [p for p in comparable if _residual(p) is not None]
    unassessed = [p for p in pairs if p not in assessed]
    residuals = []
    for pair in pairs:
        residual = _residual(pair)
        if residual is not None:
            tier = pair["price_verification"].get("tier_usd")
            residuals.append(f"${tier} tier residual {residual} bps")
    residual_text = (
        "Impact-adjusted residuals in the record: "
        + "; ".join(residuals)
        + "."
        if residuals
        else "No impact-adjusted residual is in the record."
    )
    # Tiers that could not be assessed (non-comparable, or
    # comparable with no residual) stay open beside any assessed
    # tier; they are never silently dropped.
    open_items = [
        (
            f"the ${p['price_verification'].get('tier_usd')} tier "
            "comparison is not comparable, so its residual "
            f"({_residual(p)} bps) is unassessed"
            if _residual(p) is not None
            else f"the ${p['price_verification'].get('tier_usd')} "
            "tier comparison carries no assessable residual"
        )
        for p in unassessed
    ]
    if not assessed:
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
                + " No comparable pair carries an assessable "
                "residual, so no residual is assessed: "
                + (" ".join(reasons) if reasons else
                   "comparability is not established.")
                + derived_note
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: without comparable observations "
                "carrying a residual the price challenge cannot "
                "be assessed. The residual arithmetic is shown "
                "unassessed; it is neither agreement nor "
                "disagreement, and the absence of a comparison "
                "is not evidence the price is wrong."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on the reported "
                "price being independently supported."
            ),
            evidence_refs=[
                "disagreements: pool_price_spot_vs_execution",
                "executability",
            ],
            open_items=open_items,
        )
    # Materiality is re-derived from the residual against the
    # approved threshold; a stored exceeds_materiality flag is
    # never trusted over the number itself.
    material = [
        p for p in assessed
        if abs(_residual(p)) > PRICE_MATERIAL_BPS
    ]
    if material:
        bands = ", ".join(
            f"${p['price_verification'].get('tier_usd')} tier "
            f"{_residual(p)} bps"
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
                f"Comparable observations disagree materially "
                f"(above {PRICE_MATERIAL_BPS} bps): {bands}. "
                f"{residual_text}"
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
            open_items=open_items,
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
            f"{len(assessed)} comparable pair(s) with a residual "
            f"agree within materiality ({PRICE_MATERIAL_BPS} bps) "
            f"after impact adjustment. {residual_text}"
            + (
                " Open: " + "; ".join(open_items) + "."
                if open_items else ""
            )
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
        open_items=open_items,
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
    measured = _count(coverage.get("pools_measured"))
    discovered = _count(coverage.get("pools_discovered"))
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
    if not _coverage_sane(measured, discovered):
        problems.append(
            "the coverage numbers are not sane "
            f"({measured} measured of "
            f"{discovered if discovered is not None else 'unknown'} "
            "discovered), so no coverage-scoped depth claim "
            "can be checked"
        )
    token_wide = _dict(depth.get("token_wide"))
    if token_wide.get("statement") is not None and not (
        coverage.get("token_wide_claim_allowed")
        # Matching executable_liquidity's gate logic: identity
        # explicitly unverified (False) voids the coverage
        # fraction, so no token-wide claim may rest on it.
        and coverage.get("identity_verified") is not False
        and _gate_passes(measured, discovered)
    ):
        problems.append(
            "a token-wide liquidity statement is present "
            "although coverage does not allow a token-wide claim"
        )
    raw_estimates = depth.get("depth_estimates")
    estimates_list = _list(raw_estimates)
    if raw_estimates is not None and not isinstance(
        raw_estimates, list
    ):
        problems.append("the depth estimates are malformed")
    estimate_problems, bounded, unknown_estimates = (
        _estimate_problems(estimates_list)
    )
    problems.extend(estimate_problems)
    estimates = []
    for estimate in estimates_list:
        if not isinstance(estimate, dict):
            continue
        capital = _dec(estimate.get("capital_usd"))
        estimates.append(
            f"{estimate.get('target_impact_pct')}% impact: "
            f"{estimate.get('method')}"
            + (f" ${capital:,.2f}" if capital is not None else "")
        )
    coverage_text = (
        f"Depth was measured for {measured} of "
        f"{discovered if discovered is not None else 'an unknown number of'} "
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
    if not problems and bounded == 0:
        # Status claims a measurement but no bounded figure is
        # stated: there is nothing positive to survive on.
        return _challenge(
            challenge_id="executable_depth",
            subject=subject,
            finding=(
                "No bounded executable-depth figure is stated "
                "in this record; exit depth is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=coverage_text,
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: no estimate in the record is a "
                "measured tier, a bounded interpolation or a "
                "stated bound, so there is no depth figure to "
                "challenge. Unknown depth is not treated as "
                "deep or as shallow."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on any depth or "
                "liquidity figure from this record."
            ),
            evidence_refs=["executable_liquidity"],
            open_items=[
                "no bounded depth estimate is stated for the "
                "measured pool"
            ],
        )
    open_items: list[str] = []
    if _coverage_sane(measured, discovered) and measured < discovered:
        open_items.append(
            f"depth of {discovered - measured} unmeasured "
            "discovered pool(s) is UNKNOWN"
        )
    if unknown_estimates:
        open_items.append(
            f"{unknown_estimates} depth estimate(s) are unknown "
            "(no bounded figure stated for that impact level)"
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
            open_items=open_items,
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
            "stated figure is a measured tier, an interpolation "
            "inside its bracketing tiers, or a stated bound "
            "checked against its tiers, and no token-wide "
            "claim is made. The coverage challenge overturns "
            "any token-wide reading, and surviving does not "
            "mean the token is safe or hard to move across "
            "the market as a whole."
        ),
        effect_on_conclusion=(
            "The conclusion may rest on the measured pool's "
            "depth at the quote times only, never on market-wide "
            "liquidity."
        ),
        evidence_refs=["executable_liquidity", "executability"],
        open_items=open_items,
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
    # An unrecognised outcome is not agreement and not
    # disagreement; it is an absence of comparison.
    unrecognised = [
        record for record in records
        if record.get("outcome") not in (
            "agree", "disagree",
            "one_side_unmeasured", "both_unmeasured",
        )
    ]
    not_compared = unmeasured + unrecognised
    unmeasured_text = (
        " Not compared (one or both sides unmeasured, or the "
        "outcome is unrecognised): "
        + ", ".join(
            str(r.get("subject") or r.get("pair_id"))
            for r in not_compared
        )
        + " — those facts stand on a single source or none, "
        "not on agreement."
        if not_compared
        else ""
    )
    open_items = [
        f"source comparison not established for "
        f"{r.get('subject') or r.get('pair_id')}"
        for r in not_compared
    ]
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
            open_items=open_items,
        )
    if not agreed:
        return _challenge(
            challenge_id="source_agreement",
            subject=subject,
            finding=(
                "No source agreement is established in this "
                "record."
            ),
            challenge=challenge,
            evidence_in_record=(
                "No pair of sources is recorded as agreeing."
                + unmeasured_text
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: with no agreeing pair there is no "
                "agreement to survive challenge, and an "
                "unmeasured or unrecognised pair is an absence "
                "of comparison, not agreement."
            ),
            effect_on_conclusion=(
                "No finding gains support from source agreement "
                "in this record."
            ),
            evidence_refs=["disagreements"],
            open_items=open_items,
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
        open_items=open_items,
    )


# ---------------------------------------------------------------------------
# 6. The assessment, challenged by every material unknown.
# ---------------------------------------------------------------------------
_ASSESSMENT_LABELS = (
    "Inconclusive",
    "Caution advised",
    "Elevated risk",
    "High risk",
    "No major risks identified within the checks completed",
)
_CONFIDENCE_LEVELS = ("limited", "moderate", "substantial")
# Stance markers stronger than any assessment in this system
# justifies: no label here is a safety claim or an instruction
# to trade.
_REASSURING_STANCE_MARKERS = (
    "safe to trade", "safe to buy", "proceed with confidence",
    "proceed", "go ahead", "safe bet", "low risk, buy",
    "totally safe", "no risk", "green light", "buy it",
)


def _normalised_text(value: object) -> str:
    """Lowercased with whitespace runs collapsed, so marker
    checks cannot be evaded by double spaces, tabs or
    newlines inside a phrase."""
    return " ".join(str(value or "").lower().split())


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
    reassuring_text = _normalised_text(" ".join(
        str(item.get("text") or "")
        for item in _list(conclusion.get("reassuring"))
        if isinstance(item, dict)
    ))
    problems: list[str] = []
    if assessment not in _ASSESSMENT_LABELS:
        problems.append(
            f"the assessment {assessment!r} is not one of the "
            "five approved labels, so it cannot be retained "
            "as stated"
        )
    confidence_level = _dict(conclusion.get("confidence")).get(
        "level")
    if (
        confidence_level is not None
        and confidence_level not in _CONFIDENCE_LEVELS
    ):
        problems.append(
            f"the confidence level {confidence_level!r} is not "
            "a recognised level"
        )
    if (
        assessment
        == "No major risks identified within the checks completed"
        and confidence_level == "limited"
    ):
        problems.append(
            "the top assessment is stated at limited "
            "confidence, which the assessment rules refuse"
        )
    stance = str(conclusion.get("stance") or "")
    stance_lower = _normalised_text(stance)
    if any(
        marker in stance_lower
        for marker in _REASSURING_STANCE_MARKERS
    ):
        problems.append(
            "the stance is stronger than the assessment "
            "justifies: no assessment here is a safety claim "
            "or an instruction to proceed"
        )
    if assessment in (
        "Caution advised", "Elevated risk", "High risk",
    ) and "insufficient information" in stance_lower:
        problems.append(
            "the stance understates the assessment: it claims "
            "insufficient information beside a risk assessment"
        )
    if assessment == "High risk" and stance and not any(
        marker in stance_lower
        for marker in ("avoid", "caution", "do not")
    ):
        problems.append(
            "the stance does not reflect a High risk assessment"
        )
    if assessment == "Inconclusive" and any(
        marker in stance_lower
        for marker in ("avoid this token", "exercise strong caution")
    ):
        problems.append(
            "the stance is stronger than an Inconclusive "
            "assessment justifies"
        )
    if (
        assessment
        == "No major risks identified within the checks completed"
        and any(
            marker in stance_lower
            for marker in ("avoid", "exercise caution",
                           "exercise strong caution")
        )
    ):
        problems.append(
            "the stance contradicts the top assessment"
        )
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
            "beside it remain open and could change the "
            "assessment if answered adversely; they do not by "
            "themselves cancel the verified findings as "
            "recorded."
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
    assessment_open = [
        f"material unknown that could change the assessment: "
        f"{item}"
        for item in could_change
    ]
    # Every UNKNOWN risk fact stays open beside the assessment,
    # not only the ones the conclusion lists as could-change:
    # plain retained must never claim no material unknown is
    # left open while one is.
    for fact in unknown_facts:
        item = (
            "risk fact classified UNKNOWN: "
            f"{fact if fact else 'unnamed fact'}"
        )
        if item not in assessment_open:
            assessment_open.append(item)
    if confidence_level is None:
        assessment_open.append(
            "no confidence level is stated beside the assessment"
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
            open_items=assessment_open,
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
        open_items=assessment_open,
    )


# ---------------------------------------------------------------------------
# 7. Manipulation cost — only when the section exists in the record.
# ---------------------------------------------------------------------------

def _manipulation_cost_challenge(report: dict) -> dict | None:
    if "manipulation_cost" not in report or report.get(
        "manipulation_cost"
    ) is None:
        return None
    section = report.get("manipulation_cost")
    subject = "Manipulation cost"
    challenge = (
        "A manipulation-cost figure would be overturned as a "
        "token-wide claim by pool coverage below the approved "
        "aggregation gate, and as a pool claim by a precise "
        "figure extrapolated beyond the observed tiers. A low "
        "cost is an economic vulnerability; it never establishes "
        "that manipulation occurred."
    )
    if not isinstance(section, dict) or not section:
        return _challenge(
            challenge_id="manipulation_cost",
            subject=subject,
            finding=(
                "No manipulation-cost figure is stated in this "
                "record; manipulation cost is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=(
                "A manipulation-cost section is present but "
                "empty or malformed, so it carries no figure, "
                "coverage or estimate to test."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: an empty section establishes nothing "
                "about manipulation cost, in either direction."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on any "
                "manipulation-cost figure from this record."
            ),
            evidence_refs=["manipulation_cost"],
            open_items=[
                "manipulation-cost section carries no figure"
            ],
        )
    coverage = _dict(section.get("coverage"))
    token_wide = _dict(section.get("token_wide"))
    # The real section shape carries cost_estimates; accept the
    # earlier estimates name as well so a record written either
    # way is challenged on its figures, not its field name.
    raw_estimates = section.get("cost_estimates")
    if raw_estimates is None:
        raw_estimates = section.get("estimates")
    estimates_list = _list(raw_estimates)
    problems: list[str] = []
    if raw_estimates is not None and not isinstance(
        raw_estimates, list
    ):
        problems.append("the cost estimates are malformed")
    estimate_problems, bounded, unknown_estimates = (
        _estimate_problems(estimates_list)
    )
    problems.extend(estimate_problems)
    measured = coverage.get("pools_measured")
    discovered = coverage.get("pools_discovered")
    # A stated coverage fraction that contradicts the counts
    # is flagged open; the counts, never the fraction, are
    # what the gate is re-derived from.
    fraction_open: list[str] = []
    if coverage.get("fraction_pct") is not None:
        stated_fraction = _dec(coverage.get("fraction_pct"))
        if (
            stated_fraction is None
            or not _coverage_sane(measured, discovered)
            or abs(
                stated_fraction
                - Decimal(_count(measured))
                / Decimal(_count(discovered)) * 100
            ) > Decimal("0.01")
        ):
            fraction_open.append(
                "the stated coverage fraction_pct "
                f"({coverage.get('fraction_pct')}) does not "
                "reconcile with the coverage counts "
                f"({measured} measured of {discovered} "
                "discovered)"
            )
    if token_wide.get("statement") is not None and not (
        coverage.get("gate_passed")
        # Token-wide aggregation requires identity positively
        # verified; missing/None is not verified.
        and coverage.get("identity_verified") is True
        and _gate_passes(measured, discovered)
    ):
        # The gate is re-derived from the coverage numbers
        # against D-3; a stored gate_passed flag never allows a
        # token-wide statement the numbers do not support.
        problems.append(
            "a token-wide manipulation-cost statement is present "
            "although token-wide aggregation is not established: "
            "the 80% aggregation gate (D-3) must pass on the "
            "coverage numbers with pool identity verified"
        )
    if not problems and bounded == 0:
        return _challenge(
            challenge_id="manipulation_cost",
            subject=subject,
            finding=(
                "No bounded manipulation-cost figure is stated "
                "in this record; manipulation cost is UNKNOWN."
            ),
            challenge=challenge,
            evidence_in_record=(
                "The section states no bounded cost estimate "
                "(no measured tier, bounded interpolation or "
                "stated bound with a figure), so there is no "
                "figure to test."
            ),
            outcome=NOT_RUN,
            outcome_reason=(
                "Not run: unknown manipulation cost is not "
                "treated as high or as low, and the absence of "
                "a figure establishes nothing about whether "
                "manipulation occurred."
            ),
            effect_on_conclusion=(
                "The conclusion must not rest on any "
                "manipulation-cost figure from this record."
            ),
            evidence_refs=["manipulation_cost"],
            open_items=[
                "no bounded manipulation-cost figure is stated"
            ] + fraction_open,
        )
    open_items: list[str] = list(fraction_open)
    if _coverage_sane(measured, discovered) and _count(
        measured
    ) < _count(discovered):
        open_items.append(
            "manipulation cost across the unmeasured "
            "discovered pool(s) is UNKNOWN"
        )
    if unknown_estimates:
        open_items.append(
            f"{unknown_estimates} cost estimate(s) are unknown "
            "(no bounded figure stated for that impact level)"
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
            open_items=open_items,
        )
    return _challenge(
        challenge_id="manipulation_cost",
        subject=subject,
        finding="A manipulation-cost figure is stated.",
        challenge=challenge,
        evidence_in_record=(
            "Coverage and estimate methods in the record stay "
            "inside the approved bounds, checked against the "
            "coverage numbers and bracketing tiers; no "
            "token-wide claim beyond coverage is made."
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
        open_items=open_items,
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
    elif not_run or any(c["open_items"] for c in challenges):
        disposition = "retained_with_open_challenges"
        open_parts = [
            f"{c['subject']} was not run" for c in not_run
        ] + [
            f"{c['subject']}: {item}"
            for c in challenges
            for item in c["open_items"]
            if c["outcome"] != NOT_RUN
        ]
        disposition_reason = (
            "The conclusion"
            + (f" (assessment: {assessment})" if assessment else "")
            + " is retained as stated on the evidence that "
            "could be challenged, with open challenges recorded "
            "rather than assumed away: "
            + "; ".join(open_parts)
            + ". Retained does not mean safe, and the open "
            "challenges remain open until evidence exists to "
            "close them."
        )
    else:
        disposition = "retained"
        disposition_reason = (
            "The conclusion"
            + (f" (assessment: {assessment})" if assessment else "")
            + " is retained: every challenge that the evidence "
            "in this record allows was run, none overturned "
            "the findings as scoped, and no material unknown "
            "is left open beside it. Retained does not mean "
            "safe."
        )
    return {
        # A review in which no challenge could run is not
        # "complete" in any sense a reader should rely on.
        "status": (
            "complete" if (survived or failed) else "not_run"
        ),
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
        for open_item in _list(item.get("open_items")):
            lines.append(f"- Open: {open_item}")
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
