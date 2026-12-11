"""Static check report: one Markdown + one JSON report per mint.

Sections: 1. Token identity. 2. Pool overview. 3. Market activity.
4. Liquidity observations. 5. Relevant on-chain evidence.
6. Findings. 7. Unknowns and limitations. 8. Evidence references.
9. Suggested next investigations (derived deterministically from
the report's own gaps — no new inference).
10. Risk-relevant facts (Route 4): the facts that bear on risk,
each with its value, evidence, observation time and
classification, plus a plain-language line saying what it means
and what it does not establish. Facts only — this section draws
no risk conclusion and adds no score, tier, or verdict.
11. Source disagreements. 12. Adversarial review (Ko-Rema): each
material finding challenged with the evidence in the record;
surviving a challenge never means safe, and the review never
edits the conclusion (revision is R6 on new evidence).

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

import copy
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from .executability import render_executability_lines
from .executable_liquidity import (
    build_executable_liquidity,
    render_executable_liquidity_lines,
)
from .manipulation_cost import (
    build_manipulation_cost,
    render_manipulation_cost_lines,
)
from .identity.lineage import Confidence
from .identity.owner_scan import OWNER_SCAN_COVERAGE
from .identity.resolve import (
    LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
    TokenResolution,
)
from .identity.underused_evidence import (
    UNDERUSED_EVIDENCE_DISCLAIMER,
    build_underused_evidence_facts,
)
from .adversarial import (
    build_adversarial_review,
    render_adversarial_lines,
)
from .disagreement import (
    detect_disagreements,
    render_disagreement_section,
)
from .market import DEFAULT_TRADES_PAGE_BUDGET, MarketSummary, TRADES_PER_PAGE

__all__ = [
    "CheckReport",
    "build_report",
    "apply_conclusion_revision",
    "conclusion_from_report_data",
    "revise_conclusion",
    "serve_time_concentration_view",
    "serve_time_markdown_view",
    "stored_conclusion_lock_contradicted",
    "stored_conclusion_superseded",
]

INSUFFICIENT_EVIDENCE = "INSUFFICIENT EVIDENCE"

# Claims this report never makes (no signal is validated).
FORBIDDEN_VERDICTS = ("LOWER CONCERN", "CAUTION", "HIGH RISK")

# CoinGecko attribution (founder decision 3, FD-2026-12-04-05):
# "Powered by CoinGecko" with a link, wherever CoinGecko-derived
# market data is presented. The report is the single point where
# attribution is attached: the stored Markdown + JSON travel to
# the web interface, Telegram reports and messages, API responses
# and MCP outputs, and are preserved on retrieval/sharing. The
# footer distinguishes CoinGecko data from independent Solana
# evidence, and says so explicitly when CoinGecko data was
# unavailable instead of attributing data that is not there.
COINGECKO_ATTRIBUTION = "Powered by CoinGecko (https://www.coingecko.com)"
COINGECKO_ATTRIBUTION_URL = "https://www.coingecko.com"
SOLANA_ATTRIBUTION = "Independent Solana RPC observations"

# C4 (report intelligibility, 4 Dec 2026): figures are shown rounded
# for reading in the Markdown; the JSON data block keeps full
# precision (the machine-readable record). The rounding rule is
# stated once in the "How to read this report" block.


def _fmt_usd(value) -> str | None:
    """Format a USD figure for reading: $131,859.82 (2 decimals)."""
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except Exception:
        return str(value)
    return f"${amount:,.2f}"


def _fmt_price(value) -> str | None:
    """Format a price to 6 significant figures."""
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except Exception:
        return str(value)
    return format(amount, ".6g")


def _fmt_pct(value) -> str | None:
    """Format a percentage to 2 decimals (no % sign; caller adds it)."""
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except Exception:
        return str(value)
    return f"{amount:.2f}"


def _fmt_token_amount(raw, decimals) -> str | None:
    """A raw token amount in UI units (exact decimal string).

    ``raw / 10**decimals`` from the raw integer and the mint's
    decimals — never the RPC's float ``uiAmount``, so no
    precision is lost to float rounding. None when the amount
    or the decimals are unusable.
    """
    if not isinstance(raw, int) or isinstance(raw, bool):
        return None
    if not isinstance(decimals, int) or isinstance(decimals, bool):
        return None
    if decimals < 0:
        return None
    amount = Decimal(raw).scaleb(-decimals)
    return format(amount.normalize(), "f") if amount != 0 else "0"


def _fmt_iso_seconds(value) -> str:
    """Normalise an ISO timestamp to seconds precision, UTC, with Z."""
    if not value:
        return "UNKNOWN"
    text = str(value).strip()
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bool_word(value, *, true_word="yes", false_word="no") -> str:
    """Plain-language word for a tri-state boolean (None = not recorded)."""
    if value is True:
        return true_word
    if value is False:
        return false_word
    return "not recorded"


def _share_of_supply_pct(amount: int, supply) -> float | None:
    """One account's share of total supply, in percent (Route 1).

    None when supply is unknown or not positive — a share
    without a known supply would be invented, so it is never
    computed. Rounded to 4 decimals for the record; callers
    format it to 2 decimals for reading.
    """
    if not isinstance(amount, int) or not isinstance(supply, int):
        return None
    if supply <= 0:
        return None
    return round(amount / supply * 100, 4)


# ---------------------------------------------------------------------------
# Vault concentration (founder ruling, 11 Dec 2026).
#
# Labelled pool vaults are infrastructure holding other people's
# liquidity, not holders controlling supply. They stay labelled and
# visible in the census, but they come out of the top-10
# concentration figure: that figure is over non-vault holders only,
# and wherever it is shown the exclusion and the labelled vault
# share are stated with it. A discovered pool's vault account is a
# pool vault regardless of the pool's quote asset — a non-SOL-quote
# pool (for example XMAS / AMZNx on PumpSwap) is outside the D-19
# measurement scope, but its vault still does not count as a holder.
# Thresholds are unchanged.
# ---------------------------------------------------------------------------


def _pool_addresses_from_report(data: dict) -> set[str]:
    """Every discovered pool address recorded in a report dict.

    Sources: the identity pool list (any quote asset), the
    owner-scan pool list, the ``solana_pools`` list, and the
    measured pools in the liquidity observations. A census owner
    equal to one of these addresses is that pool itself, so its
    token accounts are pool vaults.
    """
    addresses: set[str] = set()
    if not isinstance(data, dict):
        return addresses
    identity = data.get("identity")
    pools = []
    if isinstance(identity, dict):
        pools.extend(identity.get("pools") or [])
    owner_scan = data.get("owner_scan")
    if isinstance(owner_scan, dict):
        pools.extend(owner_scan.get("pools") or [])
    pools.extend(data.get("solana_pools") or [])
    for pool in pools:
        if isinstance(pool, dict):
            address = pool.get("address")
            if isinstance(address, str) and address:
                addresses.add(address)
    for obs in data.get("liquidity_observations") or []:
        if isinstance(obs, dict):
            address = obs.get("pool")
            if isinstance(address, str) and address:
                addresses.add(address)
    return addresses


def _distribution_is_vault(entry: dict, pool_addresses: set[str]) -> bool:
    """Whether one census distribution entry is a labelled pool
    vault: already labelled, or its owner is a discovered pool."""
    return bool(entry.get("is_pool_vault")) or (
        entry.get("owner") in pool_addresses
    )


def _concentration_figures(data: dict) -> dict | None:
    """Vault-excluded top-10 concentration from a report dict.

    Derived from the census distribution (the top owners, each
    with its share and vault label): the top 10 non-vault holders'
    combined share, the labelled pool vaults' combined share in
    the distribution, and how many labelled vault owners the
    distribution carries. Exact only when the distribution proves
    it — at least 10 non-vault holders are listed, or the
    distribution covers every holder (fewer than the 100-owner
    cap, or holder_count no larger than the list). A truncated
    distribution with fewer than 10 non-vault holders listed
    cannot prove the figure, so it returns None rather than a
    lower bound dressed as the figure. None also when there is
    no completed census distribution with shares.
    """
    census = data.get("holder_census") if isinstance(data, dict) else None
    if not isinstance(census, dict) or census.get("status") != "complete":
        return None
    distribution = [
        entry for entry in census.get("distribution") or []
        if isinstance(entry, dict)
        and isinstance(entry.get("share_of_supply_pct"), (int, float))
        and not isinstance(entry.get("share_of_supply_pct"), bool)
    ]
    if not distribution:
        return None
    pool_addresses = _pool_addresses_from_report(data)
    vaults = [
        entry for entry in distribution
        if _distribution_is_vault(entry, pool_addresses)
    ]
    non_vault = [
        entry for entry in distribution
        if not _distribution_is_vault(entry, pool_addresses)
    ]
    holder_count = census.get("holder_count")
    covers_all = len(distribution) < 100 or (
        isinstance(holder_count, int)
        and holder_count <= len(distribution)
    )
    if len(non_vault) < 10 and not covers_all:
        return None
    # Prefer raw amounts over the stored (rounded) shares when
    # the census carries its supply, so the derived figure
    # matches the amount-based census figure exactly.
    supply_raw = census.get("supply_raw")
    def _pct(entries):
        if (
            isinstance(supply_raw, int)
            and not isinstance(supply_raw, bool)
            and supply_raw > 0
            and all(
                isinstance(e.get("amount_raw"), int) for e in entries
            )
        ):
            return round(
                sum(e["amount_raw"] for e in entries)
                / supply_raw * 100, 4,
            )
        return round(
            sum(e["share_of_supply_pct"] for e in entries), 4
        )
    return {
        "top_10_non_vault_share_pct": _pct(non_vault[:10]),
        "pool_vault_share_pct": _pct(vaults),
        "labelled_pool_vault_owner_count": len(vaults),
        "non_vault_holder_count_in_distribution": len(non_vault),
    }


def _vault_account_addresses(data: dict) -> set[str]:
    """Token-account addresses that are pool vaults in a report
    dict: the accounts of labelled-vault census owners, plus any
    largest account already labelled a vault. Used so the
    largest-non-vault derivation never names a pool vault, even
    when the vault was labelled only through its pool owner (the
    non-SOL-quote case)."""
    addresses: set[str] = set()
    if not isinstance(data, dict):
        return addresses
    pool_addresses = _pool_addresses_from_report(data)
    census = data.get("holder_census")
    if isinstance(census, dict):
        for entry in census.get("distribution") or []:
            if isinstance(entry, dict) and _distribution_is_vault(
                entry, pool_addresses
            ):
                for address in entry.get("account_addresses") or []:
                    if isinstance(address, str) and address:
                        addresses.add(address)
    largest = data.get("largest_accounts")
    if isinstance(largest, dict):
        for account in largest.get("accounts") or []:
            if isinstance(account, dict) and account.get("is_pool_vault"):
                address = account.get("address")
                if isinstance(address, str) and address:
                    addresses.add(address)
    return addresses



def _non_vault_concentration_sentence(census) -> str:
    """The vault-excluded top-10 sentence for a normalized census,
    or "" when the figure is not established. Stated wherever the
    census distribution shares are shown, so the concentration
    figure and its exclusion travel together (founder ruling
    11 Dec 2026)."""
    if not isinstance(census, dict):
        return ""
    pct = census.get("top_10_non_vault_share_pct")
    if not isinstance(pct, (int, float)):
        return ""
    vault_pct = census.get("pool_vault_share_pct")
    vault_count = census.get("labelled_pool_vault_owner_count") or 0
    sentence = (
        f" Concentration excluding labelled pool vaults: the "
        f"top 10 non-vault holders hold {pct:.2f}% of supply. "
        "Labelled pool vaults are excluded from that figure "
        "because they hold other people's liquidity, not supply "
        "under one holder's control"
    )
    if vault_count and isinstance(vault_pct, (int, float)):
        sentence += (
            f"; labelled pool vaults in the census distribution "
            f"hold {vault_pct:.2f}% of supply across "
            f"{vault_count} vault owner(s) and remain labelled "
            "in the census."
        )
    else:
        sentence += (
            "; no labelled pool vault appears in the census "
            "distribution."
        )
    return sentence


def _normalize_largest_accounts(
    largest_accounts, *, supply, known_vaults, observed_at,
) -> dict | None:
    """Normalize the raw largest-accounts read for the report.

    Returns None when no lookup ran, ``{"error": ...}`` when
    it failed, else ``{"observed_at_utc", "source",
    "accounts", "accounts_returned",
    "total_share_of_supply_pct", "supply_known"}``. Each
    account carries its share of supply (None when supply is
    unknown) and its vault label (None when it is not a known
    vault). The raw amounts stay in the record; shares are
    presentation figures derived from them.
    """
    if largest_accounts is None:
        return None
    if isinstance(largest_accounts, dict) and largest_accounts.get("error"):
        return {"error": largest_accounts["error"]}
    raw = (largest_accounts or {}).get("accounts") or []
    supply_known = isinstance(supply, int) and supply > 0
    accounts: list[dict] = []
    total = 0
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        amount = entry.get("amount")
        if not isinstance(address, str) or not isinstance(amount, int):
            continue
        total += amount
        accounts.append({
            "address": address,
            "amount_raw": amount,
            "share_of_supply_pct": _share_of_supply_pct(amount, supply),
            "is_pool_vault": address in known_vaults,
            "vault_label": known_vaults.get(address),
        })
    return {
        "observed_at_utc": observed_at,
        "source": "Solana RPC getTokenLargestAccounts",
        "accounts": accounts,
        "accounts_returned": len(accounts),
        "total_share_of_supply_pct": (
            _share_of_supply_pct(total, supply) if accounts else None
        ),
        "supply_known": supply_known,
    }


# The vault-account caveat (Route 1): the largest token accounts
# include pool vaults, not only human holders. This wording is
# used verbatim in §5 and in substance in the §6 finding, so the
# limitation is stated wherever the accounts are shown.
LARGEST_ACCOUNTS_CAVEAT = (
    "Largest token accounts (includes pool vaults): the largest "
    "accounts include pool vaults, not only individual holders. "
    "Known vaults are labelled; unrecognised pool vaults may "
    "remain in this list, so these figures describe the largest "
    "token accounts, not verified human holders. No "
    "historical-holder claim is made from this snapshot, and no "
    "holder count is established by it."
)


def _normalize_holder_census(
    holder_census, *, supply, known_vaults, observed_at,
    known_pool_owners=(),
) -> dict | None:
    """Normalize the raw holder-census record for the report.

    Returns None when no lookup ran, else a record with
    ``{"status", "mint", "observed_at_utc", "source",
    "holder_count", "account_count",
    "zero_balance_account_count", "distinct_owners_all",
    "total_share_of_supply_pct", "top_10_share_pct",
    "top_25_share_pct", "top_50_share_pct", "top_100_share_pct",
    "long_tail_share_pct", "supply_match", "supply_known",
    "non_zero_supply_sum_raw", "distribution", "pages_walked",
    "walk_attempts", "retrieved_from", "error"}``. Only a "complete" record
    carries a holder count and distribution shares; an
    incomplete or failed record carries its status and reason
    and no count — never a partial count presented as complete.
    The distribution is the record's top owners (at most 100),
    each with its share of supply (None when supply is unknown)
    and its vault label (None when none of its accounts is a
    known vault — the same known-vault source as
    :func:`_normalize_largest_accounts`). The raw amounts stay
    in the record; shares are presentation figures derived
    from them. The owner list arrives under two names: the raw
    walk record names it ``top_owners`` and the NORMALIZED
    record stored in Postgres names it ``distribution`` — both
    are accepted, so a reused stored record carries its full
    distribution through (DEFECT-1, 8 Dec 2026: the old code
    read only ``top_owners``, so a reused normalized record
    lost its distribution and the shares silently defaulted to
    0.0). The same holds for the supply: the raw form's
    ``supply`` and the normalized form's ``supply_raw``. Top
    shares are computed only when the owner list is non-empty:
    a complete record with holders and no owner list leaves
    the shares None (UNKNOWN), never a 0.0 defaulted from an
    empty sum.
    """
    if holder_census is None:
        return None
    if not isinstance(holder_census, dict):
        return {
            "status": "failed",
            "mint": None,
            "observed_at_utc": observed_at,
            "source": "Helius DAS getTokenAccounts",
            "holder_count": None,
            "account_count": 0,
            "zero_balance_account_count": 0,
            "distinct_owners_all": 0,
            "total_share_of_supply_pct": None,
            "top_10_share_pct": None,
            "top_25_share_pct": None,
            "top_50_share_pct": None,
            "top_100_share_pct": None,
            "top_10_non_vault_share_pct": None,
            "pool_vault_share_pct": None,
            "labelled_pool_vault_owner_count": 0,
            "long_tail_share_pct": None,
            "supply_match": None,
            "supply_known": False,
            "non_zero_supply_sum_raw": 0,
            "supply_raw": None,
            "distribution": [],
            "pages_walked": 0,
            "walk_attempts": 0,
            "retrieved_from": None,
            "error": "holder-census record is not an object",
        }
    status = holder_census.get("status")
    error = holder_census.get("error")
    if status not in ("complete", "incomplete", "failed",
                      "not_attempted"):
        status = "failed"
        error = error or "holder-census record has no status"
    observed = holder_census.get("observed_at_utc") or observed_at
    # Supply under either name: the raw walk record carries
    # ``supply``; the normalized record stored in Postgres
    # carries ``supply_raw`` (DEFECT-1). Prefer a valid int
    # under either name; otherwise the supply is unknown here.
    supply_raw = holder_census.get("supply")
    if not isinstance(supply_raw, int) or isinstance(supply_raw, bool) \
            or supply_raw <= 0:
        supply_raw = holder_census.get("supply_raw")
    if not isinstance(supply_raw, int) or isinstance(supply_raw, bool) \
            or supply_raw <= 0:
        supply_raw = None
    base = {
        "status": status,
        "mint": holder_census.get("mint"),
        "observed_at_utc": observed,
        "source": "Helius DAS getTokenAccounts",
        "holder_count": None,
        "account_count": holder_census.get("account_count") or 0,
        "zero_balance_account_count": (
            holder_census.get("zero_balance_account_count") or 0
        ),
        "distinct_owners_all": (
            holder_census.get("distinct_owners_all") or 0
        ),
        "total_share_of_supply_pct": None,
        "top_10_share_pct": None,
        "top_25_share_pct": None,
        "top_50_share_pct": None,
        "top_100_share_pct": None,
        "top_10_non_vault_share_pct": None,
        "pool_vault_share_pct": None,
        "labelled_pool_vault_owner_count": 0,
        "long_tail_share_pct": None,
        "supply_match": holder_census.get("supply_match"),
        "supply_known": bool(holder_census.get("supply_known")),
        "non_zero_supply_sum_raw": (
            holder_census.get("non_zero_supply_sum_raw") or 0
        ),
        "supply_raw": supply_raw,
        "distribution": [],
        "pages_walked": holder_census.get("pages_walked") or 0,
        "walk_attempts": holder_census.get("walk_attempts") or 0,
        "retrieved_from": holder_census.get("retrieved_from"),
        "error": error,
    }
    if status != "complete":
        return base
    supply_known = isinstance(supply, int) and supply > 0
    base["supply_known"] = supply_known
    # The owner list under either name (see the docstring):
    # ``top_owners`` on a raw walk record, ``distribution`` on
    # a normalized stored record. Both entries carry the same
    # owner / amount_raw / account_addresses shape, and the
    # shares below are recomputed from the amounts either way.
    top_owners = (
        holder_census.get("top_owners")
        or holder_census.get("distribution")
        or []
    )
    distribution: list[dict] = []
    amounts: list[int] = []
    for entry in top_owners:
        if not isinstance(entry, dict):
            continue
        owner = entry.get("owner")
        amount = entry.get("amount_raw")
        if not isinstance(owner, str) or not isinstance(amount, int):
            continue
        addresses = entry.get("account_addresses") or []
        vault_label = None
        for address in addresses:
            if isinstance(address, str) and address in known_vaults:
                vault_label = known_vaults[address]
                break
        if vault_label is None and owner in known_pool_owners:
            # The owner is a discovered pool itself (any quote
            # asset — a non-SOL-quote pool is outside the D-19
            # measurement scope, but its vault is still a pool
            # vault, never a holder: founder ruling 11 Dec 2026).
            vault_label = f"pool vault of discovered pool `{owner}`"
        amounts.append(amount)
        distribution.append({
            "owner": owner,
            "amount_raw": amount,
            "share_of_supply_pct": _share_of_supply_pct(amount, supply),
            "account_addresses": list(addresses),
            "is_pool_vault": vault_label is not None,
            "vault_label": vault_label,
        })
    base["distribution"] = distribution
    holder_count = holder_census.get("holder_count")
    base["holder_count"] = (
        holder_count if isinstance(holder_count, int) else None
    )
    if supply_known:
        non_zero_sum = base["non_zero_supply_sum_raw"]
        base["total_share_of_supply_pct"] = _share_of_supply_pct(
            non_zero_sum, supply
        )
        # Top shares are derived from the owner list: with no
        # owners there is nothing to share out, so the shares
        # stay None (UNKNOWN) — never a 0.0 defaulted from an
        # empty sum (DEFECT-1).
        if amounts:
            top_shares = {}
            for n, key in ((10, "top_10_share_pct"),
                           (25, "top_25_share_pct"),
                           (50, "top_50_share_pct"),
                           (100, "top_100_share_pct")):
                top_shares[key] = _share_of_supply_pct(
                    sum(amounts[:n]), supply
                )
            base.update(top_shares)
            # Vault-excluded concentration (founder ruling
            # 11 Dec 2026): labelled pool vaults stay in the
            # census distribution above, labelled and visible,
            # but the top-10 concentration figure is over
            # non-vault holders only. Exact only when the
            # distribution proves it (see
            # _concentration_figures); otherwise None.
            vault_amounts = [
                entry["amount_raw"] for entry in distribution
                if entry["is_pool_vault"]
            ]
            non_vault_amounts = [
                entry["amount_raw"] for entry in distribution
                if not entry["is_pool_vault"]
            ]
            base["labelled_pool_vault_owner_count"] = len(vault_amounts)
            base["pool_vault_share_pct"] = _share_of_supply_pct(
                sum(vault_amounts), supply
            )
            holder_count_value = base["holder_count"]
            covers_all = len(distribution) < 100 or (
                isinstance(holder_count_value, int)
                and holder_count_value <= len(distribution)
            )
            if len(non_vault_amounts) >= 10 or covers_all:
                base["top_10_non_vault_share_pct"] = (
                    _share_of_supply_pct(
                        sum(non_vault_amounts[:10]), supply
                    )
                )
            if (
                base["total_share_of_supply_pct"] is not None
                and base["top_100_share_pct"] is not None
            ):
                base["long_tail_share_pct"] = round(
                    base["total_share_of_supply_pct"]
                    - base["top_100_share_pct"],
                    4,
                )
    return base


def _normalize_liquidity_lock(liquidity_lock, *, observed_at) -> dict | None:
    """Normalize the raw liquidity-lock record for the report.

    Returns None when no lookup ran, else a record with
    ``{"status", "mint", "observed_at_utc", "source",
    "pools", "pools_attempted", "pools_determined",
    "pools_unresolved", "pools_skipped", "retrieved_from",
    "error"}``. Each pool carries its address, program, LP
    mint, status, LP mint supply and authorities, holder
    count, walk record, top LP holders, supply
    reconciliation, evidence references, reason and the
    locker-registry limitation. Only a "complete" record has
    every attempted pool determined; an "incomplete" record
    carries the determined pools alongside the unresolved
    ones with their reasons; a "failed" record carries its
    pools with their reasons and no determination. No pool
    status is ever guessed: "locked" means the LP mint
    supply is 0 with a reconciled empty holder walk,
    "unlocked" means LP tokens are held by one or more
    wallets, and anything else is "unresolved" with the
    reason stated. The LP mint authority is recorded as
    evidence, never the decider: both in-scope programs
    (Raydium AMM V4, PumpSwap) hold it under normal
    operation, so its presence or absence is not a lock
    signal.
    """
    if liquidity_lock is None:
        return None
    if not isinstance(liquidity_lock, dict):
        return {
            "status": "failed",
            "mint": None,
            "observed_at_utc": observed_at,
            "source": (
                "Solana RPC getAccountInfo + "
                "Helius DAS getTokenAccounts"
            ),
            "pools": [],
            "pools_attempted": 0,
            "pools_determined": 0,
            "pools_unresolved": 0,
            "pools_skipped": 0,
            "retrieved_from": None,
            "error": "liquidity-lock record is not an object",
        }
    status = liquidity_lock.get("status")
    error = liquidity_lock.get("error")
    if status not in ("complete", "incomplete", "failed",
                      "not_attempted"):
        status = "failed"
        error = error or "liquidity-lock record has no status"
    observed = liquidity_lock.get("observed_at_utc") or observed_at
    base = {
        "status": status,
        "mint": liquidity_lock.get("mint"),
        "observed_at_utc": observed,
        "source": (
            "Solana RPC getAccountInfo + "
            "Helius DAS getTokenAccounts"
        ),
        "pools": [],
        "pools_attempted": 0,
        "pools_determined": 0,
        "pools_unresolved": 0,
        "pools_skipped": liquidity_lock.get("pools_skipped") or 0,
        "retrieved_from": liquidity_lock.get("retrieved_from"),
        "error": error,
    }
    if status == "not_attempted":
        return base
    pools: list[dict] = []
    for entry in liquidity_lock.get("pools") or []:
        if not isinstance(entry, dict):
            continue
        address = entry.get("pool")
        if not isinstance(address, str) or not address:
            continue
        pool_status = entry.get("status")
        if pool_status not in ("locked", "unlocked", "unresolved"):
            pool_status = "unresolved"
        top_holders: list[dict] = []
        for holder in entry.get("lp_top_holders") or []:
            if not isinstance(holder, dict):
                continue
            owner = holder.get("owner")
            amount = holder.get("amount_raw")
            if not isinstance(owner, str) or not isinstance(amount, int):
                continue
            top_holders.append({
                "owner": owner,
                "amount_raw": amount,
                "share_of_lp_supply_pct": holder.get(
                    "share_of_lp_supply_pct"
                ),
                "account_addresses": list(
                    holder.get("account_addresses") or []
                ),
                "is_creator": bool(holder.get("is_creator")),
            })
        pools.append({
            "pool": address,
            "dex": entry.get("dex"),
            "lp_mint": entry.get("lp_mint"),
            "status": pool_status,
            "lp_mint_supply": entry.get("lp_mint_supply"),
            "lp_mint_decimals": entry.get("lp_mint_decimals"),
            "lp_mint_authority": entry.get("lp_mint_authority"),
            "lp_mint_freeze_authority": entry.get(
                "lp_mint_freeze_authority"
            ),
            "lp_holder_count": entry.get("lp_holder_count"),
            "lp_accounts_walked": entry.get("lp_accounts_walked") or 0,
            "lp_pages_walked": entry.get("lp_pages_walked") or 0,
            "lp_walk_complete": bool(entry.get("lp_walk_complete")),
            "lp_top_holders": top_holders,
            "lp_non_zero_sum_raw": entry.get("lp_non_zero_sum_raw") or 0,
            "lp_supply_reconciled": entry.get("lp_supply_reconciled"),
            "evidence": list(entry.get("evidence") or []),
            "observed_at_utc": entry.get("observed_at_utc") or observed,
            "reason": entry.get("reason"),
            "limitation": entry.get("limitation"),
        })
    base["pools"] = pools
    attempted = liquidity_lock.get("pools_attempted")
    base["pools_attempted"] = (
        attempted if isinstance(attempted, int) else len(pools)
    )
    base["pools_determined"] = sum(
        1 for p in pools if p["status"] in ("locked", "unlocked")
    )
    base["pools_unresolved"] = len(pools) - base["pools_determined"]
    return base


# The holder-census caveat: a census is a current snapshot of
# distinct owners, not a historical holder count and not an
# entity-level concentration figure. This wording is used
# verbatim in §5 and in substance in the §10 holder-count fact,
# so the limitation is stated wherever the census is shown.
HOLDER_CENSUS_CAVEAT = (
    "Holder census (a current snapshot, not a historical one): "
    "this count is the distinct owners holding a non-zero "
    "balance at the observation time — it is not the holder "
    "count at any earlier time, and it does not establish "
    "bundling or entity-level concentration: one entity can "
    "hold this token in many wallets, so the raw distribution "
    "understates true concentration. Known pool vaults are "
    "labelled, not removed. No holder-seniority claim is made "
    "from this snapshot."
)


def _normalize_owner_scan(owner_scan, *, observed_at) -> dict | None:
    """Normalize the raw owner-scan record for the report.

    Returns None when no scan ran, else a record with
    ``{"status", "mint", "observed_at_utc", "source", "pools",
    "pool_count", "on_chain_only_count",
    "in_provider_lists_count", "provider_lists_complete",
    "owners_scanned", "batches", "census_observed_at_utc",
    "retrieved_from", "coverage", "error"}``. Only a "complete"
    record carries a pool list; an incomplete, failed, or
    unattempted record carries its status and reason and no
    pools — never a partial pool list presented as complete.
    Each pool carries its address, program, mints, vaults,
    ``in_provider_lists`` mark, and vault balances as read
    (never a boundary-liquidity figure: an on-chain-only pool
    has no boundary trade, so its boundary liquidity is
    UNAVAILABLE, not a number — see §2/§10). The coverage
    statement is carried verbatim from the record (falling back
    to the module constant) so the report states the 2-program
    limit, never implies it.
    """
    if owner_scan is None:
        return None
    if not isinstance(owner_scan, dict):
        return {
            "status": "failed",
            "mint": None,
            "observed_at_utc": observed_at,
            "source": "Solana RPC getMultipleAccounts",
            "pools": [],
            "pool_count": 0,
            "on_chain_only_count": 0,
            "in_provider_lists_count": 0,
            "provider_lists_complete": None,
            "owners_scanned": 0,
            "batches": 0,
            "census_observed_at_utc": None,
            "retrieved_from": None,
            "coverage": OWNER_SCAN_COVERAGE,
            "error": "owner-scan record is not an object",
        }
    status = owner_scan.get("status")
    error = owner_scan.get("error")
    if status not in ("complete", "incomplete", "failed",
                      "not_attempted"):
        status = "failed"
        error = error or "owner-scan record has no status"
    observed = owner_scan.get("observed_at_utc") or observed_at
    base = {
        "status": status,
        "mint": owner_scan.get("mint"),
        "observed_at_utc": observed,
        "source": "Solana RPC getMultipleAccounts",
        "pools": [],
        "pool_count": 0,
        "on_chain_only_count": 0,
        "in_provider_lists_count": 0,
        "provider_lists_complete": None,
        "owners_scanned": owner_scan.get("owners_scanned") or 0,
        "batches": owner_scan.get("batches") or 0,
        "census_observed_at_utc": owner_scan.get(
            "census_observed_at_utc"
        ),
        "retrieved_from": owner_scan.get("retrieved_from"),
        "coverage": (
            owner_scan.get("coverage") or OWNER_SCAN_COVERAGE
        ),
        "error": error,
    }
    if status != "complete":
        return base
    pools: list[dict] = []
    for entry in owner_scan.get("pools") or []:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        if not isinstance(address, str) or not address:
            continue
        pools.append({
            "address": address,
            "dex": entry.get("dex"),
            "base_mint": entry.get("base_mint"),
            "quote_mint": entry.get("quote_mint"),
            "base_vault": entry.get("base_vault"),
            "quote_vault": entry.get("quote_vault"),
            "lp_mint": entry.get("lp_mint"),
            "pool_open_time": entry.get("pool_open_time"),
            "pool_created_at": entry.get("pool_created_at"),
            "in_provider_lists": bool(entry.get("in_provider_lists")),
            "base_vault_amount_raw": entry.get("base_vault_amount_raw"),
            "quote_vault_amount_raw": entry.get(
                "quote_vault_amount_raw"
            ),
            "vault_balances_observed_at": entry.get(
                "vault_balances_observed_at"
            ),
            "vault_balances_verified": entry.get(
                "vault_balances_verified"
            ),
            "vault_balance_error": entry.get("vault_balance_error"),
        })
    base["pools"] = pools
    base["pool_count"] = len(pools)
    base["in_provider_lists_count"] = sum(
        1 for p in pools if p["in_provider_lists"]
    )
    base["on_chain_only_count"] = (
        len(pools) - base["in_provider_lists_count"]
    )
    base["provider_lists_complete"] = (
        base["on_chain_only_count"] == 0
    )
    return base


# The transfer-trace caveat: observed transfers are transfers
# only. This wording is used verbatim in §5 and in substance in
# the §10 transfer-trace fact, so the limitation is stated
# wherever the trace is shown.
TRANSFER_TRACE_CAVEAT = (
    "Observed transfers are transfers only: they do not establish "
    "a relationship, common control, or coordination between the "
    "wallets involved. A transfer moves tokens between token "
    "accounts; a counterparty is named as a wallet only when its "
    "token-account owner is established — otherwise the "
    "token-account address is reported and its owner is stated "
    "as not established. A BOUNDED window covers only the walked "
    "window: transfers outside it are not established."
)


def _normalize_transfer_trace(trace, *, observed_at) -> dict | None:
    """Normalize the raw transfer-trace record for the report.

    Returns None when no lookup ran, else a record with
    ``{"status", "mint", "observed_at_utc", "source", "targets",
    "transfers", "transfer_count", "wallets_traced",
    "signatures_walked", "transactions_fetched",
    "transactions_skipped_failed", "transactions_fetch_failed",
    "transfers_skipped_unverified", "instructions_unparsed",
    "derivation", "creation_signature", "retrieved_from",
    "error"}``. Only a "complete" or "incomplete" record carries
    a transfer list — and an incomplete record's list is exactly
    its walked (bounded) windows' transfers, never a complete
    history presented as one: each target carries its window
    (newest/oldest) and whether the beginning of its history was
    reached, so renderers state the bound. A failed or
    unattempted record carries its status and reason and no
    transfers. Each transfer carries its signature, instruction
    index and type, slot and block time, raw amount, source and
    destination token accounts, each side's owner as established
    from the transaction's token balances (or None with the
    established flag False), and ``traced`` — the involved
    traced wallets with their direction (``"in"`` / ``"out"`` /
    ``"self"``). Amounts stay raw here; renderers format them
    in UI units from the mint's decimals.
    """
    if trace is None:
        return None
    if not isinstance(trace, dict):
        return {
            "status": "failed",
            "mint": None,
            "observed_at_utc": observed_at,
            "source": "Solana RPC getSignaturesForAddress + getTransaction",
            "targets": [],
            "transfers": [],
            "transfer_count": 0,
            "wallets_traced": 0,
            "signatures_walked": 0,
            "transactions_fetched": 0,
            "transactions_skipped_failed": 0,
            "transactions_fetch_failed": 0,
            "transfers_skipped_unverified": 0,
            "instructions_unparsed": 0,
            "derivation": None,
            "creation_signature": None,
            "retrieved_from": None,
            "error": "transfer-trace record is not an object",
        }
    status = trace.get("status")
    error = trace.get("error")
    if status not in ("complete", "incomplete", "failed",
                      "not_attempted"):
        status = "failed"
        error = error or "transfer-trace record has no status"
    observed = trace.get("observed_at_utc") or observed_at
    base = {
        "status": status,
        "mint": trace.get("mint"),
        "observed_at_utc": observed,
        "source": "Solana RPC getSignaturesForAddress + getTransaction",
        "targets": [],
        "transfers": [],
        "transfer_count": 0,
        "wallets_traced": 0,
        "signatures_walked": trace.get("signatures_walked") or 0,
        "transactions_fetched": trace.get("transactions_fetched") or 0,
        "transactions_skipped_failed": (
            trace.get("transactions_skipped_failed") or 0
        ),
        "transactions_fetch_failed": (
            trace.get("transactions_fetch_failed") or 0
        ),
        "transfers_skipped_unverified": (
            trace.get("transfers_skipped_unverified") or 0
        ),
        "instructions_unparsed": (
            trace.get("instructions_unparsed") or 0
        ),
        "derivation": trace.get("derivation"),
        "creation_signature": trace.get("creation_signature"),
        "retrieved_from": trace.get("retrieved_from"),
        "error": error,
    }
    for entry in trace.get("targets") or []:
        if not isinstance(entry, dict):
            continue
        wallet = entry.get("wallet")
        if not isinstance(wallet, str) or not wallet:
            continue
        base["targets"].append({
            "wallet": wallet,
            "role": entry.get("role"),
            "status": entry.get("status"),
            "transfers_found": entry.get("transfers_found") or 0,
            "signatures_walked": entry.get("signatures_walked") or 0,
            "transactions_fetched": (
                entry.get("transactions_fetched") or 0
            ),
            "window_newest_signature": entry.get(
                "window_newest_signature"
            ),
            "window_oldest_signature": entry.get(
                "window_oldest_signature"
            ),
            "window_newest": entry.get("window_newest"),
            "window_oldest": entry.get("window_oldest"),
            "window_complete": bool(entry.get("window_complete")),
            "error": entry.get("error"),
        })
    base["wallets_traced"] = len(base["targets"])
    if status not in ("complete", "incomplete"):
        return base
    transfers: list[dict] = []
    for entry in trace.get("transfers") or []:
        if not isinstance(entry, dict):
            continue
        signature = entry.get("signature")
        if not isinstance(signature, str) or not signature:
            continue
        amount_raw = entry.get("amount_raw")
        if not isinstance(amount_raw, int) or isinstance(amount_raw, bool):
            continue
        traced = entry.get("traced")
        if not isinstance(traced, dict) or not traced:
            continue
        transfers.append({
            "signature": signature,
            "instruction_index": entry.get("instruction_index"),
            "instruction_type": entry.get("instruction_type"),
            "slot": entry.get("slot"),
            "block_time": entry.get("block_time"),
            "block_time_unix": entry.get("block_time_unix"),
            "amount_raw": amount_raw,
            "source_token_account": entry.get("source_token_account"),
            "destination_token_account": entry.get(
                "destination_token_account"
            ),
            "source_owner": entry.get("source_owner"),
            "source_owner_established": bool(
                entry.get("source_owner_established")
            ),
            "destination_owner": entry.get("destination_owner"),
            "destination_owner_established": bool(
                entry.get("destination_owner_established")
            ),
            "traced": dict(traced),
        })
    base["transfers"] = transfers
    base["transfer_count"] = len(transfers)
    return base


def _risk_fact(
    *,
    fact_id: str,
    subject: str,
    classification: str,
    value: str,
    evidence: str,
    observed_at: str,
    means: str,
    does_not_establish: str,
    address: str | None = None,
) -> dict:
    """One risk-relevant fact (Route 4): value, evidence,
    observation time, classification, and the plain-language
    lines saying what it means and what it does not establish.
    ``address`` carries a pubkey the fact is about (a mint or
    freeze authority), so renderers can show it mode-aware;
    ``value`` itself stays plain text ("present" / "disabled
    (none)")."""
    return {
        "id": fact_id,
        "subject": subject,
        "classification": classification,
        "value": value,
        "address": address,
        "evidence": evidence,
        "observed_at_utc": observed_at,
        "means": means,
        "does_not_establish": does_not_establish,
    }


def _current_balances_text(current: dict) -> str:
    """The two vault balances in native units (Route 2).

    "12.5 SOL and 1,234,567 JOB" — exact strings from the
    vault reads, never a USD figure and never a zero when a
    balance is missing (a missing key renders as UNKNOWN).
    """
    sol = current.get("sol_ui_amount")
    token = current.get("token_ui_amount")
    symbol = current.get("token_symbol") or "token units"
    sol_text = str(sol) if sol is not None else "UNKNOWN"
    token_text = str(token) if token is not None else "UNKNOWN"
    return f"{sol_text} SOL and {token_text} {symbol}"


def _format_current_liquidity(current: dict | None) -> str:
    """The §4 current-liquidity bullet for one observation
    (Route 2 narrow).

    Always labelled CURRENT / point-in-time and OBSERVED, and
    always distinguished from the boundary liquidity: a single
    point-in-time vault read is not a boundary measurement and
    is never EXACT under Route C rules. A failed or unrun read
    is UNKNOWN with the reason; an unpriced read still reports
    the native balances and says the USD total is UNKNOWN.
    """
    if current is None:
        return (
            "- Current liquidity (USD): UNKNOWN — no current "
            "vault-balance read ran in this check, so there is no "
            "current figure to report."
        )
    if current.get("error"):
        return (
            "- Current liquidity (USD): UNKNOWN — "
            f"{current['error']}. No partial figure is reported."
        )
    observed_at = current.get("observed_at_utc") or "UNKNOWN"
    evidence = (
        "Solana RPC `getTokenAccountBalance` on "
        f"`{current.get('sol_vault')}` and "
        f"`{current.get('token_vault')}`"
    )
    total = current.get("liquidity_usd")
    if total is not None:
        return (
            "- Current liquidity (USD): "
            f"{_fmt_usd(total) or 'UNKNOWN'} — OBSERVED, a "
            "point-in-time read (observed "
            f"{_fmt_iso_seconds(observed_at)}): the measured pool's "
            f"vaults held {_current_balances_text(current)}, priced "
            "at the pool's current prices. Evidence: "
            f"{evidence}. This is the liquidity now, not the "
            "boundary liquidity above; it is a single point-in-time "
            "read, not EXACT under Route C rules."
        )
    return (
        "- Current liquidity (USD): UNKNOWN — "
        f"{current.get('unpriced_reason') or 'a price was not available'}"
        f", so no USD total is computed. The measured pool's vaults "
        f"held {_current_balances_text(current)} at the point-in-time "
        f"read (observed {_fmt_iso_seconds(observed_at)}). Evidence: "
        f"{evidence}. Native balances only — never presented as a "
        "USD figure."
    )


def _build_risk_facts(
    *,
    mint: str,
    solana_mint: dict | None,
    largest: dict | None,
    observations: list[LiquidityObservation],
    market_summaries: list[MarketSummary],
    resolution: TokenResolution,
    generated_at: str,
    creator: dict | None = None,
    holder_census: dict | None = None,
    owner_scan: dict | None = None,
    liquidity_lock: dict | None = None,
    transfer_trace: dict | None = None,
    originality: dict | None = None,
) -> list[dict]:
    """Build the §10 risk-relevant facts from data the report
    already holds — no new data path, no new inference.

    Every fact carries its value, evidence, observation time,
    classification, and plain-language "means" /
    "does not establish" lines. Facts that cannot be
    established stay UNKNOWN with the reason stated, never
    guessed: liquidity lock status (when no lock check ran or
    no pool could be determined — see below), deployer share
    (one wallet's holding is not a share of everything the
    deployer controls, even once the creator wallet is
    identified) and holder count (when no completed census
    exists — see below), and originality (a clean authority
    audit does not distinguish originals from copycats — see
    §6). No fact is phrased as a risk judgment: there is no
    score, tier, verdict, severity, or trade recommendation
    anywhere in this section.

    ``creator`` is the creator record from
    ``tailproof.identity.creator`` (or None when no creator
    lookup ran): the deployer / creator and creator-holding
    facts render from it, and the deployer-share reason
    follows whether the creator is identified.

    ``holder_census`` is the NORMALIZED census record from
    :func:`_normalize_holder_census` (or None when no census
    lookup ran): the holder-count fact is OBSERVED from it
    when it is complete, and the largest-accounts fact gains
    the full-distribution shares. An incomplete or failed
    census leaves the holder count UNKNOWN with its reason.

    ``owner_scan`` is the NORMALIZED owner-scan record from
    :func:`_normalize_owner_scan` (or None when no scan ran):
    the pool-list-completeness fact is OBSERVED from it when it
    is complete, and UNKNOWN with its reason otherwise.

    ``liquidity_lock`` is the NORMALIZED lock record from
    :func:`_normalize_liquidity_lock` (or None when no lock
    lookup ran): the liquidity-lock fact is OBSERVED from it
    when at least one pool was determined — locked means the
    LP mint supply is 0 with a reconciled empty holder walk,
    unlocked means LP tokens are held by wallets that can burn
    them to withdraw liquidity — with each pool named with its
    status and reason, including the unresolved pools of a
    mixed record. No pool could be determined, or no lookup
    ran, leaves the fact UNKNOWN with its reason. The LP mint
    authority is recorded as evidence, never the decider, and
    the no-locker-registry limitation is stated wherever the
    fact is shown.

    ``transfer_trace`` is the NORMALIZED transfer-trace record
    from :func:`_normalize_transfer_trace` (or None when no trace
    lookup ran): the transfer-trace fact is OBSERVED from it when
    it is complete or incomplete — an incomplete record's
    transfers are OBSERVED facts about its stated (bounded)
    windows, never a complete history — and UNKNOWN with its
    reason otherwise. Every transfer fact states plainly that
    observed transfers are transfers only: they do not establish
    a relationship, common control, or coordination.

    ``originality`` is the same-symbol ordering record from
    :mod:`tailproof.identity.originality` (or None when no search
    ran): the originality fact is OBSERVED from it when the
    search is complete — "Earliest pool created among N
    same-name/same-symbol mints found" or "an earlier
    same-symbol mint exists" — with the provider-bounded caveat
    in ``does_not_establish``. It is NEVER VERIFIED original:
    earliest-among-found is the strongest observable proxy, not
    an absolute originality proof, and a residual UNKNOWN is
    kept for the absolute "original vs copycat" phrasing. An
    incomplete or failed search leaves the fact UNKNOWN with its
    reason; an incomplete search never supports a "no earlier
    mint exists" claim.
    """
    mint_evidence = f"Solana RPC `getAccountInfo` for `{mint}`"
    facts: list[dict] = []
    # A completed census (normalized): the distinct-owner
    # non-zero holder count and the full distribution. Computed
    # once for the largest-accounts and holder-count facts.
    census_complete = (
        isinstance(holder_census, dict)
        and holder_census.get("status") == "complete"
        and isinstance(holder_census.get("holder_count"), int)
    )

    # 1–2. Mint / freeze authority — VERIFIED by the direct
    # on-chain mint-account read (Route 1's get_mint_info path).
    mint_ok = isinstance(solana_mint, dict) and not solana_mint.get("error")
    mint_lookup_note = (
        f"the mint lookup failed ({solana_mint['error']})"
        if isinstance(solana_mint, dict) and solana_mint.get("error")
        else "no mint lookup ran in this check"
    )
    for fact_id, subject, authority_key, present_means, absent_means in (
        (
            "mint_authority",
            "Mint authority",
            "mint_authority",
            "The holder of this authority can create new tokens.",
            "No new tokens can be created through a mint authority "
            "— minting is disabled.",
        ),
        (
            "freeze_authority",
            "Freeze authority",
            "freeze_authority",
            "The holder of this authority can freeze token accounts.",
            "Token accounts cannot be frozen through a freeze "
            "authority.",
        ),
    ):
        authority = solana_mint.get(authority_key) if mint_ok else None
        if mint_ok:
            facts.append(_risk_fact(
                fact_id=fact_id,
                subject=subject,
                classification="VERIFIED",
                value="present" if authority else "disabled (none)",
                address=authority if authority else None,
                evidence=mint_evidence,
                observed_at=generated_at,
                means=present_means if authority else absent_means,
                does_not_establish=(
                    "This does not establish who holds the authority, "
                    "whether the authority will be renounced later, "
                    "or whether the token is original."
                ),
            ))
        else:
            facts.append(_risk_fact(
                fact_id=fact_id,
                subject=subject,
                classification="UNKNOWN",
                value=f"UNKNOWN — {mint_lookup_note}.",
                evidence=mint_evidence,
                observed_at=generated_at,
                means=(
                    f"Nothing is established about the {subject.lower()}."
                ),
                does_not_establish=(
                    "A failed or unrun lookup is not evidence that no "
                    f"{subject.lower()} exists."
                ),
            ))

    # 3. Total supply + decimals — VERIFIED by the same read.
    supply = solana_mint.get("supply") if mint_ok else None
    decimals = solana_mint.get("decimals") if mint_ok else None
    if mint_ok and isinstance(supply, int):
        supply_value = (
            f"{supply:,} raw units"
            + (f" ({decimals} decimals)" if decimals is not None else "")
        )
        facts.append(_risk_fact(
            fact_id="total_supply",
            subject="Total supply",
            classification="VERIFIED",
            value=supply_value,
            evidence=mint_evidence,
            observed_at=generated_at,
            means=(
                "This is the total number of tokens recorded on-chain "
                "at the observation time."
            ),
            does_not_establish=(
                "This does not establish how the supply is "
                "distributed, or whether more can be created — that "
                "is the mint-authority fact above."
            ),
        ))
    else:
        facts.append(_risk_fact(
            fact_id="total_supply",
            subject="Total supply",
            classification="UNKNOWN",
            value=(
                "UNKNOWN — the mint account did not return a supply."
                if mint_ok
                else f"UNKNOWN — {mint_lookup_note}."
            ),
            evidence=mint_evidence,
            observed_at=generated_at,
            means="Nothing is established about the total supply.",
            does_not_establish=(
                "A failed or unrun lookup is not evidence of any "
                "particular supply."
            ),
        ))

    # 4. Largest token accounts + shares — OBSERVED (Route 1
    # snapshot; vaults included unless identified). The vault
    # caveat is the does-not-establish line, verbatim.
    largest_evidence = "Solana RPC `getTokenLargestAccounts` for this mint"
    if largest is not None and not largest.get("error"):
        n_largest = largest["accounts_returned"]
        total_share = largest["total_share_of_supply_pct"]
        top_share = (
            largest["accounts"][0]["share_of_supply_pct"]
            if largest["accounts"] else None
        )
        if total_share is not None and top_share is not None:
            largest_value = (
                f"{n_largest} largest token accounts returned; together "
                f"they hold {total_share:.2f}% of supply; the largest "
                f"holds {top_share:.2f}% of supply"
            )
            largest_means = (
                f"The {n_largest} largest token accounts hold "
                f"{total_share:.2f}% of the supply between them."
            )
        elif total_share is not None:
            largest_value = (
                f"{n_largest} largest token accounts returned; together "
                f"they hold {total_share:.2f}% of supply"
            )
            largest_means = (
                f"The {n_largest} largest token accounts hold "
                f"{total_share:.2f}% of the supply between them."
            )
        else:
            largest_value = (
                f"{n_largest} largest token accounts returned; supply "
                "is unknown, so shares of supply are not shown"
            )
            largest_means = (
                f"These are the {n_largest} largest token accounts "
                "returned for this mint."
            )
        # Holder census: when a completed census exists, the
        # largest-accounts fact gains the full-distribution
        # shares (top-10/25/50/100 and the long tail) — the
        # top-20 list alone cannot show them. Unchanged when
        # there is no census.
        if census_complete:
            holder_count = holder_census["holder_count"]
            top_10 = holder_census.get("top_10_share_pct")
            top_25 = holder_census.get("top_25_share_pct")
            top_50 = holder_census.get("top_50_share_pct")
            top_100 = holder_census.get("top_100_share_pct")
            long_tail = holder_census.get("long_tail_share_pct")
            census_observed = holder_census.get("observed_at_utc")
            remaining = max(holder_count - 100, 0)
            if (
                top_10 is not None and top_25 is not None
                and top_50 is not None and top_100 is not None
                and long_tail is not None
            ):
                largest_value += (
                    f"; full distribution (holder census, observed "
                    f"{census_observed}): the top 10 holders hold "
                    f"{top_10:.2f}% of supply, top 25 {top_25:.2f}%, "
                    f"top 50 {top_50:.2f}%, top 100 {top_100:.2f}%, "
                    f"and the remaining {remaining:,} holders hold "
                    f"{long_tail:.2f}% (the long tail)"
                )
                largest_means += (
                    f" The full distribution: the top 10 holders hold "
                    f"{top_10:.2f}% of supply, top 25 {top_25:.2f}%, "
                    f"top 50 {top_50:.2f}%, top 100 {top_100:.2f}%, "
                    f"and the remaining {remaining:,} holders hold "
                    f"{long_tail:.2f}%."
                    + _non_vault_concentration_sentence(holder_census)
                )
            else:
                # Shares are None either because supply is unknown
                # or because the distribution itself was not
                # available: say which, never the wrong reason.
                if holder_census.get("supply_known"):
                    largest_value += (
                        f"; full distribution (holder census, observed "
                        f"{census_observed}): {holder_count:,} holders "
                        "in total; the holder distribution is not "
                        "available, so shares of supply are not shown"
                    )
                else:
                    largest_value += (
                        f"; full distribution (holder census, observed "
                        f"{census_observed}): {holder_count:,} holders in "
                        "total; supply is unknown, so shares of supply "
                        "are not shown"
                    )
                largest_means += (
                    f" The full distribution counts {holder_count:,} "
                    "holders in total."
                )
        facts.append(_risk_fact(
            fact_id="largest_accounts",
            subject="Largest token accounts",
            classification="OBSERVED",
            value=largest_value,
            evidence=largest_evidence,
            observed_at=generated_at,
            means=largest_means,
            does_not_establish=LARGEST_ACCOUNTS_CAVEAT,
        ))
    else:
        largest_note = (
            f"the lookup failed ({largest['error']})"
            if largest is not None
            else "no largest-accounts lookup ran in this check"
        )
        facts.append(_risk_fact(
            fact_id="largest_accounts",
            subject="Largest token accounts",
            classification="UNKNOWN",
            value=f"UNKNOWN — {largest_note}.",
            evidence=largest_evidence,
            observed_at=generated_at,
            means=(
                "Nothing is established about the largest token "
                "accounts."
            ),
            does_not_establish=(
                "A failed or unrun lookup is not evidence that no "
                "large accounts exist."
            ),
        ))

    # 5–6. Pool concentration + LP events for the measured pool —
    # OBSERVED, from the existing Route C observation and the
    # market summary. The LP-events fact carries the
    # observation's own classification (VERIFIED when the
    # measurement classified EXACT, otherwise OBSERVED).
    measured = [o for o in observations if o.error is None]
    unmeasured_n = len(resolution.pools) - len(measured)
    if measured:
        obs = measured[0]
        market = next(
            (s for s in market_summaries if s.pool == obs.pool), None
        )
        boundary_fig = _fmt_usd(obs.boundary_liquidity_usd) or "UNKNOWN"
        if market is not None and market.trade_count is not None:
            volume_fig = _fmt_usd(market.volume_usd) or "UNKNOWN"
            completeness = (
                "complete"
                if market.volume_complete
                else "PARTIAL lower bound"
            )
            market_value = (
                f"{market.trade_count} trades, {volume_fig} "
                f"({completeness}) in the first 24 hours"
            )
            market_means = (
                f"At the boundary — the last trade at or before T, 24 "
                f"hours after the pool was created — the measured pool "
                f"held {boundary_fig} of liquidity, and "
                f"{market.trade_count} trades totalling {volume_fig} "
                "were recorded in the first 24 hours."
            )
        else:
            market_value = (
                "no market summary was produced for the measured pool"
            )
            market_means = (
                f"At the boundary — the last trade at or before T, 24 "
                f"hours after the pool was created — the measured pool "
                f"held {boundary_fig} of liquidity."
            )
        # Route 2 narrow: the current liquidity for this same pool
        # joins the concentration fact — the boundary figure and
        # the current figure are two different claims, so the
        # "not the liquidity now" line is rewritten once a current
        # figure exists instead of contradicting it.
        current = obs.current_liquidity
        if current is None:
            current_suffix = (
                "; current liquidity UNKNOWN — no current "
                "vault-balance read ran in this check"
            )
            current_means = ""
            current_not_established = (
                "This is the liquidity at the boundary, not the "
                "liquidity now"
            )
        elif current.get("error"):
            current_suffix = (
                "; current liquidity UNKNOWN — the vault-balance "
                f"lookup failed ({current['error']})"
            )
            current_means = ""
            current_not_established = (
                "This is the liquidity at the boundary, not the "
                "liquidity now"
            )
        elif current.get("liquidity_usd") is not None:
            current_suffix = (
                "; current liquidity "
                f"{_fmt_usd(current['liquidity_usd'])} (OBSERVED, "
                "point-in-time, "
                f"{_fmt_iso_seconds(current.get('observed_at_utc'))})"
            )
            current_means = (
                " The vaults now hold "
                f"{_current_balances_text(current)}."
            )
            current_not_established = (
                "The boundary figure is the liquidity at the "
                "boundary, not the liquidity now; the current "
                "figure is a single point-in-time read, not a "
                "boundary measurement and not EXACT under Route C "
                "rules"
            )
        else:
            current_suffix = (
                "; current liquidity USD UNKNOWN — "
                f"{current.get('unpriced_reason') or 'a price was not available'}"
                f"; vaults now hold {_current_balances_text(current)} "
                "(OBSERVED, point-in-time)"
            )
            current_means = (
                " The vaults now hold "
                f"{_current_balances_text(current)}, reported in "
                "native units because no USD total could be computed."
            )
            current_not_established = (
                "The boundary figure is the liquidity at the "
                "boundary, not the liquidity now; the current "
                "figure is a single point-in-time read, not a "
                "boundary measurement and not EXACT under Route C "
                "rules"
            )
        facts.append(_risk_fact(
            fact_id="pool_concentration",
            subject="Pool concentration (measured pool)",
            classification="OBSERVED",
            value=(
                f"Boundary liquidity {boundary_fig} "
                f"({obs.classification or 'UNCLASSIFIED'}) for the "
                f"measured pool `{obs.pool}` at T "
                f"({obs.horizon_iso or 'UNKNOWN'}); market: "
                f"{market_value}"
                f"{current_suffix}"
            ),
            evidence=(
                f"Boundary transaction `{obs.boundary_tx_hash}`; "
                "market summary in §3"
                + (
                    "; Solana RPC `getTokenAccountBalance` on the "
                    "measured pool's vaults"
                    if current is not None
                    and not current.get("error") else ""
                )
            ),
            observed_at=generated_at,
            means=market_means + current_means,
            does_not_establish=(
                current_not_established
                + (
                    f"; the other {unmeasured_n} discovered pool(s) "
                    "were not measured, so this says nothing about "
                    "them."
                    if unmeasured_n > 0
                    else "; every discovered pool was measured, so "
                    "this still says nothing about pools that were "
                    "not discovered."
                )
            ),
        ))
        walk_state = _bool_word(
            obs.walk_complete,
            true_word="complete", false_word="not complete",
        )
        lp_count = (
            str(obs.lp_event_count)
            if obs.lp_event_count is not None else "not recorded"
        )
        unknown_count = (
            str(obs.unknown_event_count)
            if obs.unknown_event_count is not None else "not recorded"
        )
        if (obs.walk_complete and obs.lp_event_count == 0
                and obs.unknown_event_count == 0):
            lp_means = (
                "Nothing was found that would change the boundary "
                "balance before T."
            )
        elif (obs.lp_event_count is not None
                and obs.unknown_event_count is not None):
            lp_means = (
                f"{obs.lp_event_count} LP event(s) and "
                f"{obs.unknown_event_count} unknown event(s) were found "
                "between the boundary and T."
            )
        else:
            lp_means = (
                "The walk over (boundary, T] was not completed, so the "
                "events in that window are not established."
            )
        facts.append(_risk_fact(
            fact_id="lp_events",
            subject="LP events in (boundary, T]",
            classification=(
                "VERIFIED" if obs.classification == "EXACT" else "OBSERVED"
            ),
            value=(
                f"Walk over (boundary, T]: {walk_state}; LP events: "
                f"{lp_count}; unknown events: {unknown_count}"
            ),
            evidence=(
                f"Boundary transaction `{obs.boundary_tx_hash}` "
                f"(horizon T: {obs.horizon_iso or 'UNKNOWN'})"
            ),
            observed_at=generated_at,
            means=lp_means,
            does_not_establish=(
                "This covers only the window (boundary, T] for the "
                "measured pool; it says nothing about activity after "
                "T or in other pools."
            ),
        ))
    else:
        for fact_id, subject, means in (
            (
                "pool_concentration",
                "Pool concentration (measured pool)",
                "Nothing is established about pool concentration.",
            ),
            (
                "lp_events",
                "LP events in (boundary, T]",
                "Nothing is established about LP events in "
                "(boundary, T].",
            ),
        ):
            facts.append(_risk_fact(
                fact_id=fact_id,
                subject=subject,
                classification="UNKNOWN",
                value="UNKNOWN — no pool was measured in this check.",
                evidence="None — no liquidity measurement ran.",
                observed_at=generated_at,
                means=means,
                does_not_establish=(
                    "No measurement ran, so nothing is established "
                    "either way."
                ),
            ))

    # 7. Liquidity lock status — OBSERVED from the lock check
    # when it determined at least one pool (locked / unlocked
    # per pool, each named with its reason; the unresolved
    # pools of a mixed record are named with their reasons
    # too); UNKNOWN with the reason otherwise. Locked means
    # the LP mint supply is 0 with a reconciled empty holder
    # walk; unlocked means LP tokens are held by wallets that
    # can burn them to withdraw liquidity. Never guessed: a
    # pool the check could not determine is unresolved, and a
    # check that did not run leaves the fact UNKNOWN with the
    # current wording. The locker-registry limitation is
    # stated wherever a determined fact is shown.
    lock = liquidity_lock
    lock_pools = (
        lock.get("pools") if isinstance(lock, dict) else None
    ) or []
    lock_determined = [
        p for p in lock_pools
        if p.get("status") in ("locked", "unlocked")
    ]
    if lock_determined:
        value_parts = []
        for pool in lock_pools:
            pool_status = pool.get("status")
            word = (
                "Locked" if pool_status == "locked"
                else "Unlocked" if pool_status == "unlocked"
                else "Unresolved"
            )
            pool_reason = pool.get("reason") or "no reason recorded"
            value_parts.append(
                f"{word} — pool `{pool.get('pool')}` "
                f"({pool.get('dex') or 'unknown program'}): "
                f"{pool_reason}"
            )
        evidence_parts: list[str] = []
        for pool in lock_pools:
            for ref in pool.get("evidence") or []:
                if ref not in evidence_parts:
                    evidence_parts.append(ref)
        lock_observed = lock.get("observed_at_utc") or generated_at
        means_parts = []
        if any(p.get("status") == "locked" for p in lock_pools):
            means_parts.append(
                "Where locked, no holder can remove the liquidity: "
                "every LP token has been burned."
            )
        if any(p.get("status") == "unlocked" for p in lock_pools):
            means_parts.append(
                "Where unlocked, the LP tokens are in circulation: "
                "the holders named can burn LP tokens to withdraw "
                "liquidity."
            )
        if any(p.get("status") == "unresolved" for p in lock_pools):
            means_parts.append(
                "For the unresolved pool(s), nothing is established "
                "about lock status."
            )
        facts.append(_risk_fact(
            fact_id="liquidity_lock",
            subject="Liquidity lock status",
            classification="OBSERVED",
            value="; ".join(value_parts),
            evidence=(
                "; ".join(evidence_parts)
                + f" (observed {lock_observed})"
                if evidence_parts
                else "Liquidity-lock check for this mint "
                     f"(observed {lock_observed})"
            ),
            observed_at=generated_at,
            means=" ".join(means_parts),
            does_not_establish=(
                "No recognized locker-program registry is consulted "
                "in this check: an LP holder that is a locker "
                "program is reported as a holder, not as a lock. "
                "This covers only the pools in the check (Raydium "
                "AMM V4 + PumpSwap on the owner-scan path); a pool "
                "on any other program, or missing from the list, "
                "is not determined by this check. A locked LP mint "
                "does not establish the token is safe — it "
                "establishes only that liquidity cannot be removed "
                "by burning LP tokens. Lock status is a snapshot "
                "at the observation time."
            ),
        ))
    else:
        if isinstance(lock, dict):
            lock_reason = (
                lock.get("error")
                or "the liquidity-lock lookup did not complete "
                     f"({lock.get('status')})"
            )
            per_pool = "; ".join(
                f"pool `{p.get('pool')}`: "
                f"{p.get('reason') or 'no reason recorded'}"
                for p in lock_pools
                if p.get("status") == "unresolved"
                and p.get("reason")
            )
            lock_evidence = (
                "Liquidity-lock check for this mint — the lookup "
                f"did not complete ({lock_reason})."
            )
            if per_pool:
                lock_evidence += f" Per pool: {per_pool}."
            facts.append(_risk_fact(
                fact_id="liquidity_lock",
                subject="Liquidity lock status",
                classification="UNKNOWN",
                value=f"UNKNOWN — {lock_reason}.",
                evidence=lock_evidence,
                observed_at=generated_at,
                means=(
                    "Nothing is established about whether the "
                    "measured pool's LP tokens are burned or locked."
                ),
                does_not_establish=(
                    "Absence of a lock fact is not evidence of a "
                    "lock, and not evidence that no lock exists. "
                    "Lock status needs a separate investigation "
                    "per program."
                ),
            ))
        else:
            facts.append(_risk_fact(
                fact_id="liquidity_lock",
                subject="Liquidity lock status",
                classification="UNKNOWN",
                value="UNKNOWN",
                evidence=(
                    "None — no liquidity-lock check runs in this check."
                ),
                observed_at=generated_at,
                means=(
                    "Nothing is established about whether the "
                    "measured pool's LP tokens are burned or locked."
                ),
                does_not_establish=(
                    "Absence of a lock fact is not evidence of a "
                    "lock, and not evidence that no lock exists. "
                    "Lock status needs a separate investigation "
                    "per program."
                ),
            ))

    # 8. Deployer share — UNKNOWN, always. One wallet's holding
    # is not a share of everything the deployer controls, even
    # once the creator wallet is identified: the creator could
    # hold this token in other wallets, and no multi-wallet
    # attribution source is wired into this check. The reason
    # follows whether the creator is identified — the old
    # wording ("wallet not identified") stands only while it
    # is not.
    creator_complete = (
        isinstance(creator, dict) and creator.get("status") == "complete"
    )
    if creator_complete:
        facts.append(_risk_fact(
            fact_id="deployer_share",
            subject="Deployer share",
            classification="UNKNOWN",
            value="UNKNOWN",
            evidence=(
                "Creator wallet identified (see the deployer / "
                "creator fact below); no multi-wallet attribution "
                "source is wired into this check."
            ),
            observed_at=generated_at,
            means=(
                "Nothing is established about the deployer's total "
                "share of supply."
            ),
            does_not_establish=(
                "The identified creator wallet's holding is one "
                "wallet's balance (see the creator holding fact "
                "below), not the deployer's total share — the "
                "creator could hold this token in other wallets, "
                "and no method in this check can rule that out."
            ),
        ))
    else:
        facts.append(_risk_fact(
            fact_id="deployer_share",
            subject="Deployer share",
            classification="UNKNOWN",
            value="UNKNOWN",
            evidence=(
                "None — no deployer-share source is wired into this check."
            ),
            observed_at=generated_at,
            means=(
                "Nothing is established about the deployer's share "
                "of supply."
            ),
            does_not_establish=(
                "The deployer wallet has not been identified in this "
                "check, so no share can be computed; this section does "
                "not guess one."
            ),
        ))

    # 9. Deployer / creator — VERIFIED when the creation
    # transaction names one wallet three ways (fee payer and
    # signer, named `creator` argument, first purchase in the
    # same transaction); UNKNOWN with the reason otherwise.
    # Never a guessed wallet, never a silent omission.
    creator_status = (
        creator.get("status") if isinstance(creator, dict) else None
    )
    decimals = solana_mint.get("decimals") if mint_ok else None
    symbol = (
        resolution.symbol
        or (creator.get("token_symbol") if isinstance(creator, dict) else None)
        or "token units"
    )
    if creator_complete:
        first_ui = _fmt_token_amount(
            creator.get("first_purchase_amount_raw"), decimals
        )
        first_text = (
            f" ({first_ui} {symbol} into "
            f"`{creator.get('first_purchase_token_account')}`)"
            if first_ui is not None
            and creator.get("first_purchase_token_account")
            else ""
        )
        facts.append(_risk_fact(
            fact_id="deployer_creator",
            subject="Deployer / creator",
            classification="VERIFIED",
            value="identified",
            address=creator.get("creator"),
            evidence=(
                f"Creation transaction "
                f"`{creator.get('creation_signature')}` (slot "
                f"{creator.get('creation_slot') or 'UNKNOWN'}, block "
                f"time "
                f"{creator.get('creation_block_time') or 'UNKNOWN'}): "
                "pump.fun `create` instruction naming "
                f"`{creator.get('token_name')}` / "
                f"`{creator.get('token_symbol')}`; the creator wallet "
                "is the fee payer and signer, the named `creator` "
                "argument of the `create` instruction, and the first "
                f"purchase in the same transaction{first_text}."
            ),
            observed_at=generated_at,
            means=(
                "The wallet that launched this token is identified: "
                "it paid for and signed the creation transaction, "
                "is named as the creator in the launch instruction, "
                "and made the first purchase in the same transaction."
            ),
            does_not_establish=(
                "This does not establish that this wallet controls "
                "no other holdings, or that the token is original. "
                "The pool that trades this token was created by a "
                "separate migration step; this fact identifies the "
                "token's creator, not the pool's recorded creator, "
                "whose identity and role are not established by "
                "this check."
            ),
        ))
    else:
        if creator_status == "incomplete":
            creator_value = (
                "UNKNOWN — the creation-signature walk is incomplete "
                f"({creator.get('pages_walked', 0)} page(s) walked, "
                f"{creator.get('signatures_walked', 0)} signatures; "
                "resume in a later investigation)."
            )
            creator_evidence = (
                "Solana RPC `getSignaturesForAddress` walk over this "
                "mint, newest-first; incomplete at the per-run page "
                "budget."
            )
            creator_means = (
                "Nothing is established about the token's creator "
                "yet — the walk has not reached the mint's earliest "
                "signature."
            )
            creator_not_established = (
                "An incomplete walk is not evidence that no creator "
                "exists; it only means the earliest signature has "
                "not been reached yet."
            )
        elif creator_status == "unsupported":
            creator_value = (
                "UNKNOWN — the earliest transaction is not a pump.fun "
                "launch, so no creator argument is available."
            )
            creator_evidence = (
                "Creation transaction "
                f"`{creator.get('creation_signature')}` (slot "
                f"{creator.get('creation_slot') or 'UNKNOWN'}, block "
                f"time "
                f"{creator.get('creation_block_time') or 'UNKNOWN'}): "
                "no pump.fun `create` instruction."
                if creator.get("creation_signature")
                else "Solana RPC `getSignaturesForAddress` walk over "
                     "this mint; the lookup did not complete."
            )
            creator_means = (
                "Nothing is established about the token's creator — "
                "this launch method carries no creator argument to "
                "read."
            )
            creator_not_established = (
                "A launch without a creator argument is not evidence "
                "that no creator exists; it only means this method "
                "cannot identify one."
            )
        elif creator_status in ("failed", "unconfirmed"):
            creator_value = f"UNKNOWN — {creator.get('error') or 'the creator lookup did not complete'}."
            creator_evidence = (
                "Creation transaction "
                f"`{creator.get('creation_signature')}` (slot "
                f"{creator.get('creation_slot') or 'UNKNOWN'}, block "
                f"time "
                f"{creator.get('creation_block_time') or 'UNKNOWN'})"
                if creator.get("creation_signature")
                else "Solana RPC `getSignaturesForAddress` walk over "
                     "this mint; the lookup did not complete."
            )
            creator_means = (
                "Nothing is established about the token's creator."
            )
            creator_not_established = (
                "A lookup that did not complete is not evidence "
                "that no creator exists."
            )
        else:
            creator_value = (
                "UNKNOWN — no creator lookup ran in this check."
            )
            creator_evidence = (
                "None — no creator lookup ran in this check."
            )
            creator_means = (
                "Nothing is established about the token's creator."
            )
            creator_not_established = (
                "A lookup that did not run is not evidence that no "
                "creator exists."
            )
        facts.append(_risk_fact(
            fact_id="deployer_creator",
            subject="Deployer / creator",
            classification="UNKNOWN",
            value=creator_value,
            evidence=creator_evidence,
            observed_at=generated_at,
            means=creator_means,
            does_not_establish=creator_not_established,
        ))

    # 10. Creator current holding — OBSERVED when the creator
    # wallet is identified and its holding could be read: matched
    # against the largest-accounts read first (the creator's
    # token account from the creation transaction), else a single
    # token-accounts read for the creator wallet. One wallet's
    # holding only — never the deployer share.
    holding = (
        creator.get("holding")
        if creator_complete and isinstance(creator, dict) else None
    )
    holding_error = (
        creator.get("holding_error")
        if isinstance(creator, dict) else None
    )
    if holding is not None and isinstance(holding, dict):
        balance_raw = holding.get("balance_raw")
        balance_ui = _fmt_token_amount(balance_raw, decimals)
        # Without decimals the UI amount cannot be computed; the
        # raw units are still an exact figure, never a guess.
        balance_text = (
            f"{balance_ui} {symbol}"
            if balance_ui is not None
            else (
                f"{balance_raw:,} raw units"
                if isinstance(balance_raw, int) else "UNKNOWN"
            )
        )
        supply = solana_mint.get("supply") if mint_ok else None
        share = _share_of_supply_pct(balance_raw, supply)
        token_account = holding.get("token_account")
        if holding.get("source") == "largest_accounts":
            rank = None
            if largest is not None and not largest.get("error"):
                for index, account in enumerate(
                    largest["accounts"], 1
                ):
                    if account["address"] == token_account:
                        rank = index
                        break
            if rank is not None:
                holding_value = (
                    f"{balance_text} in the creator's token "
                    f"account, "
                    + (
                        f"{share:.2f}% of supply, #{rank} largest "
                        "account"
                        if share is not None
                        else f"#{rank} largest account; supply "
                             "unknown, so the share of supply is not "
                             "shown"
                    )
                )
            else:
                holding_value = (
                    f"{balance_text} in the creator's token "
                    "account"
                    + (
                        f", {share:.2f}% of supply"
                        if share is not None
                        else "; supply unknown, so the share of "
                             "supply is not shown"
                    )
                )
            holding_evidence = (
                "Solana RPC `getTokenLargestAccounts` for this mint"
            )
            holding_not_established = (
                "This is the balance of the creator's token account "
                "from the creation transaction. The creator could "
                "hold this token in other accounts or wallets, so "
                "this is not the creator's total holding and not "
                "the deployer share."
            )
        else:
            holding_value = (
                f"{balance_text} across the creator's token "
                "accounts"
                + (
                    f", {share:.2f}% of supply; outside the top 20 "
                    "largest accounts"
                    if share is not None
                    else "; outside the top 20 largest accounts; "
                         "supply unknown, so the share of supply is "
                         "not shown"
                )
            )
            holding_evidence = (
                "Solana RPC `getTokenAccountsByOwner` for the "
                "creator wallet, filtered to this mint"
            )
            holding_not_established = (
                "This is the sum across the creator's token accounts "
                "for this mint — one wallet's holding only, not the "
                "deployer's total share of supply. The creator could "
                "hold this token in other wallets."
            )
        first_raw = creator.get("first_purchase_amount_raw")
        first_ui = _fmt_token_amount(first_raw, decimals)
        if balance_raw == 0:
            holding_means = (
                f"The creator holds no {symbol} in this wallet."
                + (
                    f" The balance is zero, below the first purchase "
                    f"of {first_ui} {symbol} in the creation "
                    "transaction."
                    if first_ui is not None else ""
                )
            )
        elif share is not None:
            holding_means = (
                f"The creator holds {share:.2f}% of the supply in "
                "this wallet."
                + (
                    f" That is {'at or above' if balance_raw >= first_raw else 'below'} "
                    f"the first purchase of {first_ui} {symbol} in "
                    "the creation transaction."
                    if first_ui is not None
                    and isinstance(first_raw, int) else ""
                )
            )
        else:
            holding_means = (
                f"The creator holds {balance_text} in this "
                "wallet."
            )
        facts.append(_risk_fact(
            fact_id="creator_holding",
            subject="Creator current holding",
            classification="OBSERVED",
            value=holding_value,
            address=creator.get("creator"),
            evidence=holding_evidence,
            observed_at=generated_at,
            means=holding_means,
            does_not_establish=holding_not_established,
        ))
    else:
        if not creator_complete:
            holding_value = (
                "UNKNOWN — the creator wallet is not identified, so "
                "no holding can be matched."
            )
            holding_evidence = (
                "None — the creator wallet is not identified in this "
                "check."
            )
            holding_not_established = (
                "Without an identified creator wallet, no holding "
                "can be matched to it."
            )
        else:
            holding_value = (
                f"UNKNOWN — {holding_error or 'the creator holding could not be read'}."
            )
            holding_evidence = (
                "Solana RPC `getTokenLargestAccounts` for this mint; "
                "Solana RPC `getTokenAccountsByOwner` for the creator "
                "wallet, filtered to this mint."
            )
            holding_not_established = (
                "A holding that could not be read is not evidence "
                "that the creator holds nothing."
            )
        facts.append(_risk_fact(
            fact_id="creator_holding",
            subject="Creator current holding",
            classification="UNKNOWN",
            value=holding_value,
            evidence=holding_evidence,
            observed_at=generated_at,
            means=(
                "Nothing is established about the creator's current "
                "holding."
            ),
            does_not_establish=holding_not_established,
        ))

    # 11. Holder count — OBSERVED when a completed census
    # exists (the distinct-owner non-zero count, supply
    # cross-checked when supply is known); UNKNOWN with the
    # reason otherwise. A census is a snapshot at its
    # observation time, never a historical count — the caveat
    # says so wherever the count is shown.
    if census_complete:
        holder_count = holder_census["holder_count"]
        pages = holder_census.get("pages_walked") or 0
        non_zero_sum = holder_census.get("non_zero_supply_sum_raw") or 0
        if holder_census.get("supply_match") is True:
            cross_check = (
                f"; non-zero balances sum to {non_zero_sum:,} raw "
                "units (supply cross-check passed)"
            )
        elif holder_census.get("supply_match") is None:
            cross_check = (
                "; non-zero balances sum to "
                f"{non_zero_sum:,} raw units (supply was unknown, so "
                "no supply cross-check ran)"
            )
        else:
            cross_check = (
                "; non-zero balances sum to "
                f"{non_zero_sum:,} raw units"
            )
        facts.append(_risk_fact(
            fact_id="holder_count",
            subject="Holder count",
            classification="OBSERVED",
            value=(
                f"{holder_count:,} holders (distinct owners with a "
                "non-zero balance)"
            ),
            evidence=(
                "Helius DAS getTokenAccounts for this mint, "
                f"{pages} page(s) walked"
                f"{cross_check} (observed "
                f"{holder_census.get('observed_at_utc')})"
            ),
            observed_at=generated_at,
            means=(
                f"There are {holder_count:,} distinct wallets "
                "holding this token, counted once each however many "
                "accounts they hold, as of the observation time. "
                "This is a current snapshot."
            ),
            does_not_establish=HOLDER_CENSUS_CAVEAT,
        ))
    else:
        if isinstance(holder_census, dict):
            holder_reason = (
                holder_census.get("error")
                or f"the holder-census lookup did not complete "
                     f"({holder_census.get('status')})"
            )
            holder_evidence = (
                "Helius DAS getTokenAccounts for this mint — "
                f"the lookup did not complete ({holder_reason})."
            )
        else:
            holder_reason = "no holder-census lookup ran in this check"
            holder_evidence = (
                "None — no holder-census lookup ran in this check."
            )
        facts.append(_risk_fact(
            fact_id="holder_count",
            subject="Holder count",
            classification="UNKNOWN",
            value=f"UNKNOWN — {holder_reason}.",
            evidence=holder_evidence,
            observed_at=generated_at,
            means=(
                "Nothing is established about how many holders exist "
                "in total."
            ),
            does_not_establish=(
                "The largest-accounts read lists the largest "
                "accounts, not how many holders exist; "
                f"{holder_reason}."
            ),
        ))

    # 11a. Pool-list completeness (owner scan) — OBSERVED when a
    # completed scan exists: the on-chain owner scan found every
    # in-scope pool whose vaults exist, and each is marked in
    # provider lists or on-chain-only. UNKNOWN with the reason
    # otherwise. The scan covers Raydium AMM V4 + PumpSwap only,
    # and pools whose vaults were closed are invisible to it —
    # both limits are stated in the does-not-establish line, and
    # an on-chain-only pool carries NO boundary-liquidity verdict
    # (UNAVAILABLE, not a number): it has no boundary trade.
    scan_complete = (
        isinstance(owner_scan, dict)
        and owner_scan.get("status") == "complete"
    )
    if scan_complete:
        pool_count = owner_scan.get("pool_count") or 0
        on_chain_only = owner_scan.get("on_chain_only_count") or 0
        complete_word = (
            "complete" if owner_scan.get("provider_lists_complete")
            else "incomplete"
        )
        facts.append(_risk_fact(
            fact_id="pool_list_completeness",
            subject="Pool-list completeness (on-chain scan)",
            classification="OBSERVED",
            value=(
                f"{pool_count} in-scope pool(s) found on-chain; "
                f"{on_chain_only} on-chain-only; provider lists "
                f"{complete_word}"
            ),
            evidence=(
                "Solana RPC `getMultipleAccounts` over "
                f"{owner_scan.get('owners_scanned') or 0:,} census "
                "owners "
                f"({owner_scan.get('batches') or 0} batches), "
                "owner program checked before parsing, base mint "
                "and SOL quote verified per pool (observed "
                f"{owner_scan.get('observed_at_utc')}; census "
                "snapshot "
                f"{owner_scan.get('census_observed_at_utc')})"
            ),
            observed_at=generated_at,
            means=(
                f"The on-chain scan found {pool_count} in-scope "
                f"pool(s) for this token, of which {on_chain_only} "
                f"{'is' if on_chain_only == 1 else 'are'} in no "
                f"provider list; the provider lists are "
                f"{complete_word} for this token's in-scope pools."
            ),
            does_not_establish=(
                "This scan covers Raydium AMM V4 and PumpSwap "
                "pools only — a pool on any other program is not "
                "found by it, so absence from the list is not "
                "proof no other pools exist. Pools whose vaults "
                "were closed leave no trace in the census and are "
                "invisible to this scan. An on-chain-only pool "
                "carries no boundary-liquidity verdict "
                "(UNAVAILABLE, not a number): it has no boundary "
                "trade."
            ),
        ))
    else:
        if isinstance(owner_scan, dict):
            scan_reason = (
                owner_scan.get("error")
                or f"the owner scan did not complete "
                     f"({owner_scan.get('status')})"
            )
            scan_evidence = (
                "Solana RPC `getMultipleAccounts` over the census "
                f"owners — the scan did not complete ({scan_reason})."
            )
        else:
            scan_reason = "no owner scan ran in this check"
            scan_evidence = (
                "None — no owner scan ran in this check."
            )
        facts.append(_risk_fact(
            fact_id="pool_list_completeness",
            subject="Pool-list completeness (on-chain scan)",
            classification="UNKNOWN",
            value=f"UNKNOWN — {scan_reason}.",
            evidence=scan_evidence,
            observed_at=generated_at,
            means=(
                "Nothing is established about whether the provider "
                "pool lists are complete for this token."
            ),
            does_not_establish=(
                "An unrun, incomplete, or failed scan is not "
                "evidence that the provider lists are complete, "
                "and not evidence that they are incomplete; "
                f"{scan_reason}."
            ),
        ))

    # 11b. Transfer trace (observed direct token transfers) —
    # OBSERVED when a trace ran (complete or incomplete): the
    # transfers found in each traced wallet's walked window, with
    # the window stated. An incomplete (BOUNDED) window is still
    # OBSERVED facts about that window — the value says which
    # window, and that earlier history was not walked. UNKNOWN
    # with the reason otherwise. Every shape states plainly that
    # observed transfers are transfers only: they do not
    # establish a relationship, common control, or coordination.
    trace_ran = (
        isinstance(transfer_trace, dict)
        and transfer_trace.get("status") in ("complete", "incomplete")
    )
    if trace_ran:
        trace_parts: list[str] = []
        trace_means_parts: list[str] = []
        window_limits: list[str] = []
        for target in transfer_trace.get("targets") or []:
            wallet = target.get("wallet")
            role = target.get("role") or "traced wallet"
            found = target.get("transfers_found") or 0
            out_raw = sum(
                event.get("amount_raw") or 0
                for event in transfer_trace.get("transfers") or []
                if (event.get("traced") or {}).get(wallet) == "out"
            )
            in_raw = sum(
                event.get("amount_raw") or 0
                for event in transfer_trace.get("transfers") or []
                if (event.get("traced") or {}).get(wallet) == "in"
            )
            out_text = (
                _fmt_token_amount(out_raw, decimals)
                if decimals is not None else f"{out_raw:,} raw units"
            )
            in_text = (
                _fmt_token_amount(in_raw, decimals)
                if decimals is not None else f"{in_raw:,} raw units"
            )
            newest = target.get("window_newest") or "UNKNOWN"
            oldest = target.get("window_oldest") or "UNKNOWN"
            if target.get("window_complete"):
                window_text = (
                    f"full history walked ({oldest} → {newest})"
                )
            else:
                window_text = (
                    f"BOUNDED window ({oldest} → {newest}): the "
                    "walk hit the per-run signature budget, so "
                    "earlier history was not walked"
                )
                window_limits.append(
                    f"the {role} wallet's window is BOUNDED "
                    f"({oldest} → {newest}): transfers before "
                    f"{oldest} are not established"
                )
            trace_parts.append(
                f"{role} wallet `{wallet}`: {found} transfer(s) "
                f"observed ({out_text} {symbol} out, {in_text} "
                f"{symbol} in); {window_text}"
            )
            trace_means_parts.append(
                f"the {role} wallet made {found} observed "
                f"transfer(s) in its walked window"
            )
        facts.append(_risk_fact(
            fact_id="transfer_trace",
            subject="Observed token transfers (transfer trace)",
            classification="OBSERVED",
            value=(
                f"{transfer_trace.get('transfer_count') or 0} direct "
                f"transfer(s) observed for "
                f"{transfer_trace.get('wallets_traced') or 0} traced "
                "wallet(s): " + "; ".join(trace_parts)
                if trace_parts
                else (
                    f"{transfer_trace.get('transfer_count') or 0} "
                    "direct transfer(s) observed"
                )
            ),
            evidence=(
                "Solana RPC `getSignaturesForAddress` + "
                "`getTransaction` per traced wallet; SPL "
                "`transfer` / `transferChecked` / "
                "`transferCheckedWithFee` decoded, filtered to "
                "this mint"
                + (
                    "; creation transaction "
                    f"`{transfer_trace.get('creation_signature')}`"
                    if transfer_trace.get("creation_signature")
                    else ""
                )
                + " (observed "
                f"{transfer_trace.get('observed_at_utc')})"
            ),
            observed_at=generated_at,
            means=(
                "The traced wallets' direct transfers of this "
                "token were observed in their walked windows: "
                + "; ".join(trace_means_parts)
                + ". Each transfer names its from/to token "
                "accounts, value, and timestamp in §5."
                if trace_means_parts
                else (
                    "The traced wallets' direct transfers of this "
                    "token were observed in their walked windows."
                )
            ),
            does_not_establish=(
                "Observed transfers are transfers only: they do "
                "not establish a relationship, common control, or "
                "coordination between the wallets involved — two "
                "wallets in one transaction, or a transfer between "
                "them, establishes interaction, nothing more. "
                + (
                    "; ".join(window_limits) + ". "
                    if window_limits else ""
                )
                + "A counterparty is named as a wallet only when "
                "its token-account owner is established; "
                "otherwise the token-account address is reported "
                "and its owner is stated as not established."
            ),
        ))
    else:
        if isinstance(transfer_trace, dict):
            trace_reason = (
                transfer_trace.get("error")
                or f"the transfer trace did not complete "
                     f"({transfer_trace.get('status')})"
            )
            trace_evidence = (
                "Solana RPC `getSignaturesForAddress` + "
                "`getTransaction` — the trace did not complete "
                f"({trace_reason})."
            )
        else:
            trace_reason = "no transfer-trace lookup ran in this check"
            trace_evidence = (
                "None — no transfer-trace lookup ran in this check."
            )
        facts.append(_risk_fact(
            fact_id="transfer_trace",
            subject="Observed token transfers (transfer trace)",
            classification="UNKNOWN",
            value=f"UNKNOWN — {trace_reason}.",
            evidence=trace_evidence,
            observed_at=generated_at,
            means=(
                "Nothing is established about the traced wallets' "
                "direct transfers of this token."
            ),
            does_not_establish=(
                "An unrun, incomplete, or failed trace is not "
                "evidence that no transfers happened; "
                f"{trace_reason}."
            ),
        ))

    # 12. Copycat / originality — OBSERVED ordering when a complete
    # same-symbol search ran, else UNKNOWN. A clean authority audit
    # does not distinguish originals from copycats; the identity
    # section already states what can and cannot be established
    # (§6). "Earliest pool created among found" is the strongest
    # observable proxy — it refutes the same-symbol-copycat
    # hypothesis within the searched set only — and it is never
    # upgraded to VERIFIED original: the search is
    # provider-bounded, and different-symbol copying is out of
    # scope. The absolute "original vs copycat" phrasing keeps a
    # residual UNKNOWN in the means line.
    _ordering_complete = (
        isinstance(originality, dict)
        and originality.get("status") == "complete"
        and originality.get("complete") is True
    )
    _ordering_earliest = (
        _ordering_complete
        and originality.get("is_earliest") is True
    )
    _ordering_earlier = (
        _ordering_complete
        and originality.get("is_earliest") is False
        and isinstance(originality.get("earlier_mint"), str)
        and originality.get("earlier_mint")
    )
    _own_candidate = None
    if isinstance(originality, dict):
        for _candidate in originality.get("candidate_mints") or []:
            if isinstance(_candidate, dict) \
                    and _candidate.get("mint") == mint:
                _own_candidate = _candidate
                break
    _ordering_evidence = (
        f"CoinGecko onchain search for "
        f"'{originality.get('query')}' on "
        f"{originality.get('network') or 'solana'} "
        f"({originality.get('pages_fetched', 0)} page(s), search "
        f"{'complete' if originality.get('complete') else 'incomplete'}; "
        f"{originality.get('candidate_count', 0)} same-name/same-symbol "
        f"mint(s) found)"
        if isinstance(originality, dict)
        else (
            "Identity finding in §6 (confidence capped at MEDIUM: "
            "the pools have no creation signature of their own)."
            if resolution.confidence is Confidence.MEDIUM
            else "Identity finding in §6 (no same-symbol search ran "
                 "in this check)."
        )
    )
    if _ordering_earliest and _own_candidate is not None:
        facts.append(_risk_fact(
            fact_id="originality",
            subject="Originality (original token or copycat)",
            classification="OBSERVED",
            value=(
                f"Earliest pool created among "
                f"{originality.get('candidate_count')} same-name/"
                f"same-symbol mints found"
            ),
            evidence=(
                f"{_ordering_evidence}; this mint's earliest pool "
                f"was created "
                f"{_own_candidate.get('earliest_pool_created_at')}."
            ),
            observed_at=generated_at,
            means=(
                "No earlier same-name/same-symbol mint was found in "
                "the searched set, so the same-symbol-copycat "
                "hypothesis is not supported within that set. The "
                "absolute original-vs-copycat question stays open "
                "(see what this does not establish)."
            ),
            does_not_establish=(
                "This does not establish the token is the original "
                "in any absolute sense: the search is "
                "provider-bounded (an earlier same-symbol mint "
                "outside CoinGecko's index is not ruled out), and "
                "copying of a different-symbol original is out of "
                "scope. A clean authority audit does not distinguish "
                "originals from copycats; no absolute originality "
                "claim is made."
            ),
        ))
    elif _ordering_earlier:
        facts.append(_risk_fact(
            fact_id="originality",
            subject="Originality (original token or copycat)",
            classification="OBSERVED",
            value=(
                "an earlier same-symbol mint exists: "
                f"{originality.get('earlier_mint')}, earliest pool "
                f"created {originality.get('earlier_mint_created_at')}"
            ),
            evidence=_ordering_evidence,
            observed_at=generated_at,
            means=(
                "An earlier same-name/same-symbol mint exists in the "
                "searched set, so this mint is not the one whose "
                "pool was created earliest."
            ),
            does_not_establish=(
                "This does not establish this mint is a copycat: an "
                "earlier same-symbol mint may be unrelated, and the "
                "search is provider-bounded. No absolute originality "
                "claim is made either way."
            ),
        ))
    else:
        _originality_reason = (
            originality.get("error")
            if isinstance(originality, dict) and originality.get("error")
            else None
        )
        facts.append(_risk_fact(
            fact_id="originality",
            subject="Originality (original token or copycat)",
            classification="UNKNOWN",
            value="UNKNOWN",
            evidence=(
                _ordering_evidence
                if _originality_reason is None
                else f"{_ordering_evidence} ({_originality_reason})"
            ),
            observed_at=generated_at,
            means=(
                "The facts in this section do not establish whether this "
                "mint is the original token or a copycat."
            ),
            does_not_establish=(
                "A clean authority audit does not distinguish originals "
                "from copycats; no originality claim is made."
            ),
        ))
    return facts


def _launchpad_hint_prose(hint) -> str:
    """Render a CoinGecko launchpad_details hint as prose, not a dict."""
    if not hint:
        return "no launchpad hint returned."
    if not isinstance(hint, dict):
        return str(hint)
    bits: list[str] = []
    completed = hint.get("completed")
    if completed is True:
        when = hint.get("completed_at")
        bits.append(
            "reports graduation completed"
            + (f" at {when}" if when else "")
        )
    elif completed is False:
        bits.append("reports graduation not completed")
    dest = hint.get("migrated_destination_pool_address")
    if dest:
        bits.append(f"migrated destination pool `{dest}`")
    else:
        bits.append("no migrated destination pool")
    if not bits:
        return "no launchpad detail returned."
    return "; ".join(bits) + "."


def _one_line_abstract(
    resolution: TokenResolution,
    market_summaries: list[MarketSummary],
    observations: list[LiquidityObservation],
    verdict: str,
    *,
    degraded_mode: bool = False,
    solana_pool_facts: list[dict] | None = None,
) -> str:
    """One-line abstract under the verdict, composed from the report's own data."""
    if degraded_mode:
        pool_bits = (
            f"{len(resolution.pools)} pool(s) discovered via Solana RPC"
        )
        vaults = [
            p for p in (solana_pool_facts or [])
            if p.get("vault_balances_verified")
        ]
        if vaults:
            pool_bits += f", current vault balances read for {len(vaults)}"
    else:
        pool_bits = f"{len(resolution.pools)} pool(s) discovered"
    measured = [o for o in observations if o.error is None]
    if observations:
        pool_bits += f", {len(measured)} measured"
        exact = [o for o in measured if o.classification == "EXACT"]
        if exact:
            fig = _fmt_usd(exact[0].boundary_liquidity_usd)
            pool_bits += (
                f" (boundary liquidity {fig}, EXACT)"
                if fig
                else " (boundary liquidity EXACT)"
            )
    if market_summaries:
        summary = market_summaries[0]
        if summary.trade_count is None:
            market_bits = "market volume UNKNOWN"
        else:
            volume = _fmt_usd(summary.volume_usd)
            completeness = (
                "PARTIAL lower bound"
                if not summary.volume_complete
                else "complete"
            )
            market_bits = (
                f"market volume {volume}, {completeness} "
                f"({summary.trade_count} trades)"
            )
    elif degraded_mode:
        market_bits = "CoinGecko market data unavailable (degraded mode)"
    else:
        market_bits = "no market summary"
    confidence = (
        resolution.confidence.value if resolution.confidence else "UNKNOWN"
    )
    tail = (
        "no risk conclusion drawn"
        if verdict != INSUFFICIENT_EVIDENCE
        else f"verdict: {INSUFFICIENT_EVIDENCE}"
    )
    return f"In one line: {pool_bits}; {market_bits}; identity {confidence}; {tail}."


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
    # Vault-walk row count (validator-584-fact, 2026-12-09): how many
    # vault rows the intervening walk examined. The count was stated
    # only in the limitation prose ("584 rows examined"), so no stored
    # fact existed and a correct restatement fell back. It is carried
    # here now (None when no walk ran, e.g. a failed measurement, or
    # on a record predating this field) so future records expose it
    # as a numeric fact the validator can match.
    walk_rows_examined: int | None = None
    error: str | None = None
    evidence_refs: list[str] = field(default_factory=list)
    # On-chain locators (BEI-2026-12-04-01): the boundary slot,
    # block time, and vault addresses used to be dropped from the
    # report JSON — they survived only inside the stored raw-tx
    # file in the evidence store, so the UI/AI could not show or
    # link them. They are carried here now (None when the
    # measurement failed or the RPC did not return them).
    boundary_slot: int | None = None
    boundary_block_time: int | None = None
    sol_vault: str | None = None
    token_vault: str | None = None
    # Route 2 narrow: the CURRENT liquidity for this same pool
    # (``{"pool", "classification": "OBSERVED", "sol_ui_amount",
    # "token_ui_amount", "liquidity_usd", ...}`` from
    # ``service._collect_current_liquidity``, or ``{"error": ...}``
    # when the vault-balance read failed, or None when no read
    # ran — e.g. a failed measurement, or a record predating
    # Route 2). A point-in-time OBSERVED read, never EXACT under
    # Route C rules and never a substitute for the boundary figure.
    current_liquidity: dict | None = None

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
            "walk_rows_examined": self.walk_rows_examined,
            "error": self.error,
            "evidence_refs": list(self.evidence_refs),
            "boundary_slot": self.boundary_slot,
            "boundary_block_time": self.boundary_block_time,
            "sol_vault": self.sol_vault,
            "token_vault": self.token_vault,
            "current_liquidity": self.current_liquidity,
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
    *,
    degraded_mode: bool = False,
    coingecko_coverage: dict | None = None,
    solana_mint: dict | None = None,
) -> tuple[str, str]:
    """Decide the report verdict from what the check established."""
    if resolution.confidence is Confidence.UNRESOLVED:
        return INSUFFICIENT_EVIDENCE, (
            "Token identity is UNRESOLVED: the mint could not be "
            "resolved to a single token with attested pools. No "
            "verdict beyond insufficient evidence is possible."
        )
    if degraded_mode:
        # Degraded mode (WS7 gap 46): the investigation ran on
        # Solana evidence only. No market summary and no Route C
        # measurement exist, so no conclusion beyond insufficient
        # evidence is possible — whatever the Solana facts say.
        coverage = coingecko_coverage or {}
        kind = coverage.get("kind") or (
            resolution.pools_error_kind or "unknown"
        )
        status = coverage.get("status") or "unavailable"
        found = len(resolution.pools)
        mint_text = (
            "and the on-chain mint facts"
            if isinstance(solana_mint, dict)
            and not solana_mint.get("error")
            else "but the on-chain mint facts could not be established"
        )
        return INSUFFICIENT_EVIDENCE, (
            f"Degraded investigation: CoinGecko coverage is "
            f"{status} ({kind}), so no market data or liquidity "
            "measurement is available. Solana evidence established "
            f"{found} pool(s) {mint_text}; those "
            "findings stand on their own evidence, but no risk "
            "conclusion is drawn."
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


# ---------------------------------------------------------------------------
# Conclusion block (readability programme — L1 founder D0, 10 Dec
# 2026; R1 founder D1, 10 Dec 2026).
#
# Deterministic, built ONLY from data the engine already computes.
# L1 presented the existing non-conclusion (assessment
# "Inconclusive" in every case — no risk methodology existed yet).
# R1 adds the evidence-governed risk-conclusion model (§7 of the
# amended R1 methodology proposal): the assessment is derived by
# the decision table from the severity of the verified findings,
# the direction subsumes D4's lean (one unified conclusion
# object, no separate "lean" key), the stance follows the §7
# fixed table, and confidence is the minimum of the three §7
# bands, capped at limited by any M3 question. The verdict is
# untouched; the L1 fields (summary, meaning, reasons) keep
# their construction, with the assessment value now from R1.
#
# - assessment is one of the five R1 values (no score, no tier).
# - stance is the §7 fixed-table stance for the assessment and
#   confidence, never stronger than they justify; for
#   Inconclusive it is the L1 string "insufficient information
#   to make a reliable assessment".
# - confidence level is "limited" | "moderate" | "substantial"
#   (minimum of identity / pool-coverage / check-completeness
#   bands, M3-capped); it is confidence in the assessment's
#   evidential basis, not confidence the token is safe/dangerous.
# - reasons are the top 3 gaps by materiality, each with evidence
#   refs that point at the report data they come from.
#
# The same builder serves new reports (build_report stores the
# object in the report JSON) and stored records that predate it
# (conclusion_from_report_data derives it from the stored dict;
# the stored record itself is never rewritten). The two paths share
# one implementation, so they cannot disagree.
# ---------------------------------------------------------------------------

# Venue display names — mirrors web/lib/plainLanguage.ts VENUE_NAMES
# so the backend and the frontend never spell a venue differently.
_CONCLUSION_VENUE_NAMES = {
    "pumpswap": "PumpSwap",
    "raydium": "Raydium",
    "pump.fun": "Pump.fun",
    "pump-fun": "Pump.fun",
    "pump.fun bonding curve": "Pump.fun",
    "meteora-damm-v2": "Meteora",
    "meteora": "Meteora",
    "orca": "Orca",
    "jupiter": "Jupiter",
}


def _conclusion_short_address(address: str | None) -> str:
    """First 8 + last 4 of an address, for reading (HAUVBmNt…x4C8)."""
    if not address:
        return "unknown address"
    text = str(address)
    if len(text) <= 12:
        return text
    return f"{text[:8]}…{text[-4:]}"


def _conclusion_venue(program: str | None) -> str:
    """Display name for a pool program, mirroring venueDisplayName."""
    if not program:
        return "Unknown venue"
    return _CONCLUSION_VENUE_NAMES.get(
        str(program).strip().lower(), str(program)
    )


def _conclusion_parse_iso(value: str | None):
    """Parse an ISO timestamp to an aware UTC datetime, or None."""
    if not value:
        return None
    text = str(value).strip()
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _conclusion_ensure_period(text: str | None) -> str:
    """One sentence, ending with a period (verbatim otherwise)."""
    text = (text or "").strip()
    if not text:
        return ""
    return text if text.endswith(".") else text + "."


def _conclusion_window_label(market: dict | None) -> str:
    """Plain label for a market window: "first 24 hours" when the
    window spans exactly 24h (the report's first-24h window by
    construction), else the window itself, never an assumed label."""
    if not isinstance(market, dict):
        return "measured window"
    start = _conclusion_parse_iso(market.get("from_iso"))
    end = _conclusion_parse_iso(market.get("to_iso"))
    if (
        start is not None
        and end is not None
        # The window start is creation truncated to minutes, so the
        # span can exceed 24h by up to a minute; that is still the
        # first-24h window, never a longer one.
        and abs((end - start) - timedelta(hours=24)) <= timedelta(seconds=60)
    ):
        return "first 24 hours"
    if market.get("from_iso") and market.get("to_iso"):
        return f"window {market.get('from_iso')} → {market.get('to_iso')}"
    return "measured window"


def _conclusion_usable_measurements(
    data: dict,
) -> tuple[list[tuple[dict, dict]], int, int]:
    """Usable boundary-liquidity measurements, mirroring the frontend.

    The same rule as web/lib/plainLanguage.ts measuredPair /
    measuredCount and ReportView's KPI grid: the pool must be a
    measurable candidate in the identity pool list, the observation
    must have no error, a classification other than UNAVAILABLE,
    and a figure. Returns (usable [(observation, pool)], discovered,
    measured) so the conclusion can never disagree with the KPI grid.
    """
    identity = data.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    pools = identity.get("pools") or []
    pools_by_address = {
        p.get("address"): p
        for p in pools
        if isinstance(p, dict) and p.get("address")
    }
    observations = data.get("liquidity_observations") or []
    usable: list[tuple[dict, dict]] = []
    for obs in observations:
        if not isinstance(obs, dict):
            continue
        pool = pools_by_address.get(obs.get("pool"))
        if pool is None or not pool.get("measurable_candidate"):
            continue
        if obs.get("error") is not None:
            continue
        if (
            not obs.get("classification")
            or obs.get("classification") == "UNAVAILABLE"
        ):
            continue
        if obs.get("boundary_liquidity_usd") is None:
            continue
        usable.append((obs, pool))
    discovered = len(pools)
    measured = len({obs.get("pool") for obs, _ in usable})
    return usable, discovered, measured


def _conclusion_market(
    data: dict, usable: list[tuple[dict, dict]]
) -> dict | None:
    """Market summary for the measured pool (else the selected
    measurable candidate), mirroring marketForMeasuredPool."""
    identity = data.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    pools = identity.get("pools") or []
    selected = usable[0][1] if usable else None
    if selected is None:
        for pool in pools:
            if isinstance(pool, dict) and pool.get("measurable_candidate"):
                selected = pool
                break
    if selected is None:
        return None
    for item in data.get("market") or []:
        if (
            isinstance(item, dict)
            and item.get("pool") == selected.get("address")
        ):
            return item
    return None


def _collect_conclusion_gaps(
    data: dict,
    *,
    usable: list[tuple[dict, dict]],
    discovered: int,
    measured: int,
    market: dict | None,
) -> list[dict]:
    """Material gaps, in priority order.

    Each gap is {"title", "detail", "evidence_refs", "unknowns"}:
    the title and detail are the reason as rendered, the evidence
    refs point at the report data the gap comes from, and "unknowns"
    are the short what-could-not-be-established phrases the
    meaning block renders. The conditions mirror §7's specifics so
    the conclusion and the Unknowns section never disagree about
    what is unknown; §7 itself is untouched.
    """
    gaps: list[dict] = []
    verdict = data.get("verdict")
    verdict_reason = (data.get("verdict_reason") or "").strip()
    identity = data.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    confidence = identity.get("confidence")
    symbol = identity.get("symbol")
    degraded = bool(data.get("degraded_mode"))
    coverage = data.get("coingecko_coverage")
    coverage = coverage if isinstance(coverage, dict) else {}

    # 0. Verdict blocker — the verdict already names it; the gap
    # carries the reason verbatim rather than rephrasing it.
    if verdict == INSUFFICIENT_EVIDENCE or not verdict:
        gaps.append({
            "title": "Insufficient evidence",
            "detail": (
                verdict_reason
                or "The report carries no verdict, so no overall "
                "assessment can be drawn from it."
            ),
            "evidence_refs": (
                ["verdict: INSUFFICIENT EVIDENCE"]
                if verdict == INSUFFICIENT_EVIDENCE
                else ["verdict: not recorded"]
            ),
            "unknowns": ["a reliable overall assessment"],
        })
    # 1. Degraded mode — CoinGecko unavailable, Solana only.
    if degraded:
        kind = coverage.get("kind") or "unknown"
        reason = coverage.get("reason") or (
            "no CoinGecko data was available."
        )
        gaps.append({
            "title": "CoinGecko data unavailable",
            "detail": (
                f"CoinGecko data was unavailable in this check "
                f"({kind}): {reason} Identity and pools were "
                "established from independent Solana evidence "
                "instead; no market intelligence is claimed."
            ),
            "evidence_refs": [
                "degraded_mode: true",
                f"coingecko_coverage.kind: {kind}",
            ],
            "unknowns": ["CoinGecko market data for this check"],
        })
    # 2. Unmeasured pools — the coverage gap.
    unmeasured = discovered - measured
    if discovered > 0 and unmeasured > 0:
        plural = "s" if discovered != 1 else ""
        if measured == 0:
            detail = (
                f"None of the {discovered} pool{plural} discovered "
                "for this token was measured, so there is no "
                "liquidity figure for this token."
            )
        else:
            detail = (
                f"Only {measured} of the {discovered} pools "
                "discovered for this token "
                f"{'was' if measured == 1 else 'were'} measured, "
                "so the liquidity figure covers "
                f"{'one pool' if measured == 1 else f'{measured} pools'}, "
                "not the token's total liquidity."
            )
        gaps.append({
            "title": (
                f"{unmeasured} of {discovered} discovered "
                f"pool{plural} unmeasured"
            ),
            "detail": detail,
            "evidence_refs": [
                f"identity.pools: {discovered} discovered",
                f"liquidity_observations: {measured} measured",
            ],
            "unknowns": (
                [f"liquidity in the other {unmeasured} discovered "
                 f"pool{'s' if unmeasured != 1 else ''}"]
                if measured > 0
                else ["liquidity in any discovered pool"]
            ),
        })
    # 3. Partial volume — a lower bound, not a total.
    if (
        isinstance(market, dict)
        and not market.get("volume_complete")
        and market.get("trade_count") is not None
    ):
        window = _conclusion_window_label(market)
        window_word = (
            "first-24h" if window == "first 24 hours" else "trading"
        )
        trades = market.get("trade_count")
        pages = market.get("pages_fetched")
        pages_clause = (
            f" over {pages} pages" if isinstance(pages, int) else ""
        )
        figure = _fmt_usd(market.get("volume_usd"))
        if figure is not None:
            detail = (
                f"The {window_word} volume of {figure} covers "
                f"{trades} trades{pages_clause} and stopped at a "
                "page limit, so the true total is unknown and higher."
            )
        else:
            detail = (
                f"The {window_word} trading count covers {trades} "
                f"trades{pages_clause} and stopped at a page limit, "
                "so the true volume total is unknown."
            )
        gaps.append({
            "title": f"{window_word.capitalize()} volume is a partial lower bound",
            "detail": detail,
            "evidence_refs": [
                "market: volume_complete=false, "
                f"{trades} trades"
                + (f", {pages} pages fetched" if isinstance(pages, int) else "")
            ],
            "unknowns": ["the true first-24h trading total"],
        })
    # 4. Identity confidence capped at MEDIUM (resolver-only: no
    # creation signature), or not recorded at all.
    if confidence == "MEDIUM":
        gaps.append({
            "title": "Identity confidence capped at MEDIUM",
            "detail": (
                "Identity confidence is capped at MEDIUM because "
                "the pools have no creation signature of their own, "
                "so the token's identity is not fully attested."
            ),
            "evidence_refs": ["identity.confidence: MEDIUM"],
            "unknowns": [
                "full attestation of the token's identity",
                (
                    f"whether this is the original {symbol} or a copy"
                    if symbol
                    else "whether this is the original token or a copy"
                ),
            ],
        })
    elif confidence is None:
        gaps.append({
            "title": "Identity confidence not recorded",
            "detail": (
                "The report does not record an identity confidence, "
                "so how strongly the token's identity is established "
                "is unknown."
            ),
            "evidence_refs": ["identity.confidence: not recorded"],
            "unknowns": [
                "how strongly the token's identity is established"
            ],
        })
    # 5. Holder count — established by a completed census, else
    # unknown (largest accounts list the largest accounts, not how
    # many holders exist). Mirrors §7 and hasHolderCensus.
    census = data.get("holder_census")
    census_complete = (
        isinstance(census, dict)
        and census.get("status") == "complete"
        and isinstance(census.get("holder_count"), (int, float))
        and not isinstance(census.get("holder_count"), bool)
    )
    if not census_complete:
        largest = data.get("largest_accounts")
        largest_accounts = (
            largest.get("accounts") or []
            if isinstance(largest, dict)
            else []
        )
        largest_count = (
            largest.get("accounts_returned")
            if isinstance(largest, dict)
            else None
        )
        largest_known = (
            isinstance(largest, dict)
            and not largest.get("error")
            and (
                len(largest_accounts) > 0
                or (isinstance(largest_count, int) and largest_count > 0)
            )
        )
        if census is None:
            census_ref = "holder_census: no census record"
        elif isinstance(census, dict):
            census_ref = f"holder_census.status: {census.get('status')}"
        else:
            census_ref = "holder_census: no census record"
        if largest_known:
            count = (
                largest_count
                if isinstance(largest_count, int)
                else len(largest_accounts)
            )
            gaps.append({
                "title": "Holder count unknown",
                "detail": (
                    f"The largest-accounts read lists the {count} "
                    "largest token accounts, not how many holders "
                    "exist. No holder-census lookup completed in "
                    "this check, so the holder count is unknown."
                ),
                "evidence_refs": [census_ref],
                "unknowns": ["how many holders there are in total"],
            })
        else:
            gaps.append({
                "title": "Who holds this token is unknown",
                "detail": (
                    "Largest token accounts were not retrieved in "
                    "this check, so who holds the token is unknown."
                ),
                "evidence_refs": [census_ref],
                "unknowns": ["who holds this token"],
            })
    # 6. Pool-list completeness — the owner scan checks the provider
    # lists against the chain. Skipped in degraded mode, mirroring
    # §7 (no provider list exists to cross-check there).
    if not degraded:
        scan = data.get("owner_scan")
        scan_complete = (
            isinstance(scan, dict)
            and scan.get("status") == "complete"
            and isinstance(scan.get("pools"), list)
        )
        if not scan_complete:
            if isinstance(scan, dict):
                detail = (
                    "Pool-list completeness is unknown: the owner "
                    "scan did not complete "
                    f"({scan.get('error') or scan.get('status')}). "
                    "No on-chain pool list is reported."
                )
                refs = [f"owner_scan.status: {scan.get('status')}"]
            else:
                detail = (
                    "Pool-list completeness is unknown: no owner "
                    "scan ran in this check, so the provider pool "
                    "lists were not checked against the chain."
                )
                refs = ["owner_scan: no scan record"]
            gaps.append({
                "title": "Pool-list completeness unknown",
                "detail": detail,
                "evidence_refs": refs,
                "unknowns": ["whether the provider pool list is complete"],
            })
    # 7. Transfer trace — unknown when no trace ran, bounded when
    # the walked window does not cover the full history.
    trace = data.get("transfer_trace")
    trace_walked = (
        isinstance(trace, dict)
        and trace.get("status") in ("complete", "incomplete")
    )
    if not trace_walked:
        if isinstance(trace, dict):
            detail = (
                "Transfer trace is unknown: "
                f"{trace.get('error') or trace.get('status')}. "
                "No transfers are reported."
            )
            refs = [f"transfer_trace.status: {trace.get('status')}"]
        else:
            detail = (
                "Transfer trace is unknown: no transfer-trace "
                "lookup ran in this check, so no transfers are "
                "reported."
            )
            refs = ["transfer_trace: no trace record"]
        gaps.append({
            "title": "Transfer history unknown",
            "detail": detail,
            "evidence_refs": refs,
            "unknowns": ["the token's transfer history"],
        })
    else:
        bounded = [
            t
            for t in (trace.get("targets") or [])
            if isinstance(t, dict) and not t.get("window_complete")
        ]
        if bounded:
            first = bounded[0]
            gaps.append({
                "title": "Transfer history is bounded",
                "detail": (
                    "Transfer trace is bounded for the "
                    f"{first.get('role') or 'traced'} wallet: the "
                    "walked window is "
                    f"{first.get('window_oldest') or 'UNKNOWN'} → "
                    f"{first.get('window_newest') or 'UNKNOWN'}; "
                    "transfers before the window are not established."
                ),
                "evidence_refs": [
                    "transfer_trace.targets: bounded window"
                ],
                "unknowns": ["transfers outside the walked window"],
            })
    # 8. Current liquidity for the measured pool — the boundary
    # figure is history; "now" is a separate read.
    if usable:
        obs = usable[0][0]
        current = obs.get("current_liquidity")
        short = _conclusion_short_address(obs.get("pool"))
        detail = None
        refs = [f"liquidity_observations: current liquidity not read for pool {short}"]
        if current is None:
            detail = (
                "Current liquidity for the measured pool was not "
                "read in this check: no current vault-balance read "
                "ran, so the liquidity now is unknown."
            )
        elif isinstance(current, dict) and current.get("error"):
            detail = (
                "Current liquidity for the measured pool is "
                "unknown: the vault-balance lookup failed "
                f"({current['error']}). No partial figure is "
                "reported."
            )
        elif isinstance(current, dict) and current.get("liquidity_usd") is None:
            detail = (
                "Current liquidity for the measured pool has no "
                "USD total: "
                f"{current.get('unpriced_reason') or 'a price was not available'}. "
                "No USD figure is reported."
            )
        if detail is not None:
            gaps.append({
                "title": "Current liquidity unknown",
                "detail": detail,
                "evidence_refs": refs,
                "unknowns": ["current liquidity for the measured pool"],
            })
    # 9. OHLCV — no candles, no price history.
    ohlcv_missing = any(
        isinstance(item, dict)
        and "not available" in str(item.get("ohlcv_status") or "").lower()
        for item in (data.get("market") or [])
    )
    if ohlcv_missing:
        gaps.append({
            "title": "OHLCV not available",
            "detail": (
                "OHLCV candles were not available in this check, "
                "so no price history is reported."
            ),
            "evidence_refs": ["market: ohlcv_status not available"],
            "unknowns": ["OHLCV candles for this pool"],
        })
    return gaps


# ---------------------------------------------------------------------------
# Evidence lean (readability programme — D4, founder decision 10 Dec 2026).
#
# D4: "Tailproof must tell users what the evidence suggests, not just
# what it cannot prove. But it must never turn uncertainty into
# evidence of danger or safety."
#
# The conclusion must not stop at Inconclusive: it says what the
# available evidence suggests, with the evidence below. The verdict
# is untouched (assessment stays "Inconclusive"); the lean is a
# separate ``lean`` object on the conclusion:
#
# - ``direction``: "towards_risk" | "away_from_identified_risk" |
#   "not_established".
# - ``statement``: the direction in one plain-English sentence.
# - ``reasoning``: the specific findings behind the direction, each
#   {"text", "evidence_refs"} tied to an existing report field.
# - ``unresolved``: what prevents a firmer conclusion (the gaps'
#   unknowns, plus direction-specific open questions).
#
# LEAN RULES (explicit; the direction comes from verified findings
# only, never from missing evidence alone — no score, no risk tier,
# no D1 risk methodology, no new engine check, no new measurement,
# no new data source, no LLM):
#
# Suspicious findings (each is a VERIFIED on-chain fact the engine
# already states in §10 / the underused-evidence facts):
#   S1. Mint authority present — solana_mint has no error and
#       mint_authority is set. The holder can create new tokens.
#   S2. Freeze authority present — solana_mint has no error and
#       freeze_authority is set. The holder can freeze accounts.
#   S3. A restrictive Token-2022 extension is present on a
#       COMPLETE extensions audit (underused_evidence.token_extensions,
#       status "complete"): permanent delegate present (the delegate
#       can move or burn tokens from any holder); transfer hook
#       present (every transfer calls the hook program); transfer
#       fee configured with a fee above zero basis points;
#       default account state "frozen" (new accounts start frozen).
#       An incomplete / failed / unrun audit establishes nothing.
#
# Reassuring findings (each is a VERIFIED on-chain fact):
#   R1. Mint authority disabled — solana_mint has no error and
#       mint_authority is unset. No new tokens can be created
#       through a mint authority.
#   R2. Freeze authority disabled — solana_mint has no error and
#       freeze_authority is unset. Accounts cannot be frozen
#       through a freeze authority.
#
# Direction:
#   - suspicious findings only  -> "towards_risk".
#   - reassuring findings only  -> "away_from_identified_risk"
#     (the lean is away from the identified risk only; the
#     unresolved list states what remains unchecked).
#   - both kinds present        -> "not_established" (mixed evidence
#     points in both directions; neither side wins by default).
#   - neither kind present      -> "not_established" (no directional
#     finding was recorded). In particular, unmeasured pools and a
#     partial volume are uncertainty, not evidence of risk: they
#     never fire a direction on their own, and the reasoning says
#     so explicitly.
#
# Conservative default: "not_established". A direction is set ONLY
# when the findings above are present in the record. A missing or
# failed lookup is unknown, never a finding either way.
# ---------------------------------------------------------------------------

_LEAN_STATEMENTS = {
    "towards_risk": "The evidence leans towards risk.",
    "away_from_identified_risk": (
        "The evidence leans away from the identified risk."
    ),
    "not_established": "The direction cannot yet be established.",
}


def _lean_mint_lookup(data: dict) -> dict | None:
    """The solana_mint record when its lookup succeeded, else None.

    A failed or unrun mint lookup establishes nothing about either
    authority — it is unknown, never a finding either way."""
    mint = data.get("solana_mint")
    if not isinstance(mint, dict) or mint.get("error"):
        return None
    return mint


def _lean_suspicious_findings(data: dict) -> list[dict]:
    """Verified findings indicating suspicious activity (rules S1–S3)."""
    findings: list[dict] = []
    mint = _lean_mint_lookup(data)
    if mint is not None:
        if mint.get("mint_authority"):
            findings.append({
                "text": (
                    "The mint authority is present, so the holder of "
                    "that authority can create new tokens."
                ),
                "evidence_refs": ["solana_mint.mint_authority: present"],
            })
        if mint.get("freeze_authority"):
            findings.append({
                "text": (
                    "The freeze authority is present, so the holder of "
                    "that authority can freeze token accounts."
                ),
                "evidence_refs": ["solana_mint.freeze_authority: present"],
            })
    underused = data.get("underused_evidence")
    extensions = (
        underused.get("token_extensions")
        if isinstance(underused, dict)
        else None
    )
    if (
        isinstance(extensions, dict)
        and extensions.get("status") == "complete"
    ):
        audited = extensions.get("audited") or {}
        delegate = audited.get("permanent_delegate") or {}
        if delegate.get("present"):
            findings.append({
                "text": (
                    "A permanent delegate is present on this "
                    "Token-2022 mint, so the delegate can move or "
                    "burn tokens from any holder."
                ),
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "permanent_delegate: present"
                ],
            })
        hook = audited.get("transfer_hook") or {}
        if hook.get("present"):
            findings.append({
                "text": (
                    "A transfer hook is present on this Token-2022 "
                    "mint, so every transfer calls the hook program."
                ),
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "transfer_hook: present"
                ],
            })
        fee = audited.get("transfer_fee_config") or {}
        fee_details = fee.get("details") or {}
        newer_fee = fee_details.get("newer_transfer_fee") or {}
        bps = newer_fee.get("transfer_fee_basis_points")
        if fee.get("present") and isinstance(bps, (int, float)) and bps > 0:
            findings.append({
                "text": (
                    f"A transfer fee is configured on this "
                    f"Token-2022 mint: transfers carry a fee of "
                    f"{bps} basis points ({bps / 100:.2f}%)."
                ),
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    f"transfer_fee_config: present ({bps} basis points)"
                ],
            })
        state_entry = audited.get("default_account_state") or {}
        state_details = state_entry.get("details") or {}
        if (
            state_entry.get("present")
            and state_details.get("state") == "frozen"
        ):
            findings.append({
                "text": (
                    "New token accounts start frozen on this "
                    "Token-2022 mint."
                ),
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "default_account_state: present (frozen)"
                ],
            })
    return findings


def _lean_reassuring_findings(data: dict) -> list[dict]:
    """Verified findings that are reassuring (rules R1–R2)."""
    findings: list[dict] = []
    mint = _lean_mint_lookup(data)
    if mint is not None:
        if not mint.get("mint_authority"):
            findings.append({
                "text": (
                    "The mint authority is disabled (none), so no new "
                    "tokens can be created through a mint authority."
                ),
                "evidence_refs": [
                    "solana_mint.mint_authority: disabled (none)"
                ],
            })
        if not mint.get("freeze_authority"):
            findings.append({
                "text": (
                    "The freeze authority is disabled (none), so token "
                    "accounts cannot be frozen through a freeze "
                    "authority."
                ),
                "evidence_refs": [
                    "solana_mint.freeze_authority: disabled (none)"
                ],
            })
    return findings


def _lean_no_direction_reasoning(
    data: dict,
    *,
    discovered: int,
    measured: int,
    market: dict | None,
    suspicious: list[dict],
    reassuring: list[dict],
) -> list[dict]:
    """Reasoning for "not_established": mixed evidence, or no
    directional finding at all. Uncertainty is named as
    uncertainty — it never becomes evidence of risk."""
    if suspicious and reassuring:
        return [
            *suspicious,
            *reassuring,
            {
                "text": (
                    "The evidence points in both directions, so no "
                    "direction can yet be established."
                ),
                "evidence_refs": [],
            },
        ]
    # No directional finding: say explicitly that no verified
    # finding indicates suspicious activity, and name what the
    # uncertainty actually comes from (unmeasured pools and/or
    # partial volume — never risk by themselves).
    unmeasured = discovered - measured if discovered > 0 else 0
    partial_volume = (
        isinstance(market, dict)
        and not market.get("volume_complete")
        and market.get("trade_count") is not None
    )
    sources: list[str] = []
    if unmeasured > 0:
        sources.append("the unmeasured pools")
    if partial_volume:
        sources.append("the partial volume")
    if sources:
        if len(sources) == 2:
            uncertainty = (
                "the unmeasured pools and the partial volume"
            )
        else:
            uncertainty = sources[0]
        first_text = (
            "No verified finding indicates suspicious activity; "
            f"the uncertainty comes from {uncertainty}."
        )
    else:
        first_text = (
            "No verified finding indicates suspicious activity, "
            "and no verified reassuring finding was recorded; the "
            "checks that ran establish what they measured and "
            "nothing beyond them."
        )
    refs: list[str] = []
    if unmeasured > 0:
        refs.append(f"identity.pools: {discovered} discovered")
        refs.append(f"liquidity_observations: {measured} measured")
    if partial_volume:
        trades = market.get("trade_count")
        pages = market.get("pages_fetched")
        refs.append(
            "market: volume_complete=false, "
            f"{trades} trades"
            + (
                f", {pages} pages fetched"
                if isinstance(pages, int)
                else ""
            )
        )
    reasoning = [{"text": first_text, "evidence_refs": refs}]
    if sources:
        mint = data.get("solana_mint")
        if isinstance(mint, dict) and mint.get("error"):
            mint_ref = "solana_mint: lookup failed"
        elif not isinstance(mint, dict):
            mint_ref = "solana_mint: not recorded"
        else:
            mint_ref = "solana_mint: no directional finding recorded"
        reasoning.append({
            "text": (
                "No verified reassuring finding was recorded in "
                "this check."
            ),
            "evidence_refs": [mint_ref],
        })
    return reasoning


def _conclusion_lock_determined(data: dict) -> bool:
    """True when the report dict's liquidity-lock record
    determines at least one pool (locked or unlocked).

    The record is the normalized one build_report stores under
    ``liquidity_lock`` (the raw collector record carries the
    same per-pool ``status`` values). A record with no
    determined pool — no record at all, a failed lookup, or
    every pool unresolved — is NOT determined: unknown stays,
    never manufactured.
    """
    if not isinstance(data, dict):
        return False
    lock = data.get("liquidity_lock")
    if not isinstance(lock, dict):
        return False
    pools = lock.get("pools") or []
    return any(
        isinstance(pool, dict)
        and pool.get("status") in ("locked", "unlocked")
        for pool in pools
    )


# The "liquidity lock status is unknown" phrase the lean
# appends when it leans away from identified risk. One
# constant so the builder and the serve-time stale-conclusion
# check (stored_conclusion_lock_contradicted) test the same
# string.
_LEAN_LOCK_UNKNOWN = (
    "liquidity lock status — no liquidity-lock check runs "
    "in this check, so whether the pool's LP tokens are "
    "locked or burned is unknown"
)


def stored_conclusion_lock_contradicted(report: dict) -> bool:
    """True when a stored conclusion claims the lock status is
    unknown while the stored lock record determines a pool.

    The stored record itself is never rewritten; the backend
    serve-time path uses this to re-derive the conclusion from
    the stored dict (copy on write) so the served conclusion
    cannot contradict the stored §10 lock fact. Records with
    no stored conclusion, no lean, or no determined pool are
    never flagged — unknown stays unknown.
    """
    if not isinstance(report, dict):
        return False
    conclusion = report.get("conclusion")
    if not isinstance(conclusion, dict):
        return False
    lean = conclusion.get("lean")
    if not isinstance(lean, dict):
        return False
    unresolved = lean.get("unresolved") or []
    if not any(
        isinstance(phrase, str) and _LEAN_LOCK_UNKNOWN in phrase
        for phrase in unresolved
    ):
        return False
    return _conclusion_lock_determined(report)


def _conclusion_lean(
    data: dict,
    *,
    gaps: list[dict],
    discovered: int,
    measured: int,
    market: dict | None,
) -> dict:
    """The D4 evidence lean for one report's JSON dict.

    Deterministic from existing report fields only (solana_mint,
    underused_evidence.token_extensions, identity pools, market
    volume completeness, and the gaps derived from them). The
    verdict and the assessment are untouched. The away-from-risk
    branch consults the report's liquidity-lock record: when the
    lock check determined at least one pool (locked or
    unlocked), the lock status is not listed as unresolved.
    When no pool is determined — no record, a failed lookup, or
    every pool unresolved — the unknown stands.
    """
    suspicious = _lean_suspicious_findings(data)
    reassuring = _lean_reassuring_findings(data)
    if suspicious and not reassuring:
        direction = "towards_risk"
        reasoning = list(suspicious)
    elif reassuring and not suspicious:
        direction = "away_from_identified_risk"
        reasoning = list(reassuring)
    else:
        direction = "not_established"
        reasoning = _lean_no_direction_reasoning(
            data,
            discovered=discovered,
            measured=measured,
            market=market,
            suspicious=suspicious,
            reassuring=reassuring,
        )
    # What prevents a firmer conclusion: the gaps' unknowns, in
    # priority order, deduplicated, plus the open question each
    # directional finding carries.
    unresolved: list[str] = []
    for gap in gaps:
        for phrase in gap["unknowns"]:
            if phrase not in unresolved:
                unresolved.append(phrase)
    if direction == "towards_risk":
        mint = _lean_mint_lookup(data)
        if mint is not None and mint.get("mint_authority"):
            unresolved.append(
                "who holds the mint authority, and whether it will "
                "be renounced"
            )
        if mint is not None and mint.get("freeze_authority"):
            unresolved.append(
                "who holds the freeze authority, and whether it will "
                "be renounced"
            )
        if any(
            "Token-2022" in finding["text"] for finding in suspicious
        ):
            unresolved.append(
                "how the present Token-2022 extension is used in "
                "practice, and whether it can change"
            )
    if direction == "away_from_identified_risk":
        # The lock status is unresolved only when the lock
        # check determined no pool. A determined pool (locked
        # or unlocked) is established evidence, not an open
        # question — listing it as unknown would contradict
        # the §10 lock fact on the same record.
        if not _conclusion_lock_determined(data):
            unresolved.append(_LEAN_LOCK_UNKNOWN)
    return {
        "direction": direction,
        "statement": _LEAN_STATEMENTS[direction],
        "reasoning": reasoning,
        "unresolved": unresolved,
    }


# ---------------------------------------------------------------------------
# R1 evidence-governed risk-conclusion model (founder D1, 10 Dec 2026 —
# APPROVED WITH AMENDMENTS; implementation go 10 Dec ~19:25 WAT).
# Methodology: ~/workspace/tailproof-four-tracks/readability-audit-
# 2026-12-10/R1-METHODOLOGY-PROPOSAL.md (amended). Followed exactly.
#
# Deterministic builder, no LLM, no new engine check, no new data
# source: it reads ONLY fields the engine already produces
# (solana_mint, underused_evidence, risk_facts, largest_accounts,
# holder_census, creator, originality, disagreements, identity,
# market, liquidity_observations). It sits ALONGSIDE _verdict like
# L1 did — _verdict, FORBIDDEN_VERDICTS and deterministic evidence
# authority are untouched.
#
# Five assessments only (no score, no tier, no additional labels):
#   Inconclusive; Caution advised; Elevated risk; High risk;
#   No major risks identified within the checks completed.
# Severity: Material (Class A only, when it counts under §1),
# Significant (Class B above the §2 thresholds; Class C1 only when
# >=2 outflow-only traders AND combined outflow > $10,000), Noting
# (everything below threshold). Class B/C can never be Material
# (concentration capped at Significant — founder Q2). C2 (wash
# tape) and Class D (originality) NEVER count. INFERRED/UNKNOWN
# classifications never count. Conflicted facts are treated as
# UNKNOWN (§4 M4). Missing/failed/unrun lookups never count either
# way. Size (pool count, volume, FDV) alone is not risk.
#
# Decision table (§7, first matching row governs):
#   1. M >= 2 independent Material findings (different mechanisms)
#      -> High risk. Only Class A can contribute to M, so both
#      must be Class A findings on different mechanisms. One
#      Material finding, even corroborated, never satisfies row 1.
#   2. M = 1 and S >= 1 corroborating Significant Class B
#      concentration finding -> Elevated risk. (A Class C flow
#      finding does not corroborate for row 2.)
#   3. M = 1 alone -> Caution advised.
#   4. M = 0, S >= 1 from a complete check, VERIFIED/OBSERVED, no
#      conflict on that finding, R = 0 -> Caution advised.
#   5. M = 0, S >= 1, R >= 1 -> Inconclusive (rule X2: reassuring
#      evidence does not erase the risk finding).
#   6. M = 0, S = 0, R >= 1 and ALL C3 gates pass -> No major risks
#      identified within the checks completed.
#   7. Otherwise -> Inconclusive.
# A "complete check" (row 4) means the §1 "Counts only when"
# condition for that finding's class is satisfied — extensions
# audit status complete for A3–A6, solana_mint lookup succeeded
# with VERIFIED classification for A1–A2, completed census or
# flow read carrying OBSERVED for B/C — plus no conflict on that
# finding. In this builder a Significant finding can only be
# derived from a complete check by construction (the derivation
# requires the completed record); the completeness flag is still
# carried per finding and tested.
#
# Direction (§7, extended D4): risk-side evidence is any Class A
# Material finding OR any Significant Class B concentration or
# Class C1 flow finding; reassuring evidence is the §5 left
# column. Risk-side only -> towards_risk; reassuring only ->
# away_from_identified_risk; both or neither -> not_established.
# One unified conclusion object, one direction only: the served
# conclusion carries NO separate "lean" key (D4 subsumed, §9).
# _conclusion_lean stays in this file as the comparison target
# for V1 tests; its output is never attached to the served
# conclusion.
#
# Confidence (§7) is confidence in the assessment's evidential
# basis, NOT confidence that the token is safe or dangerous. It
# is the minimum of three bands — identity (HIGH->substantial,
# MEDIUM->moderate, LOW/UNRESOLVED->limited); pool coverage
# (>=80%->substantial, 20-80%->moderate, <20%->limited); check
# completeness (volume complete AND no material UNKNOWN->
# substantial; volume complete OR no material UNKNOWN->moderate;
# otherwise limited) — capped at limited by any M3 question
# (an unresolved question that could move the assessment).
# Band edges are PROPOSED (not founder-decided); the
# minimum-of-three structure is fixed.
#
# The builder REFUSES to emit "No major risks identified within
# the checks completed" at limited confidence (C3 gates imply at
# least moderate; if a future change ever allowed it, the rule
# blocks it and the assessment falls back to Inconclusive).
#
# Consequence of the rules as written (recorded, not worked
# around): the C3 gate "no material UNKNOWN §10 fact" names
# liquidity_lock and deployer_share (§4 M2), and the engine
# always emits both as UNKNOWN today (no lock check runs; no
# multi-wallet attribution source exists — R4 scope). So row 6
# cannot fire on a genuine record from today's engine, and the
# M3 cap likewise holds every genuine record at limited
# confidence until those facts are measurable. That is the
# methodology working as approved, not a defect to fix by
# weakening a gate: V2 must report row 6 as unvalidated on
# genuine investigations, and V1 exercises row 6 only on a
# synthetic future-engine record whose lock/share facts are
# established (labelled as such in the tests).
# ---------------------------------------------------------------------------

_R1_TOP_ASSESSMENT = (
    "No major risks identified within the checks completed"
)
_R1_ASSESSMENTS = (
    "Inconclusive",
    "Caution advised",
    "Elevated risk",
    "High risk",
    _R1_TOP_ASSESSMENT,
)

# §2 provisional judgement thresholds (NOT established universal
# risk boundaries; V3 examines them against real data and they
# cannot be frozen until the founder approves the resulting
# thresholds).
_R1_CREATOR_SIGNIFICANT_PCT = 5.0
_R1_TOP10_SIGNIFICANT_PCT = 25.0
_R1_LARGEST_NONVAULT_SIGNIFICANT_PCT = 5.0
_R1_C1_MIN_OUTFLOW_TRADERS = 2
_R1_C1_MIN_OUTFLOW_USD = 10000.0

# §3 C3 strict gate: measured / discovered pools, of DISCOVERED
# pools (the measurable-pools-only alternative is explicitly
# rejected — founder Q3).
_R1_TOP_POOL_FRACTION = 0.80

# §4 M2 material UNKNOWN §10 facts (today: liquidity_lock,
# deployer_share).
_R1_MATERIAL_FACT_IDS = ("liquidity_lock", "deployer_share")

# §11 pairs whose disagreement is material: a conflict on one of
# these blocks the top assessment and (for the first three)
# excludes the findings that rest on the conflicted fact (§4 M4).
# pool_set is material to coverage, so it blocks row 6, but no
# finding rests on it.
_R1_MATERIAL_DISAGREEMENT_PAIRS = (
    "token_decimals",
    "mint_authority",
    "freeze_authority",
    "pool_set",
)

_R1_DIRECTION_STATEMENTS = {
    "towards_risk": "The evidence leans towards risk.",
    "away_from_identified_risk": (
        "The evidence leans away from the identified risk."
    ),
    "not_established": "The direction cannot yet be established.",
}

_R1_M3_SENTENCE = "Answering this could change the assessment."


def _r1_risk_facts(data: dict) -> dict:
    """§10 risk facts by id, or {} when the record predates them.

    Absence of the list is a property of the record, never a
    finding: callers treat a missing list as "no classification
    gate available — the structured record governs"."""
    facts = data.get("risk_facts")
    if not isinstance(facts, list):
        return {}
    return {
        f.get("id"): f
        for f in facts
        if isinstance(f, dict) and f.get("id")
    }


def _r1_fact_counts(
    facts: dict, fact_id: str, allowed: tuple[str, ...]
) -> bool:
    """Whether a §10 fact may move the assessment (§1).

    The fact must carry a VERIFIED / OBSERVED classification (as
    listed). INFERRED and UNKNOWN never count. When the record
    carries no risk_facts list at all (predates Route 4), there
    is no classification to check, so the structured record
    governs and this returns True."""
    if not facts:
        return True
    fact = facts.get(fact_id)
    if fact is None:
        return False
    return fact.get("classification") in allowed


def _r1_conflicted_pairs(data: dict) -> dict:
    """§11 records whose outcome is a genuine conflict (§4 M4).

    "disagree" only: "one_side_unmeasured" is not a conflict
    (one source simply did not measure the fact) and the
    measured value stands on its own."""
    disagreements = data.get("disagreements")
    if not isinstance(disagreements, list):
        return {}
    return {
        d.get("pair_id"): d
        for d in disagreements
        if isinstance(d, dict)
        and d.get("outcome") == "disagree"
        and d.get("pair_id")
    }


def _r1_mint_lookup(data: dict) -> dict | None:
    """The solana_mint record when its lookup succeeded, else None.

    A failed or unrun mint lookup establishes nothing about
    either authority — unknown, never a finding either way."""
    return _lean_mint_lookup(data)


def _r1_extensions_audit(data: dict) -> dict | None:
    """The token-extensions audit record, or None when absent."""
    underused = data.get("underused_evidence")
    if not isinstance(underused, dict):
        return None
    extensions = underused.get("token_extensions")
    return extensions if isinstance(extensions, dict) else None


def _r1_extensions_complete(audit: dict | None) -> bool:
    """Whether the extensions audit ran to completion (§1 A3–A6).

    An SPL Token mint has no extensions to audit: its fact is
    VERIFIED "not applicable", which satisfies the completeness
    condition (nothing to audit), not a missing audit."""
    if audit is None:
        return False
    if audit.get("program") == "spl-token":
        return True
    return audit.get("status") == "complete"


def _r1_all_restrictive_absent(audit: dict | None) -> bool:
    """Whether the complete audit shows all four restrictive
    extensions absent (§5 R3). An entry whose state is
    "unmeasurable" is not established absent. Default account
    state is restrictive only when the extension is present AND
    new accounts start frozen (§2 A6: ``details.state ==
    "frozen"``) — present with state "initialized" is not
    restrictive, as the audit's own fact states ("New token
    accounts start initialized (not frozen)"), so it counts as
    absent-as-restrictive here."""
    if audit is None or audit.get("status") != "complete":
        return False
    audited = audit.get("audited") or {}
    for name in (
        "permanent_delegate",
        "transfer_hook",
        "transfer_fee_config",
    ):
        entry = audited.get(name) or {}
        if entry.get("present"):
            return False
        if entry.get("state") not in (None, "absent"):
            return False
    entry = audited.get("default_account_state") or {}
    if entry.get("state") == "unmeasurable":
        return False
    details = entry.get("details") or {}
    if entry.get("present") and details.get("state") == "frozen":
        return False
    if entry.get("state") not in (None, "absent", "present"):
        return False
    return True


def _r1_material_findings(
    data: dict, facts: dict, conflicts: dict
) -> list[dict]:
    """Class A Material findings (§1, §2): every Class A finding
    is Material when it counts under §1. Each entry carries the
    served fields (finding, severity_class, evidence_refs) plus
    the internal "text" (plain sentence, used for the stance and
    the summary) and "mechanism" (row-1 independence)."""
    findings: list[dict] = []
    mint = _r1_mint_lookup(data)
    audit = _r1_extensions_audit(data)
    audit_complete = _r1_extensions_complete(audit)
    # A1–A2: mint lookup succeeded with VERIFIED classification,
    # authority set. A conflict on the authority excludes the
    # finding (§4 M4): the conflicted fact cannot support it.
    if (
        mint is not None
        and "mint_authority" not in conflicts
        and _r1_fact_counts(facts, "mint_authority", ("VERIFIED",))
        and mint.get("mint_authority")
    ):
        findings.append({
            "finding": "Mint authority present",
            "text": (
                "The mint authority is present, so the holder of "
                "that authority can create new tokens."
            ),
            "severity_class": "Material",
            "evidence_refs": ["solana_mint.mint_authority: present"],
            "mechanism": "mint_authority",
        })
    if (
        mint is not None
        and "freeze_authority" not in conflicts
        and _r1_fact_counts(facts, "freeze_authority", ("VERIFIED",))
        and mint.get("freeze_authority")
    ):
        findings.append({
            "finding": "Freeze authority present",
            "text": (
                "The freeze authority is present, so the holder of "
                "that authority can freeze token accounts."
            ),
            "severity_class": "Material",
            "evidence_refs": ["solana_mint.freeze_authority: present"],
            "mechanism": "freeze_authority",
        })
    # A3–A6: extensions audit complete, extension present.
    if audit_complete and _r1_fact_counts(
        facts, "token_extensions", ("VERIFIED",)
    ):
        audited = audit.get("audited") or {}
        delegate = audited.get("permanent_delegate") or {}
        if delegate.get("present"):
            findings.append({
                "finding": "Permanent delegate present",
                "text": (
                    "A permanent delegate is present on this "
                    "Token-2022 mint, so the delegate can move or "
                    "burn tokens from any holder."
                ),
                "severity_class": "Material",
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "permanent_delegate: present"
                ],
                "mechanism": "permanent_delegate",
            })
        hook = audited.get("transfer_hook") or {}
        if hook.get("present"):
            findings.append({
                "finding": "Transfer hook present",
                "text": (
                    "A transfer hook is present on this Token-2022 "
                    "mint, so every transfer calls the hook program."
                ),
                "severity_class": "Material",
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "transfer_hook: present"
                ],
                "mechanism": "transfer_hook",
            })
        fee = audited.get("transfer_fee_config") or {}
        fee_details = fee.get("details") or {}
        newer_fee = fee_details.get("newer_transfer_fee") or {}
        bps = newer_fee.get("transfer_fee_basis_points")
        if (
            fee.get("present")
            and isinstance(bps, (int, float))
            and bps > 0
        ):
            findings.append({
                "finding": f"Transfer fee present ({bps} basis points)",
                "text": (
                    "A transfer fee is configured on this "
                    "Token-2022 mint: transfers carry a fee of "
                    f"{bps} basis points ({bps / 100:.2f}%)."
                ),
                "severity_class": "Material",
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    f"transfer_fee_config: present ({bps} basis points)"
                ],
                "mechanism": "transfer_fee",
            })
        state_entry = audited.get("default_account_state") or {}
        state_details = state_entry.get("details") or {}
        if (
            state_entry.get("present")
            and state_details.get("state") == "frozen"
        ):
            findings.append({
                "finding": "Default account state frozen",
                "text": (
                    "New token accounts start frozen on this "
                    "Token-2022 mint."
                ),
                "severity_class": "Material",
                "evidence_refs": [
                    "underused_evidence.token_extensions.audited."
                    "default_account_state: present (frozen)"
                ],
                "mechanism": "default_account_state",
            })
    return findings


def _r1_concentration_findings(
    data: dict, facts: dict, conflicts: dict
) -> list[dict]:
    """Class B concentration findings (§1, §2): Significant at or
    above the §2 thresholds, Noting below them. Never Material
    (concentration capped at Significant — founder Q2).

    Each entry carries the served fields plus internal "text",
    "kind" ("B") and "complete" (row-4 complete-check flag: the
    §1 "Counts only when" condition for the finding's class).
    A token_decimals conflict excludes every concentration
    finding (§4 M4): the shares rest on supply and decimals."""
    findings: list[dict] = []
    if "token_decimals" in conflicts:
        return findings
    mint = _r1_mint_lookup(data)
    supply = mint.get("supply") if mint is not None else None
    if not (isinstance(supply, int) and supply > 0):
        # Fallback: the holder census carries the same on-chain
        # supply figure (supply_raw), so a creator holding
        # observed without a successful mint lookup can still be
        # assessed as a share of supply. The mint-lookup supply
        # governs whenever the lookup succeeded.
        census = data.get("holder_census")
        census_supply = (
            census.get("supply_raw")
            if isinstance(census, dict)
            else None
        )
        if isinstance(census_supply, int) and census_supply > 0:
            supply = census_supply
    supply_known = isinstance(supply, int) and supply > 0

    def _share(balance_raw) -> float | None:
        if not supply_known or not isinstance(balance_raw, int):
            return None
        return round(balance_raw / supply * 100, 4)

    # B1a — creator holding (single wallet, §10 creator_holding).
    creator = data.get("creator")
    creator_complete = (
        isinstance(creator, dict)
        and creator.get("status") == "complete"
    )
    if creator_complete:
        holding = creator.get("holding") or {}
        pct = _share(holding.get("balance_raw"))
        if pct is not None and _r1_fact_counts(
            facts, "creator_holding", ("OBSERVED",)
        ):
            significant = pct >= _R1_CREATOR_SIGNIFICANT_PCT
            findings.append({
                "finding": (
                    f"Creator holding {pct:.2f}% of supply "
                    "(single wallet)"
                ),
                "text": (
                    f"The creator holds {pct:.2f}% of the supply "
                    "in a single wallet; that is one wallet's "
                    "balance, not the creator's total holding — "
                    "the creator could hold this token in other "
                    "wallets."
                ),
                "severity_class": (
                    "Significant" if significant else "Noting"
                ),
                "evidence_refs": [
                    "risk_facts: creator_holding",
                    "creator.holding: single-wallet balance",
                ],
                "kind": "B",
                "complete": True,
            })
    # B1b — developer holding (CoinGecko pool info, §10
    # dev_holding). A separate §10 fact from the creator
    # holding; both are recorded when both are observed.
    underused = data.get("underused_evidence")
    dev = (
        underused.get("dev_holding")
        if isinstance(underused, dict)
        else None
    )
    if (
        isinstance(dev, dict)
        and dev.get("developer_holding_known")
        and isinstance(
            dev.get("developer_holding_percentage"), (int, float)
        )
        and _r1_fact_counts(facts, "dev_holding", ("OBSERVED",))
    ):
        pct = dev["developer_holding_percentage"]
        significant = pct >= _R1_CREATOR_SIGNIFICANT_PCT
        findings.append({
            "finding": (
                f"Developer holding {pct:.2f}% of supply "
                "(single wallet)"
            ),
            "text": (
                f"The developer address reported by CoinGecko "
                f"holds {pct:.2f}% of the supply; that is one "
                "wallet's balance, not the developer's total "
                "holding."
            ),
            "severity_class": (
                "Significant" if significant else "Noting"
            ),
            "evidence_refs": [
                "risk_facts: dev_holding",
                "underused_evidence.dev_holding: "
                "developer_holding_percentage",
            ],
            "kind": "B",
            "complete": True,
        })
    # B2a — top-10 combined share over non-vault holders only
    # (holder census, §10 largest_accounts; founder ruling
    # 11 Dec 2026: labelled pool vaults are infrastructure, not
    # holders — they stay labelled in the census but come out of
    # this figure, and the exclusion and vault share are stated
    # with it). Requires a completed census. The figure is
    # derived from the census distribution; a record whose
    # distribution cannot prove the vault-excluded figure (no
    # distribution, or a truncated distribution with fewer than
    # 10 non-vault holders listed) falls back to its stored
    # top-10 figure, stated as recorded — never titled
    # non-vault, and never Significant: an unprovable figure
    # must not manufacture severity (D1, 11 Dec 2026).
    census = data.get("holder_census")
    figures = _concentration_figures(data)
    census_complete = (
        isinstance(census, dict)
        and census.get("status") == "complete"
        and (
            figures is not None
            or isinstance(
                census.get("top_10_non_vault_share_pct"), (int, float)
            )
            or isinstance(census.get("top_10_share_pct"), (int, float))
        )
    )
    if census_complete and _r1_fact_counts(
        facts, "largest_accounts", ("OBSERVED",)
    ):
        if figures is not None:
            pct = figures["top_10_non_vault_share_pct"]
            vault_pct = figures["pool_vault_share_pct"]
            vault_count = figures["labelled_pool_vault_owner_count"]
            exclusion = (
                " Labelled pool vaults are excluded from this "
                "figure: they hold other people's liquidity, not "
                "supply under one holder's control"
                + (
                    f"; labelled pool vaults in the census "
                    f"distribution hold {vault_pct:.2f}% of supply "
                    f"across {vault_count} vault owner(s), and "
                    "remain labelled in the census."
                    if vault_count
                    else "; no labelled pool vault appears in the "
                    "census distribution."
                )
            )
            evidence_ref = (
                "holder_census: distribution (top 10 non-vault "
                "holders; labelled pool vaults excluded)"
            )
        elif isinstance(
            census.get("top_10_non_vault_share_pct"), (int, float)
        ):
            pct = census["top_10_non_vault_share_pct"]
            vault_pct = census.get("pool_vault_share_pct")
            exclusion = (
                " Labelled pool vaults are excluded from this "
                "figure: they hold other people's liquidity, not "
                "supply under one holder's control"
                + (
                    f"; labelled pool vaults in the census "
                    f"distribution hold {vault_pct:.2f}% of supply "
                    "and remain labelled in the census."
                    if isinstance(vault_pct, (int, float))
                    else "."
                )
            )
            evidence_ref = "holder_census: top_10_non_vault_share_pct"
        else:
            # Unprovable fallback (D1): the stored figure is
            # vault-inclusive as recorded. It stays visible,
            # honestly titled, and is Noting however large it
            # is — severity needs the provable non-vault figure.
            pct = census["top_10_share_pct"]
            findings.append({
                "finding": (
                    f"Top-10 holders hold {pct:.2f}% of supply "
                    "as recorded (labelled pool vaults not "
                    "excluded)"
                ),
                "text": (
                    f"The top 10 holders hold {pct:.2f}% of the "
                    "supply between them as recorded. This "
                    "record's census distribution cannot prove "
                    "the vault-excluded figure, so labelled pool "
                    "vaults are not excluded from this figure "
                    "and it does not establish holder "
                    "concentration."
                ),
                "severity_class": "Noting",
                "evidence_refs": [
                    "risk_facts: largest_accounts",
                    "holder_census: top_10_share_pct",
                ],
                "kind": "B",
                "complete": True,
            })
            pct = None
        if pct is not None:
            significant = pct >= _R1_TOP10_SIGNIFICANT_PCT
            findings.append({
                "finding": (
                    f"Top-10 non-vault holders hold {pct:.2f}% of supply"
                ),
                "text": (
                    f"The top 10 non-vault holders hold {pct:.2f}% of "
                    "the supply between them." + exclusion
                ),
                "severity_class": (
                    "Significant" if significant else "Noting"
                ),
                "evidence_refs": [
                    "risk_facts: largest_accounts",
                    evidence_ref,
                ],
                "kind": "B",
                "complete": True,
            })
    # B2b — largest single non-vault account (largest-accounts
    # read, §10 largest_accounts). Pool vaults stay labelled in
    # the census; the largest account that is not a pool vault
    # is the finding — including vaults labelled only through
    # their pool owner (a discovered non-SOL-quote pool), which
    # must never be named here. When supply is unknown no share
    # exists, so no finding is derived.
    largest = data.get("largest_accounts")
    if (
        isinstance(largest, dict)
        and not largest.get("error")
        and _r1_fact_counts(facts, "largest_accounts", ("OBSERVED",))
    ):
        vault_accounts = _vault_account_addresses(data)
        pool_addresses = _pool_addresses_from_report(data)
        shares = [
            a.get("share_of_supply_pct")
            for a in largest.get("accounts") or []
            if isinstance(a, dict)
            and not a.get("is_pool_vault")
            and a.get("address") not in vault_accounts
            and a.get("address") not in pool_addresses
            and isinstance(
                a.get("share_of_supply_pct"), (int, float)
            )
        ]
        if shares:
            pct = max(shares)
            significant = (
                pct >= _R1_LARGEST_NONVAULT_SIGNIFICANT_PCT
            )
            findings.append({
                "finding": (
                    f"Largest non-vault account holds {pct:.2f}% "
                    "of supply"
                ),
                "text": (
                    f"The largest single non-vault account holds "
                    f"{pct:.2f}% of the supply. The largest token "
                    "accounts include pool vaults, not only "
                    "individual holders, so this describes the "
                    "largest token accounts, not verified human "
                    "holders."
                ),
                "severity_class": (
                    "Significant" if significant else "Noting"
                ),
                "evidence_refs": [
                    "risk_facts: largest_accounts",
                    "largest_accounts: largest non-vault account",
                ],
                "kind": "B",
                "complete": True,
            })
    return findings


def _r1_flow_finding(data: dict, facts: dict) -> dict | None:
    """Class C1 outflow-only top-trader flow (§1, §2): Significant
    only when at least 2 of the returned top 10 traders show
    outflow-only flow AND their combined outflow exceeds
    $10,000; otherwise Noting. Never Material, and never on its
    own a route to Elevated or High risk. C2 (wash tape) NEVER
    counts and is not derived here at all."""
    underused = data.get("underused_evidence")
    flow = (
        underused.get("top_trader_flow")
        if isinstance(underused, dict)
        else None
    )
    if not isinstance(flow, dict):
        return None
    if flow.get("status") not in ("complete", None):
        return None
    outflow = flow.get("outflow_only") or []
    if not isinstance(outflow, list) or not outflow:
        return None
    if not _r1_fact_counts(facts, "top_trader_flow", ("OBSERVED",)):
        return None
    total = Decimal("0")
    for trader in outflow:
        if not isinstance(trader, dict):
            continue
        try:
            total += Decimal(str(trader.get("sell_usd") or "0"))
        except (InvalidOperation, ValueError):
            continue
    count = len(outflow)
    returned = flow.get("trader_count") or count
    significant = (
        count >= _R1_C1_MIN_OUTFLOW_TRADERS
        and total > Decimal(str(_R1_C1_MIN_OUTFLOW_USD))
    )
    total_text = f"${total:,.2f}"
    return {
        "finding": (
            f"Outflow-only flow among top traders ({count} of "
            f"{returned} traders, {total_text} combined outflow; "
            "the source states no time window for these totals)"
        ),
        "text": (
            f"{count} of the top {returned} traders show "
            f"outflow-only flow, with combined outflow of "
            f"{total_text}. The source states no time window "
            "for these totals, and outflow-only flow does not "
            "establish that any trader has exited, that the "
            "outflow was coordinated, or that any other trader "
            "will follow."
        ),
        "severity_class": "Significant" if significant else "Noting",
        "evidence_refs": [
            "risk_facts: top_trader_flow",
            "underused_evidence.top_trader_flow: outflow_only",
        ],
        "kind": "C",
        "complete": flow.get("status") == "complete",
    }


def _r1_reassuring_findings(
    data: dict, facts: dict, conflicts: dict
) -> list[dict]:
    """Reassuring evidence (§5 left column): exactly three items.

    R1 mint authority disabled; R2 freeze authority disabled;
    R3 the complete extensions audit with all four restrictive
    extensions absent (counted as ONE finding — §5's enumeration
    is the operative convention; R is used only as R = 0 vs
    R >= 1, so the count cannot change any assessment). A
    conflict on the authority excludes the reassuring finding
    (§4 M4). Nothing else is reassuring: a completed volume
    read, a complete holder census and a verified boundary
    measurement are measurements, not reassurance."""
    reassuring: list[dict] = []
    mint = _r1_mint_lookup(data)
    if mint is not None:
        if (
            "mint_authority" not in conflicts
            and _r1_fact_counts(facts, "mint_authority", ("VERIFIED",))
            and not mint.get("mint_authority")
        ):
            reassuring.append({
                "text": (
                    "The mint authority is disabled (none), so no new "
                    "tokens can be created through a mint authority."
                ),
                "evidence_refs": [
                    "solana_mint.mint_authority: disabled (none)"
                ],
            })
        if (
            "freeze_authority" not in conflicts
            and _r1_fact_counts(facts, "freeze_authority", ("VERIFIED",))
            and not mint.get("freeze_authority")
        ):
            reassuring.append({
                "text": (
                    "The freeze authority is disabled (none), so token "
                    "accounts cannot be frozen through a freeze "
                    "authority."
                ),
                "evidence_refs": [
                    "solana_mint.freeze_authority: disabled (none)"
                ],
            })
    audit = _r1_extensions_audit(data)
    if (
        audit is not None
        and audit.get("program") != "spl-token"
        and _r1_all_restrictive_absent(audit)
        and _r1_fact_counts(facts, "token_extensions", ("VERIFIED",))
    ):
        reassuring.append({
            "text": (
                "The Token-2022 extensions audit is complete and "
                "none of the four restrictive extensions is "
                "present: no permanent delegate, no transfer hook, "
                "no transfer fee, and new accounts do not start "
                "frozen."
            ),
            "evidence_refs": [
                "underused_evidence.token_extensions: audit "
                "complete, all four restrictive extensions absent"
            ],
        })
    return reassuring


def _r1_found_nothing(
    data: dict, facts: dict, usable: list[tuple[dict, dict]]
) -> list[dict]:
    """Checks that simply found nothing (§5 middle column):
    recorded with their scope, never moving the assessment,
    never supporting a safety claim."""
    found: list[dict] = []
    # Vault walk: 0 LP events, 0 unknown events in the rows
    # examined before T (risk_facts lp_events means, verbatim).
    for obs, _pool in usable:
        if (
            obs.get("walk_complete")
            and obs.get("lp_event_count") == 0
            and obs.get("unknown_event_count") == 0
        ):
            rows = obs.get("walk_rows_examined")
            scope = "vault walk over (boundary, T] for the measured pool"
            if isinstance(rows, int):
                scope += f" ({rows} rows examined)"
            found.append({
                "text": (
                    "Nothing was found that would change the "
                    "boundary balance before T."
                ),
                "scope": scope,
                "evidence_refs": [
                    "liquidity_observations: walk complete, "
                    "0 LP events, 0 unknown events"
                ],
            })
            break
    # No earlier same-symbol mint in the searched set.
    originality = data.get("originality")
    if (
        isinstance(originality, dict)
        and originality.get("status") == "complete"
        and originality.get("is_earliest") is True
        and originality.get("earlier_mint") is None
    ):
        candidates = originality.get("candidate_count")
        scope = "same-name/same-symbol mint search"
        if isinstance(candidates, int):
            scope += f" ({candidates} mints searched)"
        found.append({
            "text": (
                "No earlier same-symbol mint was found in the "
                "searched set."
            ),
            "scope": scope,
            "evidence_refs": [
                "originality: earliest pool among searched set"
            ],
        })
    # Wash trading not established in the recent pool-trade flow.
    underused = data.get("underused_evidence")
    wash = (
        underused.get("wash_tape")
        if isinstance(underused, dict)
        else None
    )
    if (
        isinstance(wash, dict)
        and wash.get("status") == "complete"
        and _r1_fact_counts(facts, "wash_tape", ("OBSERVED",))
    ):
        trades = wash.get("trade_count")
        wallets = wash.get("wallet_count")
        scope = "recent pool-trade flow"
        if isinstance(trades, int) and isinstance(wallets, int):
            scope += f" ({trades} trades from {wallets} wallets)"
        found.append({
            "text": (
                "Wash trading was not established in the recent "
                "pool-trade flow."
            ),
            "scope": scope,
            "evidence_refs": [
                "underused_evidence.wash_tape: wash trading "
                "not established"
            ],
        })
    return found


def _r1_material_unknowns(data: dict, facts: dict) -> list[str]:
    """Material UNKNOWN §10 facts (§4 M2): liquidity_lock and
    deployer_share. When the record carries risk_facts, the
    count follows their classifications; when it predates
    risk_facts, neither fact is established by any structured
    field the builder reads, so both count as unknown."""
    unknown: list[str] = []
    for fact_id in _R1_MATERIAL_FACT_IDS:
        if facts:
            fact = facts.get(fact_id)
            if fact is None or fact.get("classification") == "UNKNOWN":
                unknown.append(fact_id)
        else:
            unknown.append(fact_id)
    return unknown


def _r1_creator_unknown(data: dict, facts: dict) -> bool:
    """Whether the creator holding is unknown: the creator
    lookup did not complete, or the creator_holding fact is
    UNKNOWN. (The creator could hold a Significant share, so
    an unknown creator holding could move the assessment.)"""
    creator = data.get("creator")
    if not isinstance(creator, dict) or creator.get("status") != "complete":
        return True
    if facts:
        fact = facts.get("creator_holding")
        if fact is None or fact.get("classification") == "UNKNOWN":
            return True
    return creator.get("holding") is None


def _r1_confidence(
    *,
    identity_confidence,
    discovered: int,
    measured: int,
    volume_complete: bool,
    has_market: bool,
    material_unknown_count: int,
    m3_questions: list[dict],
) -> dict:
    """Confidence (§7): the minimum of three bands, capped at
    limited by any M3 question. Band edges are PROPOSED (not
    founder-decided); the minimum-of-three structure is fixed.
    Levels are "limited" | "moderate" | "substantial" only."""
    identity_band = {
        "HIGH": "substantial",
        "MEDIUM": "moderate",
    }.get(identity_confidence, "limited")
    if discovered > 0:
        fraction = measured / discovered
        coverage_band = (
            "substantial" if fraction >= 0.8
            else "moderate" if fraction >= 0.2
            else "limited"
        )
        coverage_pct = f"{fraction * 100:.0f}%"
        coverage_text = (
            f"{measured} of {discovered} discovered pools measured "
            f"({coverage_pct}, {coverage_band})"
        )
    else:
        coverage_band = "limited"
        coverage_text = "no pools were discovered (limited)"
    if volume_complete and material_unknown_count == 0:
        completeness_band = "substantial"
        completeness_text = (
            "first-24h volume is complete and no material fact "
            "is unknown (substantial)"
        )
    elif volume_complete or material_unknown_count == 0:
        completeness_band = "moderate"
        if volume_complete:
            completeness_text = (
                "first-24h volume is complete but "
                f"{material_unknown_count} material fact(s) are "
                f"unknown (moderate)"
            )
        elif has_market:
            completeness_text = (
                "first-24h volume is a partial lower bound and no "
                "material fact is unknown (moderate)"
            )
        else:
            completeness_text = (
                "no trading window was measured and no material "
                "fact is unknown (moderate)"
            )
    else:
        completeness_band = "limited"
        if has_market:
            completeness_text = (
                "first-24h volume is a partial lower bound and "
                f"{material_unknown_count} material fact(s) are "
                "unknown (limited)"
            )
        else:
            completeness_text = (
                "no trading window was measured and "
                f"{material_unknown_count} material fact(s) are "
                "unknown (limited)"
            )
    order = {"limited": 0, "moderate": 1, "substantial": 2}
    level = min(
        (identity_band, coverage_band, completeness_band),
        key=lambda band: order[band],
    )
    basis_parts = [
        (
            f"Identity confidence is {identity_confidence}"
            if identity_confidence
            else "Identity confidence is not recorded"
        ) + f" ({identity_band})",
        coverage_text,
        completeness_text,
    ]
    basis = "; ".join(basis_parts) + "."
    if m3_questions:
        level = "limited"
        basis += (
            " Confidence is capped at limited because "
            f"{m3_questions[0]['short']} could change the "
            "assessment."
        )
    return {"level": level, "basis": basis}


def _r1_first_sentence(text: str) -> str:
    """The first sentence of a finding text, without its trailing
    period — for embedding the finding as a clause in the X2
    mixed-evidence sentence."""
    first = text.split(". ")[0].rstrip(".")
    return first


def _r1_derive(
    data: dict,
    *,
    gaps: list[dict],
    discovered: int,
    measured: int,
    market: dict | None,
    usable: list[tuple[dict, dict]],
    not_established: list[str],
) -> dict:
    """The R1 derivation for one report's JSON dict.

    Returns the R1 fields (assessment, direction, stance,
    confidence, severity, reassuring, found_nothing, coverage,
    unresolved) plus internal keys prefixed "_" (finding texts
    and the provisional row, used by conclusion_from_report_data
    to build the summary and why_caution; stripped before the
    object is served)."""
    facts = _r1_risk_facts(data)
    conflicts = _r1_conflicted_pairs(data)
    identity = data.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    identity_confidence = identity.get("confidence")
    volume_complete = bool(
        isinstance(market, dict) and market.get("volume_complete")
    )

    # Severity (§2), in order: Material (A1–A6), Significant
    # (B, then C1), Noting (B, then C1).
    material = _r1_material_findings(data, facts, conflicts)
    concentration = _r1_concentration_findings(data, facts, conflicts)
    flow = _r1_flow_finding(data, facts)
    significant_bc = [
        f for f in concentration if f["severity_class"] == "Significant"
    ]
    if flow is not None and flow["severity_class"] == "Significant":
        significant_bc.append(flow)
    noting = [
        f for f in concentration if f["severity_class"] == "Noting"
    ]
    if flow is not None and flow["severity_class"] == "Noting":
        noting.append(flow)
    severity_all = material + significant_bc + noting
    severity = [
        {
            "finding": f["finding"],
            "severity_class": f["severity_class"],
            "evidence_refs": list(f["evidence_refs"]),
        }
        for f in severity_all
    ]
    reassuring = _r1_reassuring_findings(data, facts, conflicts)
    found_nothing = _r1_found_nothing(data, facts, usable)
    material_unknowns = _r1_material_unknowns(data, facts)
    coverage = {
        "pools_measured": measured,
        "pools_discovered": discovered,
        "volume_complete": volume_complete,
        "material_unknown_count": len(material_unknowns),
    }

    m_count = len(material)
    mechanisms = {f["mechanism"] for f in material}
    s_count = len(significant_bc)
    s_concentration = sum(
        1 for f in significant_bc if f.get("kind") == "B"
    )
    # Row 4's complete-check finding: a Significant finding
    # whose §1 "Counts only when" condition is satisfied, with
    # no conflict on that finding (concentration findings are
    # excluded wholesale by a token_decimals conflict above).
    row4_significant = [
        f for f in significant_bc if f.get("complete")
    ]
    r_count = len(reassuring)

    # C3 gates (row 6). Every D-19-measurable pool measured:
    # usable measured == the count of measurable candidates.
    measurable = sum(
        1
        for p in identity.get("pools") or []
        if isinstance(p, dict) and p.get("measurable_candidate")
    )
    mint_complete = _r1_mint_lookup(data) is not None
    audit = _r1_extensions_audit(data)
    extensions_complete = _r1_extensions_complete(audit)
    material_conflict = any(
        pair in conflicts
        for pair in _R1_MATERIAL_DISAGREEMENT_PAIRS
    )
    c3_gates = (
        m_count == 0
        and s_count == 0
        and r_count >= 1
        and identity_confidence in ("HIGH", "MEDIUM")
        and volume_complete
        and discovered > 0
        and measured / discovered >= _R1_TOP_POOL_FRACTION
        and measured == measurable
        and mint_complete
        and extensions_complete
        and not material_unknowns
        and not material_conflict
    )

    # Decision table (§7, first matching row governs).
    if len(mechanisms) >= 2:
        assessment = "High risk"
        row = 1
    elif m_count == 1 and s_concentration >= 1:
        assessment = "Elevated risk"
        row = 2
    elif m_count == 1:
        assessment = "Caution advised"
        row = 3
    elif (
        m_count == 0
        and row4_significant
        and r_count == 0
    ):
        assessment = "Caution advised"
        row = 4
    elif m_count == 0 and s_count >= 1 and r_count >= 1:
        assessment = "Inconclusive"
        row = 5
    elif c3_gates:
        assessment = _R1_TOP_ASSESSMENT
        row = 6
    else:
        assessment = "Inconclusive"
        row = 7

    # M3 questions (§4): unresolved questions that could move
    # the (provisional) assessment. Material UNKNOWN facts and
    # material conflicts are always M3. Unmeasured pools, a
    # partial volume and identity below HIGH are M3 only while
    # the assessment is Inconclusive — a verified risk finding
    # stands regardless of coverage (C2), and row 6 already
    # passed its gates. An unknown creator holding is M3 while
    # the assessment is Inconclusive or the top assessment
    # (a Significant creator holding would block row 6).
    m3: list[dict] = []
    for fact_id in material_unknowns:
        if fact_id == "liquidity_lock":
            m3.append({
                "question": (
                    "Liquidity lock status — no liquidity-lock "
                    "check runs in this check, so whether the "
                    "pool's LP tokens are locked or burned is "
                    "unknown"
                ),
                "short": "the liquidity-lock status",
            })
        else:
            m3.append({
                "question": (
                    "Deployer's total share of supply — no "
                    "multi-wallet attribution source is wired "
                    "into this check, so the deployer's total "
                    "share is unknown"
                ),
                "short": "the deployer's total share of supply",
            })
    for pair_id, record in conflicts.items():
        if pair_id in _R1_MATERIAL_DISAGREEMENT_PAIRS:
            m3.append({
                "question": (
                    f"Disagreement on {record.get('subject') or pair_id} "
                    "— two sources measured different values, so "
                    "the fact is treated as unknown"
                ),
                "short": (
                    f"the disagreement on "
                    f"{record.get('subject') or pair_id}"
                ),
            })
    if assessment == "Inconclusive":
        if measured < discovered:
            m3.append({
                "question": (
                    f"liquidity in the other {discovered - measured} "
                    "discovered pools"
                    if discovered - measured != 1
                    else "liquidity in the other discovered pool"
                ),
                "short": (
                    f"liquidity in the other {discovered - measured} "
                    "pools"
                    if discovered - measured != 1
                    else "liquidity in the other pool"
                ),
            })
        if isinstance(market, dict) and not volume_complete:
            m3.append({
                "question": "the true first-24h trading total",
                "short": "the true first-24h trading total",
            })
        if identity_confidence != "HIGH":
            m3.append({
                "question": "full attestation of the token's identity",
                "short": "full attestation of the token's identity",
            })
    if assessment in ("Inconclusive", _R1_TOP_ASSESSMENT):
        if _r1_creator_unknown(data, facts):
            m3.append({
                "question": "who holds this token",
                "short": "who holds this token",
            })

    confidence = _r1_confidence(
        identity_confidence=identity_confidence,
        discovered=discovered,
        measured=measured,
        volume_complete=volume_complete,
        has_market=isinstance(market, dict),
        material_unknown_count=len(material_unknowns),
        m3_questions=m3,
    )

    # The builder refuses the top assessment at limited
    # confidence (C3 gates imply at least moderate; if a future
    # change ever allowed it, this rule blocks it).
    if assessment == _R1_TOP_ASSESSMENT and confidence["level"] == "limited":
        assessment = "Inconclusive"
        row = 7
        confidence["basis"] += (
            " The top assessment is not emitted at limited "
            "confidence, so the assessment falls back to "
            "Inconclusive."
        )

    # Direction (§7, extended D4): risk-side evidence is any
    # Class A Material finding or any Significant Class B
    # concentration or Class C1 flow finding; reassuring
    # evidence is the §5 left column.
    risk_side = bool(material or significant_bc)
    reassuring_side = r_count >= 1
    if risk_side and not reassuring_side:
        direction = "towards_risk"
    elif reassuring_side and not risk_side:
        direction = "away_from_identified_risk"
    else:
        direction = "not_established"

    # Stance (§7 fixed table + Q7 governing rule: never
    # stronger than the assessment and its confidence justify).
    # The driving findings name every finding the assessment
    # rests on: a Material finding corroborated by Significant
    # concentration (row 2) must name the concentration too —
    # the stance basis omitting it was a recorded mismatch
    # (11 Dec 2026 validation).
    driving = material + significant_bc
    driving_texts = [f["text"] for f in driving]
    driving_labels = [f["finding"] for f in driving]
    if assessment == "High risk":
        stance = (
            "Avoid this token. The verified findings support "
            "avoiding it."
        )
    elif assessment == "Elevated risk":
        stance = (
            "Exercise strong caution. Do not treat this as a "
            "routine token."
        )
    elif assessment == "Caution advised":
        reason = driving_texts[0] if driving_texts else ""
        stance = f"Exercise caution. {reason}" if reason else (
            "Exercise caution."
        )
    elif assessment == _R1_TOP_ASSESSMENT:
        unmeasured = discovered - measured
        scope_parts = []
        if unmeasured > 0:
            scope_parts.append(
                f"{unmeasured} of {discovered} pools were not measured"
            )
        scope_parts.append(
            "the checks completed cover only what they measured"
        )
        stance = (
            "No major risks were identified within the checks "
            "completed. This is not a safety claim: "
            + "; ".join(scope_parts) + "."
        )
    else:
        # L1 wording, retained verbatim (lowercase, no trailing
        # period — the founder-approved D0 content).
        stance = (
            "insufficient information to make a reliable assessment"
        )
    if (
        assessment in ("High risk", "Elevated risk", "Caution advised")
        and confidence["level"] == "limited"
    ):
        first_m3 = m3[0]["short"] if m3 else "an open question"
        stance += (
            " Treat this as a warning based on "
            + (
                ", ".join(driving_labels)
                if driving_labels
                else "the findings above"
            )
            + ", not a final verdict — "
            + first_m3
            + " could change it."
        )

    # Unresolved (§4 M5): M3 questions first (each with the M3
    # sentence), then the remaining L1 not_established phrases
    # in order, deduplicated.
    unresolved: list[str] = []
    for item in m3:
        text = f"{item['question']}. {_R1_M3_SENTENCE}"
        if text not in unresolved:
            unresolved.append(text)
    for phrase in not_established:
        if phrase in unresolved:
            continue
        if any(
            phrase == item["question"] for item in m3
        ):
            continue
        unresolved.append(phrase)
    # A disagreement on a non-material fact is still an
    # unresolved question (§4 M4: the conflicted fact is
    # treated as unknown), listed after the M3 questions
    # without the M3 sentence.
    for pair_id, record in conflicts.items():
        if pair_id in _R1_MATERIAL_DISAGREEMENT_PAIRS:
            continue
        text = (
            f"Disagreement on {record.get('subject') or pair_id} "
            "— two sources measured different values, so the "
            "fact is treated as unknown"
        )
        if text not in unresolved:
            unresolved.append(text)

    # Summary-extra sentences: the direction/disagreement
    # explanation, carried in the summary (the lead paragraph)
    # so the conclusion object itself states why direction and
    # assessment differ, never silently (§6 X5, §7 row-4 rule).
    summary_extra = ""
    if row == 5:
        # X2: mixed Significant-only + reassuring -> the risk
        # finding is shown beside the reassurance, with its
        # limitations, not hidden because the assessment stays
        # Inconclusive.
        risk_text = (
            _r1_first_sentence(driving_texts[0]) if driving_texts else ""
        )
        reassuring_text = "; ".join(
            r["text"].rstrip(".") for r in reassuring
        )
        clauses: list[str] = []
        if measured < discovered:
            verb = "was" if measured == 1 else "were"
            clauses.append(
                f"only {measured} of {discovered} pools {verb} measured"
            )
        if "liquidity_lock" in material_unknowns:
            clauses.append("the liquidity-lock status is unknown")
        if "deployer_share" in material_unknowns:
            clauses.append(
                "the deployer's total share of supply is unknown"
            )
        extra = (
            "The evidence points in different directions — "
            f"{risk_text} — while {reassuring_text}"
        )
        if clauses:
            if len(clauses) == 1:
                extra += " — and " + clauses[0]
            else:
                extra += (
                    " — and "
                    + ", ".join(clauses[:-1])
                    + ", and "
                    + clauses[-1]
                )
        extra += (
            ", so neither side supports a reliable overall "
            "assessment."
        )
        if flow is not None and flow["severity_class"] == "Significant":
            # X2: the flow limitation travels with the finding
            # into the conclusion summary, not only the risk
            # fact (recorded mismatch, JOB 11 Dec 2026).
            extra += (
                " The outflow totals carry no time window: the "
                "source states no time window for these totals, "
                "so they do not establish when the outflow "
                "happened or that any trader has exited."
            )
        summary_extra = extra
    elif assessment == "Inconclusive" and direction in (
        "towards_risk",
        "away_from_identified_risk",
    ):
        # X5: the direction leans while the assessment stays
        # Inconclusive — name the finding behind the lean and
        # the reason the assessment does not follow it.
        lean_text = (
            driving_texts[0]
            if direction == "towards_risk" and driving_texts
            else reassuring[0]["text"]
            if reassuring
            else ""
        )
        lean_text = lean_text[:1].lower() + lean_text[1:] if lean_text else ""
        blockers: list[str] = []
        if measured < discovered:
            blockers.append(
                f"only {measured} of {discovered} pools were measured"
            )
        if isinstance(market, dict) and not volume_complete:
            blockers.append("the first-24h volume is partial")
        if material_unknowns:
            blockers.append(
                f"{len(material_unknowns)} material fact(s) are unknown"
            )
        if identity_confidence != "HIGH":
            blockers.append(
                "identity confidence is "
                f"{identity_confidence or 'not recorded'}"
            )
        reason = (
            "; ".join(blockers)
            if blockers
            else "the evidence does not support a stronger assessment"
        )
        lean_word = (
            "towards risk"
            if direction == "towards_risk"
            else "away from the identified risk"
        )
        summary_extra = (
            f"The evidence leans {lean_word} because {lean_text} "
            "But the assessment stays Inconclusive because "
            f"{reason}."
        )
    elif material and reassuring:
        # X3: a risk assessment stands beside reassurance; the
        # mix is disclosed, never cancelled.
        summary_extra = (
            "These reassuring findings do not cancel the findings "
            "above, because they concern different mechanisms."
        )

    return {
        "assessment": assessment,
        "direction": direction,
        "stance": stance,
        "confidence": confidence,
        "severity": severity,
        "reassuring": reassuring,
        "found_nothing": found_nothing,
        "coverage": coverage,
        "unresolved": unresolved,
        "reasons": [
            {
                "title": gap["title"],
                "detail": gap["detail"],
                "evidence_refs": list(gap["evidence_refs"]),
            }
            for gap in gaps[:3]
        ],
        "_row": row,
        "_summary_extra": summary_extra,
        "_driving_texts": driving_texts,
        "_material_unknowns": material_unknowns,
    }


def conclusion_from_report_data(data: dict) -> dict:
    """Build the conclusion object for one report's JSON dict.

    The JSON contract (R1, founder D1 — the L1 spine extended;
    field names are stable):

    - ``assessment`` (str): one of the five R1 assessments
      (``Inconclusive`` / ``Caution advised`` / ``Elevated risk`` /
      ``High risk`` / ``No major risks identified within the checks
      completed``), derived by the §7 decision table from the
      severity of the verified findings. No score, no tier.
    - ``direction`` (str): one of ``towards_risk`` /
      ``away_from_identified_risk`` / ``not_established`` — the
      extended D4 direction (§7), subsumed into this one unified
      conclusion object. No separate ``lean`` key is served.
    - ``summary`` (str): one plain-English paragraph — assessment,
      what was established, what could not be established, and the
      stance. The lead paragraph the frontend renders first. When
      the direction and the assessment disagree, the summary
      carries the explanatory sentence (§6 X5, §7 row-4 rule).
    - ``stance`` (str): the §7 fixed-table stance for the
      assessment and confidence, never stronger than they justify.
    - ``confidence`` (dict): ``level`` ("limited" | "moderate" |
      "substantial") and ``basis`` (plain-English inputs it was
      derived from: identity confidence, pool coverage, check
      completeness, and any M3 cap). Confidence is confidence in
      the assessment's evidential basis, NOT confidence that the
      token is safe or dangerous.
    - ``meaning`` (dict): ``established`` (list of plain-English
      established facts), ``not_established`` (list of short
      what-could-not-be-established phrases), ``why_caution`` (one
      plain-English paragraph: why caution is warranted — for a
      risk assessment, the driving findings; for Inconclusive,
      the L1 gaps construction, retained).
    - ``reasons`` (list): top 3 gaps by materiality, each
      {"title", "detail", "evidence_refs"} — as L1.
    - ``severity`` (list): Classes A–C findings, each
      {"finding", "severity_class", "evidence_refs"}.
    - ``reassuring`` (list): §5 left-column findings, each
      {"text", "evidence_refs"}.
    - ``found_nothing`` (list): §5 middle-column checks, each
      {"text", "scope", "evidence_refs"}.
    - ``coverage`` (dict): ``pools_measured``,
      ``pools_discovered``, ``volume_complete``,
      ``material_unknown_count``.
    - ``unresolved`` (list): unresolved questions, M3 questions
      first (§4 M5), each M3 question carrying "Answering this
      could change the assessment."

    Derived ONLY from the dict's own fields — verdict,
    verdict_reason, identity (confidence, pools), market, liquidity
    observations, holder census, largest accounts, owner scan,
    transfer trace, degraded mode, errors, solana_mint,
    underused_evidence, risk_facts, disagreements, creator,
    originality. Missing keys (records predating a field) are
    treated exactly as build_report treats a lookup that did not
    run: the fact is unknown, never assumed. No risk tier, no
    score, no recommendation, no invented fact. The verdict is
    untouched.
    """
    if not isinstance(data, dict):
        data = {}
    verdict = data.get("verdict")
    verdict_reason = (data.get("verdict_reason") or "").strip()
    identity = data.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    name = identity.get("name")
    symbol = identity.get("symbol")
    confidence = identity.get("confidence")
    if name and symbol and symbol != name:
        label = f"{name} ({symbol})"
    else:
        label = name or symbol or "this token"
    usable, discovered, measured = _conclusion_usable_measurements(data)
    market = _conclusion_market(data, usable)
    gaps = _collect_conclusion_gaps(
        data,
        usable=usable,
        discovered=discovered,
        measured=measured,
        market=market,
    )
    insufficient = verdict == INSUFFICIENT_EVIDENCE or not verdict

    # What was established — only what the data actually establishes.
    established: list[str] = []
    if confidence and confidence != "UNRESOLVED":
        established.append(f"{label} was identified at {confidence} confidence.")
    if discovered > 0:
        established.append(
            f"{discovered} pool{'s' if discovered != 1 else ''} "
            f"{'were' if discovered != 1 else 'was'} discovered where "
            f"this token trades; {measured} "
            f"{'was' if measured == 1 else 'were'} measured."
        )
    if usable:
        obs, pool = usable[0]
        venue = _conclusion_venue(pool.get("program"))
        figure = _fmt_usd(obs.get("boundary_liquidity_usd"))
        horizon = _conclusion_parse_iso(obs.get("horizon_iso"))
        created = _conclusion_parse_iso(pool.get("pool_created_at"))
        if (
            horizon is not None
            and created is not None
            # Pool creation is recorded to the second, but a
            # minute-truncated creation time would read up to a
            # minute short of 24h; that is still T = creation+24h.
            and abs((horizon - created) - timedelta(hours=24))
            <= timedelta(seconds=60)
        ):
            horizon_phrase = (
                "24 hours after creation "
                f"({_fmt_iso_seconds(obs.get('horizon_iso'))})"
            )
        elif horizon is not None:
            horizon_phrase = f"at {_fmt_iso_seconds(obs.get('horizon_iso'))}"
        else:
            horizon_phrase = "at the measurement horizon"
        established.append(
            f"One {venue} pool "
            f"({_conclusion_short_address(obs.get('pool'))}) held "
            f"{figure} in liquidity {horizon_phrase}, measured "
            f"{obs.get('classification')}."
        )
    if isinstance(market, dict) and market.get("volume_usd") is not None:
        figure = _fmt_usd(market.get("volume_usd"))
        trades = market.get("trade_count")
        trades_clause = (
            f" across {trades} trades" if isinstance(trades, int) else ""
        )
        window = _conclusion_window_label(market)
        if market.get("volume_complete"):
            established.append(
                f"In the {window}, {figure} changed hands"
                f"{trades_clause}, and the count is complete."
            )
        else:
            established.append(
                f"In the {window}, at least {figure} changed hands"
                f"{trades_clause} — a partial count, so the true "
                "total is higher."
            )

    # What could not be established — the gaps' short phrases, in
    # priority order, deduplicated.
    not_established: list[str] = []
    for gap in gaps:
        for phrase in gap["unknowns"]:
            if phrase not in not_established:
                not_established.append(phrase)

    # R1 derivation (§7 decision table, direction, stance,
    # confidence, severity, reassuring, found-nothing, coverage,
    # unresolved). The L1 gaps above are its unresolved-question
    # source (§4 M5) and its reasons.
    r1 = _r1_derive(
        data,
        gaps=gaps,
        discovered=discovered,
        measured=measured,
        market=market,
        usable=usable,
        not_established=not_established,
    )
    assessment = r1["assessment"]
    if assessment in ("High risk", "Elevated risk", "Caution advised"):
        # Wording must not contradict the assessment (recorded
        # mismatch, 11 Dec 2026 validation): beside a risk
        # assessment, "a reliable overall assessment" in
        # not_established and an "Insufficient evidence" reason
        # read as the conclusion denying itself. The verdict
        # stays INSUFFICIENT EVIDENCE where it is — that verdict
        # concerns the liquidity measurement, and there is no
        # verdict gate — so it is framed as the liquidity
        # verdict, and the assessment rests on the verified
        # findings. The remaining not_established phrases still
        # name every open gap.
        not_established = [
            phrase for phrase in not_established
            if phrase != "a reliable overall assessment"
        ]
        r1["unresolved"] = [
            item for item in r1["unresolved"]
            if item != "a reliable overall assessment"
        ]
        for reason in r1["reasons"]:
            if reason["title"] == "Insufficient evidence":
                reason["title"] = "Liquidity evidence is incomplete"
                reason["detail"] = (
                    "The liquidity verdict is INSUFFICIENT "
                    f"EVIDENCE: {reason['detail']} That verdict "
                    "concerns the liquidity measurement; the "
                    f"{assessment} assessment rests on the "
                    "verified findings, and no verdict gate "
                    "applies."
                )
    driving_texts = r1.pop("_driving_texts")
    summary_extra = r1.pop("_summary_extra")
    r1.pop("_row")
    r1.pop("_material_unknowns")

    # Why caution is warranted. For Inconclusive the L1
    # construction is retained verbatim (verdict reason when the
    # verdict is INSUFFICIENT EVIDENCE, else the top gaps'
    # details, always closed by the same sentence). For a risk
    # assessment the driving findings are the reason caution is
    # warranted — the gaps can refine it but do not cancel the
    # verified findings. For the top assessment the completed
    # reassuring checks and the coverage are the reason.
    if assessment == "Inconclusive":
        if insufficient:
            reason = verdict_reason or (
                "The report carries no verdict, so no overall assessment "
                "can be drawn from it."
            )
            why_caution = (
                _conclusion_ensure_period(reason)
                + " With this unresolved, the available evidence cannot "
                "support a reliable overall assessment."
            )
        else:
            top_details = [
                _conclusion_ensure_period(g["detail"]) for g in gaps[:3]
            ]
            if top_details:
                why_caution = (
                    " ".join(top_details)
                    + " With those questions open, the available evidence "
                    "cannot support a reliable overall assessment."
                )
            else:
                why_caution = (
                    "The checks that ran establish what they measured "
                    "and nothing beyond them, so the available evidence "
                    "cannot support a reliable overall assessment on "
                    "its own."
                )
    elif assessment == _R1_TOP_ASSESSMENT:
        reassuring_text = " ".join(
            _conclusion_ensure_period(r["text"])
            for r in r1["reassuring"]
        )
        why_caution = (
            "No Material or Significant finding was recorded. "
            + reassuring_text
            + f" {measured} of {discovered} discovered pools were "
            "measured and the first-24h volume is complete. With "
            "those checks complete, no major risks were identified "
            "within the checks completed — this is not a safety claim."
        )
    else:
        finding_sentences = " ".join(
            _conclusion_ensure_period(t) for t in driving_texts
        )
        if insufficient:
            reason = verdict_reason or ""
            prefix = (
                "The liquidity verdict is INSUFFICIENT EVIDENCE: "
                + _conclusion_ensure_period(reason) + " "
                if reason
                else ""
            )
        else:
            prefix = ""
        # A gap detail that repeats the verdict reason or a driving
        # finding sentence verbatim is dropped (V2, CASH
        # dc5def94: the 0-pool verdict reason and the liquidity
        # gap's detail are the same sentence — served twice in
        # the summary before this dedup). Order is preserved.
        seen_sentences = set()
        if prefix:
            seen_sentences.add(_conclusion_ensure_period(reason))
        for t in driving_texts:
            seen_sentences.add(_conclusion_ensure_period(t))
        gap_details = " ".join(
            _conclusion_ensure_period(g["detail"])
            for g in gaps[:3]
            if _conclusion_ensure_period(g["detail"])
            not in seen_sentences
        )
        why_caution = (
            prefix
            + finding_sentences
            + (
                " " + gap_details
                if gap_details
                else ""
            )
            + " The assessment rests on those verified findings."
        )

    # Lead paragraph — the established facts, then why caution is
    # warranted. For an INSUFFICIENT EVIDENCE verdict the reason
    # already carries the facts, so it stands alone. The
    # direction/disagreement explanation (§6 X5, §7) is appended
    # when one exists, so the conclusion object itself states why
    # direction and assessment differ, never silently.
    if insufficient:
        summary = f"Assessment: {assessment}. {why_caution}"
    else:
        summary = (
            f"Assessment: {assessment}. "
            + (
                " ".join(
                    _conclusion_ensure_period(s) for s in established
                )
                + " "
                if established
                else ""
            )
            + why_caution
        )
    if summary_extra:
        summary += " " + summary_extra

    return {
        "assessment": r1["assessment"],
        "direction": r1["direction"],
        "summary": summary,
        "stance": r1["stance"],
        "confidence": r1["confidence"],
        "severity": r1["severity"],
        "reassuring": r1["reassuring"],
        "found_nothing": r1["found_nothing"],
        "coverage": r1["coverage"],
        "unresolved": r1["unresolved"],
        "meaning": {
            "established": established,
            "not_established": not_established,
            "why_caution": why_caution,
        },
        "reasons": r1["reasons"],
    }


# ---------------------------------------------------------------------------
# Serve-time R1 re-derivation (V4 remedy (a), 11 Dec 2026).
#
# Records completed before R1 carry a pre-R1 (D4-lean) stored
# conclusion; the live serve path derives the R1 conclusion from
# the stored report dict instead, copy-on-write — the stored
# record is never rewritten, the verdict is untouched (the
# builder never reads it into the conclusion), and no new
# investigation runs, so this costs zero CoinGecko calls.
#
# The one subtlety is the liquidity lock. R1's builder reads the
# lock ONLY through the report's ``risk_facts`` list
# (:func:`_r1_material_unknowns`): a lock the stored risk_facts
# still call UNKNOWN is listed as unknown even when the report's
# own ``liquidity_lock`` record determines a pool — the
# contradiction the R4 fix lane repairs for stored conclusions
# (§10 lock OBSERVED, stored conclusion lists lock-unknown).
# The serve-time view below therefore corrects a stale/missing
# lock risk_fact from the lock record before deriving, using the
# same determination rule §7 and :func:`_build_risk_facts` use
# (at least one pool ``locked`` / ``unlocked``) and the same
# OBSERVED wording :func:`_build_risk_facts` emits, so a
# re-derived conclusion never reintroduces the lock-unknown
# phrase for a lock-determined record. When the risk_facts
# already agree with the lock record, the view is the report
# as stored — this correction changes nothing for a fresh
# build, and the R1 builder itself is untouched.
# ---------------------------------------------------------------------------


def is_pre_r1_conclusion(conclusion) -> bool:
    """Whether a stored conclusion is pre-R1 shaped (D4 lean).

    Pre-R1 conclusions carry a ``lean`` object and no
    ``direction`` key; R1 conclusions carry ``direction`` and no
    ``lean``. Anything else — R1-shaped, a marker, a malformed
    value — is NOT pre-R1 and serves as-is, so the R4
    contradiction correction keeps its own cases (an R1-shaped
    stored conclusion that still contradicts the lock record).
    """
    return (
        isinstance(conclusion, dict)
        and "lean" in conclusion
        and "direction" not in conclusion
    )


def report_lock_is_determined(report: dict) -> bool:
    """Whether the report's liquidity-lock record determines at
    least one pool (LOCKED / UNLOCKED).

    The same rule §7 and :func:`_build_risk_facts` use: a pool
    counts as determined exactly when its status is ``locked``
    or ``unlocked``. ``unresolved`` pools, a failed / unattempted
    check, and a missing lock record are all undetermined — the
    lock-unknown phrase stays correct for those records.
    """
    if not isinstance(report, dict):
        return False
    lock = report.get("liquidity_lock")
    if not isinstance(lock, dict):
        return False
    pools = lock.get("pools") or []
    return any(
        isinstance(pool, dict)
        and pool.get("status") in ("locked", "unlocked")
        for pool in pools
    )


def _serve_time_lock_fact(report: dict) -> dict | None:
    """The OBSERVED liquidity_lock risk fact rebuilt from the
    report's own lock record, or None when the lock is not
    determined.

    Wording mirrors :func:`_build_risk_facts` exactly (per-pool
    ``Locked`` / ``Unlocked`` / ``Unresolved`` values with
    reasons, the joined evidence with observation time, the
    locked / unlocked / unresolved ``means`` clauses, and the
    locker-registry ``does_not_establish`` limitation), so the
    rebuilt fact says what the engine would have said had the
    stored risk_facts been built with the lock record.
    """
    if not report_lock_is_determined(report):
        return None
    lock = report["liquidity_lock"]
    pools = lock.get("pools") or []
    generated_at = (
        report.get("generated_at_utc")
        or lock.get("observed_at_utc")
        or ""
    )
    value_parts = []
    for pool in pools:
        pool_status = pool.get("status")
        word = (
            "Locked" if pool_status == "locked"
            else "Unlocked" if pool_status == "unlocked"
            else "Unresolved"
        )
        pool_reason = pool.get("reason") or "no reason recorded"
        value_parts.append(
            f"{word} — pool `{pool.get('pool')}` "
            f"({pool.get('dex') or 'unknown program'}): "
            f"{pool_reason}"
        )
    evidence_parts: list[str] = []
    for pool in pools:
        for ref in pool.get("evidence") or []:
            if ref not in evidence_parts:
                evidence_parts.append(ref)
    lock_observed = lock.get("observed_at_utc") or generated_at
    means_parts = []
    if any(p.get("status") == "locked" for p in pools):
        means_parts.append(
            "Where locked, no holder can remove the liquidity: "
            "every LP token has been burned."
        )
    if any(p.get("status") == "unlocked" for p in pools):
        means_parts.append(
            "Where unlocked, the LP tokens are in circulation: "
            "the holders named can burn LP tokens to withdraw "
            "liquidity."
        )
    if any(p.get("status") == "unresolved" for p in pools):
        means_parts.append(
            "For the unresolved pool(s), nothing is established "
            "about lock status."
        )
    return _risk_fact(
        fact_id="liquidity_lock",
        subject="Liquidity lock status",
        classification="OBSERVED",
        value="; ".join(value_parts),
        evidence=(
            "; ".join(evidence_parts)
            + f" (observed {lock_observed})"
            if evidence_parts
            else "Liquidity-lock check for this mint "
                 f"(observed {lock_observed})"
        ),
        observed_at=generated_at,
        means=" ".join(means_parts),
        does_not_establish=(
            "No recognized locker-program registry is consulted "
            "in this check: an LP holder that is a locker "
            "program is reported as a holder, not as a lock. "
            "This covers only the pools in the check (Raydium "
            "AMM V4 + PumpSwap on the owner-scan path); a pool "
            "on any other program, or missing from the list, "
            "is not determined by this check. A locked LP mint "
            "does not establish the token is safe — it "
            "establishes only that liquidity cannot be removed "
            "by burning LP tokens. Lock status is a snapshot "
            "at the observation time."
        ),
    )


def serve_time_report_view(report: dict) -> dict:
    """A serve-time view of a stored report dict for re-derivation.

    A shallow copy; the stored report — and its ``risk_facts``
    list — is never mutated. The single correction: when the
    lock record determines a pool but the stored ``risk_facts``
    are missing or still call the lock UNKNOWN, the lock fact
    is rebuilt from the lock record (OBSERVED). Every other
    record serves its report as stored, so a re-derivation from
    this view agrees with a fresh build wherever the stored
    risk_facts already agree with the lock record.
    """
    view = dict(report)
    lock_fact = _serve_time_lock_fact(report)
    if lock_fact is None:
        return view
    facts = report.get("risk_facts")
    if isinstance(facts, list):
        existing = next(
            (
                fact
                for fact in facts
                if isinstance(fact, dict)
                and fact.get("id") == "liquidity_lock"
            ),
            None,
        )
        if existing is not None and existing.get("classification") != "UNKNOWN":
            return view
        if existing is not None:
            view["risk_facts"] = [
                lock_fact
                if isinstance(fact, dict)
                and fact.get("id") == "liquidity_lock"
                else fact
                for fact in facts
            ]
        else:
            view["risk_facts"] = [*facts, lock_fact]
    else:
        view["risk_facts"] = [lock_fact]
    return view


def rederive_conclusion_for_serve(report: dict) -> dict:
    """Re-derive a stored report's conclusion with R1 at serve time.

    Derives from the serve-time view (see
    :func:`serve_time_report_view`), so a lock-determined record
    never re-serves the lock-unknown phrase. The stored report
    dict is not mutated; the verdict is untouched.
    """
    return conclusion_from_report_data(serve_time_report_view(report))


def serve_time_concentration_view(report: dict) -> dict:
    """A serve-time view with vault labelling/concentration current.

    Copy-on-write: the stored report is never mutated. Census
    distribution entries whose owner is a discovered pool (any
    quote asset) gain their pool-vault label, the census gains
    the vault-excluded top-10 figure and labelled vault share
    (founder ruling 11 Dec 2026), and largest accounts that are
    pool vaults gain their label. The census distribution itself
    — vaults labelled and visible, top-10/25/50/100 census
    shares — is unchanged. The largest_accounts risk_fact gains
    the same vault-excluded concentration sentence a fresh
    build appends to its meaning, so the served fact cannot
    contradict the served conclusion (D2, 11 Dec 2026). A
    record with no provable vault-excluded figure serves as
    stored.
    """
    if not isinstance(report, dict):
        return report
    figures = _concentration_figures(report)
    if figures is None:
        return report
    pool_addresses = _pool_addresses_from_report(report)
    vault_accounts = _vault_account_addresses(report)
    view = dict(report)
    census = dict(report["holder_census"])
    distribution = []
    for entry in census.get("distribution") or []:
        if isinstance(entry, dict) and _distribution_is_vault(
            entry, pool_addresses
        ) and not entry.get("is_pool_vault"):
            entry = {
                **entry,
                "is_pool_vault": True,
                "vault_label": (
                    "pool vault of discovered pool "
                    f"`{entry.get('owner')}`"
                ),
            }
        distribution.append(entry)
    census["distribution"] = distribution
    census["top_10_non_vault_share_pct"] = figures[
        "top_10_non_vault_share_pct"
    ]
    census["pool_vault_share_pct"] = figures["pool_vault_share_pct"]
    census["labelled_pool_vault_owner_count"] = figures[
        "labelled_pool_vault_owner_count"
    ]
    view["holder_census"] = census
    largest = report.get("largest_accounts")
    if isinstance(largest, dict) and isinstance(
        largest.get("accounts"), list
    ):
        accounts = []
        changed = False
        # Owner lookup for the label wording.
        account_owner = {}
        for entry in distribution:
            if isinstance(entry, dict) and entry.get("is_pool_vault"):
                for address in entry.get("account_addresses") or []:
                    account_owner[address] = entry.get("owner")
        for account in largest["accounts"]:
            if (
                isinstance(account, dict)
                and not account.get("is_pool_vault")
                and account.get("address") in vault_accounts
            ):
                owner = account_owner.get(account.get("address"))
                account = {
                    **account,
                    "is_pool_vault": True,
                    "vault_label": (
                        f"pool vault of discovered pool `{owner}`"
                        if owner
                        else "pool vault"
                    ),
                }
                changed = True
            accounts.append(account)
        if changed:
            view["largest_accounts"] = {
                **largest, "accounts": accounts,
            }
    # D2: mirror the fresh-build risk_fact wording. A stored
    # fact built before the ruling states the vault-inclusive
    # distribution with no vault-excluded figure beside it,
    # contradicting the corrected conclusion in the same
    # payload; append the fresh-build sentence copy-on-write.
    sentence = _non_vault_concentration_sentence(census)
    facts = report.get("risk_facts")
    if sentence and isinstance(facts, list):
        corrected = []
        changed = False
        for fact in facts:
            if (
                isinstance(fact, dict)
                and fact.get("id") == "largest_accounts"
                and isinstance(fact.get("means"), str)
                and "The full distribution: the top 10 holders "
                "hold" in fact["means"]
                and sentence.strip() not in fact["means"]
            ):
                fact = {**fact, "means": fact["means"] + sentence}
                changed = True
            corrected.append(fact)
        if changed:
            view["risk_facts"] = corrected
    return view


def serve_time_markdown_view(markdown, report: dict):
    """A serve-time view of stored report Markdown (D2).

    Copy-on-write: the stored Markdown is never rewritten.
    Mirrors fresh-build wording where the stored text predates
    the vault ruling: the distribution line and the
    largest_accounts "What this means" line gain the
    vault-excluded concentration sentence, the adversarial
    concentration finding line is restated with the
    vault-excluded figure (or, when that figure is unprovable,
    honestly as recorded — D1), and pool-vault owner/account
    lines gain their label. Text already carrying the current
    wording serves unchanged.
    """
    if not isinstance(markdown, str) or not markdown:
        return markdown
    if not isinstance(report, dict):
        return markdown
    census = report.get("holder_census")
    if not isinstance(census, dict) or census.get("status") != "complete":
        return markdown
    figures = _concentration_figures(report)
    sentence = ""
    if figures is not None:
        sentence = _non_vault_concentration_sentence({
            **census,
            "top_10_non_vault_share_pct": figures[
                "top_10_non_vault_share_pct"
            ],
            "pool_vault_share_pct": figures["pool_vault_share_pct"],
            "labelled_pool_vault_owner_count": figures[
                "labelled_pool_vault_owner_count"
            ],
        })
    # Vault labels for owner/account lines, as a fresh build
    # renders them.
    pool_addresses = _pool_addresses_from_report(report)
    vault_labels: dict[str, str] = {}
    for entry in census.get("distribution") or []:
        if isinstance(entry, dict) and _distribution_is_vault(
            entry, pool_addresses
        ):
            label = entry.get("vault_label") or (
                "pool vault of discovered pool "
                f"`{entry.get('owner')}`"
            )
            if isinstance(entry.get("owner"), str):
                vault_labels[entry["owner"]] = label
            for address in entry.get("account_addresses") or []:
                if isinstance(address, str):
                    vault_labels[address] = label
    largest = report.get("largest_accounts")
    if isinstance(largest, dict):
        for account in largest.get("accounts") or []:
            if (
                isinstance(account, dict)
                and account.get("is_pool_vault")
                and isinstance(account.get("address"), str)
            ):
                vault_labels.setdefault(
                    account["address"],
                    account.get("vault_label") or "pool vault",
                )
    holder_count = census.get("holder_count")
    observed = census.get("observed_at_utc") or "time not recorded"
    finding_line = None
    if figures is not None:
        vault_pct = figures["pool_vault_share_pct"]
        vault_count = figures["labelled_pool_vault_owner_count"]
        finding_line = (
            "- Finding: Top-10 non-vault holders hold "
            f"{figures['top_10_non_vault_share_pct']:.2f}% of "
            f"supply across {holder_count} holders (completed "
            f"census, observed {observed}). Labelled pool "
            "vaults are excluded from this figure"
            + (
                f"; labelled pool vaults in the census "
                f"distribution hold {vault_pct:.2f}% of supply "
                f"across {vault_count} vault owner(s) and "
                "remain labelled in the census."
                if vault_count
                else "; no labelled pool vault appears in the "
                "census distribution."
            )
        )
    elif isinstance(census.get("top_10_share_pct"), (int, float)):
        finding_line = (
            "- Finding: Top-10 holders hold "
            f"{census['top_10_share_pct']:.2f}% of supply as "
            "recorded (labelled pool vaults not excluded) "
            f"across {holder_count} holders (completed census, "
            f"observed {observed}). This record's census "
            "distribution cannot prove the vault-excluded "
            "figure, so this figure does not establish holder "
            "concentration."
        )
    lines = []
    for line in markdown.split("\n"):
        if sentence and sentence.strip() not in line and (
            line.startswith(
                "- Distribution of supply (holder census): "
                "the top 10 holders hold"
            )
            or (
                line.startswith("- What this means:")
                and "The full distribution: the top 10 holders "
                "hold" in line
            )
        ):
            line = line + sentence
        elif finding_line is not None and re.fullmatch(
            r"- Finding: Top-10 holders hold [0-9.]+% of supply "
            r"across .* holders \(completed census, observed "
            r".*\)\.",
            line,
        ):
            line = finding_line
        else:
            match = re.fullmatch(
                r"(\s*- #[0-9]+ `([^`]+)`: .* raw units "
                r"\([0-9.]+% of supply\))",
                line,
            )
            if (
                match
                and match.group(2) in vault_labels
                and "pool vault" not in line
            ):
                line = (
                    line + f" — {vault_labels[match.group(2)]}"
                )
        lines.append(line)
    return "\n".join(lines)


def stored_conclusion_superseded(report: dict) -> bool:
    """Whether a stored R1 conclusion no longer matches its own
    evidence under the current builder.

    The vault-concentration ruling (11 Dec 2026) and its wording
    fixes change what the builder derives from a stored record:
    a conclusion carrying a vault-inclusive top-10 figure, a
    pool vault named as the largest non-vault account, a stance
    basis omitting corroborating concentration, or meaning text
    contradicting its assessment is superseded by the
    re-derivation. Comparison is on the material fields only
    (assessment, direction, stance, severity findings, meaning
    not_established, reason titles); a stored conclusion that
    already matches serves verbatim. The stored record is never
    rewritten — this only decides what is served.
    """
    if not isinstance(report, dict):
        return False
    stored = report.get("conclusion")
    if not isinstance(stored, dict) or is_pre_r1_conclusion(stored):
        return False
    # Only an R1-shaped stored conclusion can be superseded; a
    # marker or malformed value serves as-is (existing rule).
    if "direction" not in stored or not isinstance(
        stored.get("severity"), list
    ):
        return False
    try:
        current = rederive_conclusion_for_serve(report)
    except Exception:  # noqa: BLE001 - serve as stored
        return False
    def _material(conclusion: dict):
        return (
            conclusion.get("assessment"),
            conclusion.get("direction"),
            conclusion.get("stance"),
            [
                (item.get("finding"), item.get("severity_class"))
                for item in conclusion.get("severity") or []
                if isinstance(item, dict)
            ],
            list(
                (conclusion.get("meaning") or {}).get(
                    "not_established"
                ) or []
            ),
            [
                item.get("title")
                for item in conclusion.get("reasons") or []
                if isinstance(item, dict)
            ],
        )
    return _material(stored) != _material(current)


# ---------------------------------------------------------------------------
# R6 — conclusion updating on new evidence (founder go-ahead
# 11 Dec 2026). When a follow-up investigation for the same mint
# completes, the stored conclusion is re-evaluated deterministically
# from the latest accepted evidence instead of remaining
# authoritative merely because it was generated earlier.
#
# Design (within the founder rulings; no methodology change):
# - No parallel system: the current conclusion is derived by the
#   SAME R1 builder every other path uses
#   (:func:`rederive_conclusion_for_serve`, so the lock correction
#   applies and a defect record never regains the lock-unknown
#   phrase). Assessment rules, thresholds, the five assessments,
#   direction, confidence and stance are untouched.
# - The previous conclusion is the one that was authoritative
#   before the follow-up: the stored conclusion as served (a
#   pre-R1 / lock-contradicted / missing stored conclusion is
#   re-derived exactly as the serve path re-derives it, and the
#   verbatim stored dict is preserved alongside when it differs).
# - History is preserved, never silently overwritten: a changed
#   conclusion appends the previous one to ``conclusion_history``
#   on the latest record (carrying forward any earlier history),
#   with provenance — when, from which investigation, what
#   changed. An unchanged conclusion appends nothing and records
#   an explicit no-change ``conclusion_revision`` instead.
# - Assessment and verdict stay independent: both verdicts are
#   recorded in the revision provenance for inspection, neither
#   gates or feeds the assessment beyond what the existing
#   builder already does, and no verdict gate is introduced.
# - Evidence classifications are untouched; absence of evidence
#   is never treated as evidence of safety — the builder's own
#   UNKNOWN handling governs, exactly as for a fresh report.
# ---------------------------------------------------------------------------


def _served_conclusion(report: dict) -> dict:
    """The conclusion a stored report currently serves.

    An R1-shaped stored conclusion that does not contradict its
    lock record serves as stored; anything else (missing, pre-R1
    lean shape, lock-contradicted) is re-derived exactly as the
    serve path does, so revision compares against what a reader
    actually saw as authoritative.
    """
    stored = report.get("conclusion") if isinstance(report, dict) else None
    if (
        isinstance(stored, dict)
        and not is_pre_r1_conclusion(stored)
        and not stored_conclusion_lock_contradicted(report)
        and not stored_conclusion_superseded(report)
    ):
        return copy.deepcopy(stored)
    return rederive_conclusion_for_serve(report)


def _conclusion_field_changes(previous: dict, current: dict) -> list[str]:
    """Plain-English list of what changed between two conclusions.

    Deterministic, field by field, in a fixed order. An empty
    list means the material fields agree (the caller still
    decides ``changed`` on the full conclusion dict, so a
    wording-only update is recorded as a change with its own
    explanatory line rather than silently dropped).
    """
    changes: list[str] = []

    def _scalar(field: str, label: str) -> None:
        before, after = previous.get(field), current.get(field)
        if before != after:
            changes.append(
                f"{label} changed from {before} to "
                f"{str(after).rstrip('.')}."
            )

    _scalar("assessment", "Assessment")
    _scalar("direction", "Direction")
    _scalar("stance", "Stance")
    prev_conf = (previous.get("confidence") or {}).get("level")
    curr_conf = (current.get("confidence") or {}).get("level")
    if prev_conf != curr_conf:
        changes.append(
            f"Confidence changed from {prev_conf} to {curr_conf}."
        )
    prev_cov = previous.get("coverage") or {}
    curr_cov = current.get("coverage") or {}
    if prev_cov != curr_cov:
        changes.append(
            "Coverage changed from "
            f"{prev_cov.get('pools_measured')} of "
            f"{prev_cov.get('pools_discovered')} pools measured "
            f"({prev_cov.get('material_unknown_count')} material "
            "fact(s) unknown) to "
            f"{curr_cov.get('pools_measured')} of "
            f"{curr_cov.get('pools_discovered')} pools measured "
            f"({curr_cov.get('material_unknown_count')} material "
            "fact(s) unknown)."
        )

    def _texts(items, key: str) -> list[str]:
        return [
            item.get(key)
            for item in items or []
            if isinstance(item, dict) and item.get(key)
        ]

    def _diff(label: str, before: list[str], after: list[str]) -> None:
        for text in after:
            if text not in before:
                changes.append(f"{label} added: {text}")
        for text in before:
            if text not in after:
                changes.append(f"{label} removed: {text}")

    _diff(
        "Severity finding",
        _texts(previous.get("severity"), "finding"),
        _texts(current.get("severity"), "finding"),
    )
    _diff(
        "Reassuring finding",
        _texts(previous.get("reassuring"), "text"),
        _texts(current.get("reassuring"), "text"),
    )
    _diff(
        "Unresolved question",
        list(previous.get("unresolved") or []),
        list(current.get("unresolved") or []),
    )
    return changes


def revise_conclusion(
    prior_report: dict,
    latest_report: dict,
    *,
    revised_at: str,
    prior_investigation_id: str | None = None,
    source_investigation_id: str | None = None,
    source: str | None = None,
) -> dict:
    """Re-evaluate a stored conclusion against new evidence (R6).

    ``prior_report`` is the stored report whose conclusion was
    authoritative; ``latest_report`` is the follow-up
    investigation's report — the latest accepted evidence. The
    current conclusion is derived from ``latest_report`` by the
    existing R1 builder (never copied from a stored dict, never
    invented); the previous conclusion is what the prior record
    served. Neither input is mutated.

    Returns ``{"changed", "current_conclusion",
    "previous_conclusion", "changes", "revision",
    "history_entry"}``. ``revision`` is the provenance record
    stored on the latest report (when, from which investigation,
    via which source, what changed, and both verdicts — recorded
    for inspection, never as an assessment input or gate).
    ``history_entry`` preserves the previous conclusion and is
    None when nothing changed.
    """
    previous = _served_conclusion(prior_report)
    current = rederive_conclusion_for_serve(latest_report)
    changed = previous != current
    changes = _conclusion_field_changes(previous, current)
    if changed and not changes:
        changes = [
            "The conclusion wording was updated from the latest "
            "evidence; the assessment, direction, stance and "
            "confidence are unchanged."
        ]
    revision = {
        "changed": changed,
        "revised_at": revised_at,
        "prior_investigation_id": prior_investigation_id,
        "source_investigation_id": source_investigation_id,
        "source": source,
        "previous_assessment": previous.get("assessment"),
        "current_assessment": current.get("assessment"),
        "previous_direction": previous.get("direction"),
        "current_direction": current.get("direction"),
        "changes": changes,
        # Recorded so the assessment/verdict independence is
        # inspectable after a revision; neither verdict gates or
        # alters the assessment.
        "previous_verdict": (
            prior_report.get("verdict")
            if isinstance(prior_report, dict) else None
        ),
        "current_verdict": (
            latest_report.get("verdict")
            if isinstance(latest_report, dict) else None
        ),
    }
    history_entry = None
    if changed:
        history_entry = {
            "conclusion": previous,
            "investigation_id": prior_investigation_id,
            "superseded_at": revised_at,
            "superseded_by_investigation_id": source_investigation_id,
            "source": source,
            "changes": changes,
        }
        stored = (
            prior_report.get("conclusion")
            if isinstance(prior_report, dict) else None
        )
        if isinstance(stored, dict) and stored != previous:
            # The verbatim stored dict (e.g. a pre-R1 lean shape)
            # is preserved too — history is inspectable, never
            # silently normalised away.
            history_entry["stored_conclusion"] = copy.deepcopy(stored)
    return {
        "changed": changed,
        "current_conclusion": current,
        "previous_conclusion": previous,
        "changes": changes,
        "revision": revision,
        "history_entry": history_entry,
    }


def apply_conclusion_revision(
    latest_report: dict,
    prior_report: dict,
    *,
    revised_at: str,
    prior_investigation_id: str | None = None,
    source_investigation_id: str | None = None,
    source: str | None = None,
) -> dict:
    """The latest report with its conclusion revised (R6).

    A copy of ``latest_report`` whose ``conclusion`` is the
    current conclusion derived from its own (latest accepted)
    evidence, carrying ``conclusion_revision`` provenance and
    ``conclusion_history``: the prior record's history carried
    forward, plus the previous conclusion appended when it
    changed. When nothing changed the history is carried
    forward untouched and the revision record says so
    explicitly. Neither input is mutated.
    """
    outcome = revise_conclusion(
        prior_report,
        latest_report,
        revised_at=revised_at,
        prior_investigation_id=prior_investigation_id,
        source_investigation_id=source_investigation_id,
        source=source,
    )
    revised = copy.deepcopy(latest_report)
    revised["conclusion"] = outcome["current_conclusion"]
    revised["conclusion_revision"] = outcome["revision"]
    history = [
        copy.deepcopy(entry)
        for entry in (
            prior_report.get("conclusion_history") or []
            if isinstance(prior_report, dict) else []
        )
        if isinstance(entry, dict)
    ]
    if outcome["history_entry"] is not None:
        history.append(outcome["history_entry"])
    revised["conclusion_history"] = history
    return revised


# Route 3 — the one honest sentence about the GeckoTerminal
# cross-check, shared by §2, §5 and §7 so the three sections
# cannot disagree: it is a second source for the CoinGecko list,
# not a more complete discovery, and it cannot surface inactive
# pools.
_GECKOTERMINAL_CROSS_CHECK_NOTE = (
    "a second source / cross-check of the CoinGecko pool list, "
    "not a more complete discovery — both read the same "
    "underlying data, and GeckoTerminal lists never surface "
    "inactive pools. It does not close the identified-only "
    "measurement gap (D-19 scope, not discovery)."
)


def _geckoterminal_summary_lines(gt_result: dict | None) -> list[str]:
    """Plain-language lines for the GeckoTerminal cross-check.

    Empty when no cross-check ran. An ``ok`` result reports the
    comparison counts; a ``failed`` / ``empty_after_retries``
    result reports the attempt outcome as inconclusive — never
    as an empty pool list. Every line carries the note that the
    check is a cross-check, not a more complete discovery.
    """
    if not isinstance(gt_result, dict):
        return []
    status = gt_result.get("status")
    observed = gt_result.get("observed_at_utc") or "UNKNOWN"
    if status == "ok":
        comparison = gt_result.get("comparison") or {}
        lines = [
            "Pool list cross-check (GeckoTerminal, free keyless "
            f"endpoint, observed {observed}): "
            f"{gt_result.get('pool_count', 0)} pool(s) listed; "
            f"{comparison.get('in_both_count', 0)} also in the "
            "CoinGecko list; "
            f"{comparison.get('only_in_coingecko_count', 0)} only in "
            "CoinGecko; "
            f"{comparison.get('only_in_geckoterminal_count', 0)} only "
            "in GeckoTerminal. This is "
            + _GECKOTERMINAL_CROSS_CHECK_NOTE,
        ]
        only_gt = comparison.get("only_in_geckoterminal") or []
        if only_gt:
            lines.append(
                "Pools listed by GeckoTerminal but not by CoinGecko "
                "in this check (listed for completeness; the "
                "CoinGecko list above is unchanged): "
                + ", ".join(f"`{address}`" for address in only_gt)
                + "."
            )
        if gt_result.get("truncated"):
            lines.append(
                "The GeckoTerminal list was truncated at the page "
                "cap; the cross-check covers only the first "
                f"{gt_result.get('pool_count', 0)} pool(s)."
            )
        return lines
    reason = gt_result.get("error") or (
        "the GeckoTerminal lookup did not complete"
    )
    return [
        "Pool list cross-check (GeckoTerminal, free keyless "
        f"endpoint, observed {observed}): INCONCLUSIVE — {reason} "
        "The CoinGecko list above stands on its own; no pool was "
        "added or removed on the basis of this check. This check is "
        + _GECKOTERMINAL_CROSS_CHECK_NOTE,
    ]


def build_report(
    *,
    resolution: TokenResolution,
    market_summaries: list[MarketSummary],
    observations: list[LiquidityObservation],
    evidence_entries: list[dict],
    errors: list[str] | None = None,
    generated_at: str | None = None,
    solana_mint: dict | None = None,
    largest_accounts: dict | None = None,
    identity_evidence_refs: list[str] | None = None,
    solana_pool_facts: list[dict] | None = None,
    degraded_mode: bool = False,
    coingecko_coverage: dict | None = None,
    geckoterminal_pools: dict | None = None,
    creator: dict | None = None,
    holder_census: dict | None = None,
    owner_scan: dict | None = None,
    liquidity_lock: dict | None = None,
    transfer_trace: dict | None = None,
    executability: dict | None = None,
    spot_observed_at_utc: str | None = None,
    token_extensions: dict | None = None,
    top_trader_flow: dict | None = None,
    dev_holding: dict | None = None,
    wash_tape: dict | None = None,
    pool_creations: dict | None = None,
    originality: dict | None = None,
    candidate_discovery: dict | None = None,
) -> CheckReport:
    """Render the Markdown + JSON report for one mint check.

    ``solana_mint`` carries independent on-chain mint facts
    (founder decision 4) collected when CoinGecko could not
    establish pools: ``{"supply", "decimals", "is_initialized",
    "mint_authority", "freeze_authority"}`` or ``{"error": ...}``
    when the lookup failed. It complements CoinGecko; it never
    replaces it.

    ``largest_accounts`` carries the Route 1 top-20 token
    accounts read (``{"slot", "accounts"}`` from
    ``getTokenLargestAccounts``, or ``{"error": ...}`` when the
    lookup failed, or None when no lookup ran). Shares of
    supply are computed here from ``solana_mint`` supply, and
    known pool vaults are labelled here from the measured
    pool's vaults (Route C) and the degraded-mode pool facts.
    The accounts are the largest token accounts — pool vaults
    included — never presented as verified human holders.

    ``identity_evidence_refs`` carries the stored CoinGecko
    token→pools artifact reference (WS3, §7.1) in the
    ``"evidence <filename> sha256 <hash>"`` format used
    elsewhere. It is the identity finding's evidence: the
    artifact is persisted by the service layer from the
    response already fetched during identity resolution. On the
    could_not_run path there is no token→pools response, so the
    caller passes nothing and the identity finding stays
    UNKNOWN with empty refs and an explicit explanation. In
    degraded mode the same parameter carries the stored Solana
    pool-discovery artifact reference instead.

    ``degraded_mode`` (WS7 gap 46) marks a run that proceeded
    on Solana evidence only: ``coingecko_coverage`` states the
    missing CoinGecko coverage (``status``/``kind``/``reason``/
    ``observed_at``/``recovery``), and ``solana_pool_facts``
    carries the per-pool current vault facts from
    ``tailproof.providers.solana_rpc.pools``. A degraded report
    never presents CoinGecko data, never presents current vault
    balances as a liquidity measurement, and its verdict stays
    INSUFFICIENT EVIDENCE.

    ``geckoterminal_pools`` (Route 3) carries the GeckoTerminal
    pool-list cross-check result dict from
    ``tailproof.providers.geckoterminal.client`` (``source`` /
    ``status`` / ``pools`` / ``comparison`` / attempt outcome),
    or None when no cross-check ran. On the normal path its
    ``pools`` entries populate the report record's
    ``solana_pools`` field, each labelled
    ``source: "geckoterminal"`` — they are a second source for
    the CoinGecko pool list, not a more complete discovery, and
    they carry no vault addresses, so they are never rendered as
    vault observations. A failed or inconclusive fetch
    (``status`` ``failed`` / ``empty_after_retries``) leaves
    ``solana_pools`` empty and is recorded as such; an empty
    GeckoTerminal response is never presented as proof no pools
    exist. The full result dict is also stored verbatim as
    ``geckoterminal_pools`` in the report data.

    ``creator`` carries the creator record from
    ``tailproof.identity.creator`` (or None when no creator
    lookup ran): the deployer / creator and creator-holding
    facts in §10 render from it, Finding 05 names the creator
    from it, and the record itself is stored verbatim as
    ``creator`` in the report data — that stored record is the
    durable completed-walk cache (see the creator module): a
    later investigation reuses a completed record instead of
    re-walking the mint's history.

    ``holder_census`` carries the census record from
    ``tailproof.identity.census`` (or None when no census
    lookup ran): the full holder census — every token account
    grouped by owner, the distinct-owner non-zero holder
    count, and the distribution — via Helius DAS
    ``getTokenAccounts``. It is normalized once here (shares
    of supply from ``solana_mint`` supply, known pool vaults
    labelled from the same known-vault source as the largest
    accounts) and stored normalized as ``holder_census`` in
    the report data — that stored record is the durable
    completed-census cache: a later investigation reuses a
    completed record observed within 24 hours instead of
    re-walking the mint's accounts. The §10 holder-count fact
    is OBSERVED from it when complete, and the §10
    largest-accounts fact gains the full-distribution shares.

    ``owner_scan`` carries the owner-scan record from
    ``tailproof.identity.owner_scan`` (or None when no scan
    ran): the in-scope pools found on-chain by scanning the
    census owners, each marked in provider lists or
    on-chain-only, with vault balances as read. It is
    normalized once here and stored normalized as
    ``owner_scan`` in the report data — that stored record is
    the durable completed-scan cache: a later investigation
    reuses a completed record observed within 24 hours and
    computed from the same census snapshot instead of
    re-scanning the owners. The §10 pool-list-completeness
    fact is OBSERVED from it when complete. Its pools'
    vaults join the known-vault set (so the census top owners
    can label them); ``solana_pools`` semantics are untouched
    (GeckoTerminal second source / degraded RPC discovery).

    ``liquidity_lock`` carries the lock record from
    ``tailproof.identity.liquidity_lock`` (or None when no lock
    lookup ran): the per-pool lock determination from each
    pool's LP mint account and LP holder walk — locked means
    the LP mint supply is 0 with a reconciled empty walk,
    unlocked means LP tokens are held by wallets that can burn
    them to withdraw liquidity, unresolved means the check
    could not determine the pool, with the reason stated. It
    is normalized once here and stored normalized as
    ``liquidity_lock`` in the report data. The §10
    liquidity-lock fact is OBSERVED from it when at least one
    pool was determined, and UNKNOWN with its reason
    otherwise. No lock status is ever guessed, and no reuse
    decision is wired: every investigation runs the check
    fresh from the pools it found.

    ``transfer_trace`` carries the transfer-trace record from
    ``tailproof.identity.transfer_trace`` (or None when no trace
    lookup ran): the observed direct transfers of this token for
    the traced wallets (the creator wallet plus the other
    signers of the creation transaction), each with from/to
    token accounts, value, and timestamp, plus each wallet's
    walked window. It is normalized once here and stored
    normalized as ``transfer_trace`` in the report data — that
    stored record is the durable trace cache: a later
    investigation reuses a completed record observed within 24
    hours, refreshes a stale complete record incrementally, or
    resumes an incomplete record from its cursor, instead of
    re-walking the wallets' histories. The §10 transfer-trace
    fact is OBSERVED from it when complete or incomplete (an
    incomplete record's transfers are OBSERVED facts about its
    stated bounded windows). Observed transfers are transfers
    only: they do not establish a relationship, common control,
    or coordination.

    ``executability`` carries the exit-simulation record from
    ``tailproof.executability`` (or None when no simulation ran):
    Jupiter Swap API v1 exit quotes at $500 / $2,500 / $10,000
    for the measured pool, each an OBSERVED measurement with its
    quote time, plus the CoinGecko-spot-vs-Jupiter gap in bps
    per tier. It is stored verbatim as ``executability`` in the
    report data and rendered as a subsection of §4 (the
    liquidity section — the exit simulation is a measurement of
    the measured pool, not a separate verdict). When no
    measurable pool exists the record is UNKNOWN with the reason
    — never a simulated number from an unmeasured pool. No
    score, risk tier, or safe/scam language is ever rendered
    from it.

    ``token_extensions``, ``top_trader_flow``, ``dev_holding``
    and ``wash_tape`` carry the four insight-08 underused-
    evidence records (or None when the read did not run): the
    Token-2022 extensions audit, the top-trader flow, the
    developer holding, and the recent pool-trade flow. Their
    facts are appended to ``risk_facts`` (so the §10 loop and
    the JSON record render them, and the forbidden-verdict
    assertion below covers them), the section disclaimer is
    added to the §10 intro, and the four records are stored
    verbatim in the report data under ``underused_evidence``.
    An unrun or failed read renders as an UNKNOWN fact with
    the reason — never a crash and never a guessed value. No
    score, risk tier, or safe/scam language is ever rendered
    from them, and no verdict changes: there is no verdict in
    this section.

    ``pool_creations`` carries the pool-creation record from
    :mod:`tailproof.identity.pool_creation` (or None when no
    lookup ran): the per-pool creation signatures the identity
    confidence was assessed from. It is stored verbatim as
    ``pool_creations`` in the report data — that stored record is
    the durable per-pool cache: a later investigation reuses
    completed per-pool entries instead of re-walking the pools'
    histories, and resumes incomplete entries from their stored
    cursors. The §6 identity finding, §7 unknowns and §9 next
    steps render from it (which pools are attested, which are
    not, and why).

    ``originality`` carries the same-symbol ordering record from
    :mod:`tailproof.identity.originality` (or None when no search
    ran): the §10 originality fact renders from it (OBSERVED
    when the search is complete, UNKNOWN otherwise — never
    VERIFIED original). It is stored verbatim as ``originality``
    in the report data — that stored record is the durable
    ordering cache: a later investigation reuses a complete
    record observed within 24 hours instead of re-searching.

    ``candidate_discovery`` carries the CandidateDiscovery record
    from :mod:`tailproof.identity.originality` (or None when no
    discovery ran): the competing mints found across CoinGecko,
    Jupiter, and Helius DAS, each with match reasons, a metadata
    summary, verification status, and ``pool_created_at`` — with
    ``mint_created_at`` left null until D-19C(i) attests mint
    creation. It is stored verbatim as ``candidate_discovery``
    in the report data. It is NOT rendered into the Markdown in
    D-19A: the candidate table + assessment rendering is D-19D
    work (after the second merge lands). The record is the
    per-investigation output — candidates, never copycat
    verdicts — and a verifier can re-derive it from the stored
    sources. An incomplete discovery (``complete: False``) states
    its coverage boundaries; it never supports a "no competing
    token found" claim.
    """
    errors = list(errors or [])
    identity_evidence_refs = list(identity_evidence_refs or [])
    solana_pool_facts = list(solana_pool_facts or [])
    # Route 3: the GeckoTerminal cross-check list populates
    # `solana_pools` on the normal path. The entries are a second
    # source for the CoinGecko list — each carries source
    # "geckoterminal" and no vault fields — so every renderer
    # below partitions on `source` and never renders them as
    # vault observations. A failed / inconclusive fetch
    # contributes no entries: `solana_pools` stays empty and the
    # attempt outcome is recorded in `geckoterminal_pools`.
    gt_result = geckoterminal_pools if isinstance(
        geckoterminal_pools, dict
    ) else None
    gt_pools: list[dict] = []
    if gt_result is not None and gt_result.get("status") == "ok":
        gt_pools = [
            dict(p) for p in (gt_result.get("pools") or [])
            if isinstance(p, dict) and p.get("address")
        ]
        for pool in gt_pools:
            pool.setdefault("source", "geckoterminal")
        solana_pool_facts = solana_pool_facts + gt_pools
    rpc_pool_facts = [
        p for p in solana_pool_facts
        if p.get("source") != "geckoterminal"
    ]
    generated_at = generated_at or datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    verdict, verdict_reason = _verdict(
        resolution, observations, errors,
        degraded_mode=degraded_mode,
        coingecko_coverage=coingecko_coverage,
        solana_mint=solana_mint,
    )
    for forbidden in FORBIDDEN_VERDICTS:
        assert forbidden not in verdict, "report must never claim a risk tier"

    # Route 1: normalize the largest-accounts read once; the §1
    # line, §5 block, §6 finding (Markdown + structured), §7
    # unknowns and the JSON record all render from this one
    # value, so they cannot disagree. Known vaults come from
    # the measured pool's vaults (Route C observations) and, in
    # degraded mode, from the on-chain pool facts.
    known_vaults: dict[str, str] = {}
    for obs in observations:
        if obs.sol_vault:
            known_vaults[obs.sol_vault] = (
                f"pool vault of the measured pool `{obs.pool}`"
            )
        if obs.token_vault:
            known_vaults[obs.token_vault] = (
                f"pool vault of the measured pool `{obs.pool}`"
            )
    for pool_fact in solana_pool_facts:
        pool_address = pool_fact.get("address") or "UNKNOWN"
        for vault_key in ("base_vault", "quote_vault"):
            vault = pool_fact.get(vault_key)
            if isinstance(vault, str) and vault:
                known_vaults[vault] = (
                    f"pool vault of pool `{pool_address}`"
                )
    # Owner scan: its pools' vaults join the known-vault set
    # (so the census top owners can label them) — from the
    # owner_scan record, NOT by merging into `solana_pools`
    # (whose semantics — GeckoTerminal second source / degraded
    # RPC discovery — are left alone).
    if isinstance(owner_scan, dict):
        for pool in owner_scan.get("pools") or []:
            if not isinstance(pool, dict):
                continue
            pool_address = pool.get("address") or "UNKNOWN"
            for vault_key in ("base_vault", "quote_vault"):
                vault = pool.get(vault_key)
                if isinstance(vault, str) and vault:
                    known_vaults.setdefault(
                        vault,
                        f"pool vault of on-chain pool `{pool_address}`",
                    )
    # Discovered pools, any quote asset (founder ruling
    # 11 Dec 2026): a census owner that is a discovered pool is
    # that pool itself, so its token accounts are pool vaults —
    # including non-SOL-quote pools outside the D-19 measurement
    # scope, whose vaults the owner scan never lists. The census
    # owner list maps each such pool to its token accounts, so
    # the largest-accounts list labels them too.
    known_pool_owners: set[str] = set()
    for pool in getattr(resolution, "pools", None) or []:
        address = getattr(pool, "address", None)
        if isinstance(address, str) and address:
            known_pool_owners.add(address)
    for pool_fact in solana_pool_facts:
        address = pool_fact.get("address")
        if isinstance(address, str) and address:
            known_pool_owners.add(address)
    if isinstance(owner_scan, dict):
        for pool in owner_scan.get("pools") or []:
            if isinstance(pool, dict):
                address = pool.get("address")
                if isinstance(address, str) and address:
                    known_pool_owners.add(address)
    for obs in observations:
        if getattr(obs, "pool", None):
            known_pool_owners.add(obs.pool)
    if isinstance(holder_census, dict):
        census_owners = (
            holder_census.get("top_owners")
            or holder_census.get("distribution")
            or []
        )
        for entry in census_owners:
            if not isinstance(entry, dict):
                continue
            owner = entry.get("owner")
            if owner in known_pool_owners:
                for address in entry.get("account_addresses") or []:
                    if isinstance(address, str) and address:
                        known_vaults.setdefault(
                            address,
                            "pool vault of discovered pool "
                            f"`{owner}`",
                        )
    supply_for_shares = (
        solana_mint.get("supply")
        if isinstance(solana_mint, dict) else None
    )
    largest = _normalize_largest_accounts(
        largest_accounts,
        supply=supply_for_shares,
        known_vaults=known_vaults,
        observed_at=generated_at,
    )
    # Holder census: normalize the census record once; the §5
    # block, §7 unknowns, §9 next steps, the §10 facts and the
    # JSON record all render from this one value, so they cannot
    # disagree. Shares are computed here from ``solana_mint``
    # supply, and known pool vaults are labelled here from the
    # same known-vault source as the largest accounts.
    census = _normalize_holder_census(
        holder_census,
        supply=supply_for_shares,
        known_vaults=known_vaults,
        observed_at=generated_at,
        known_pool_owners=known_pool_owners,
    )
    # Owner scan: normalize the scan record once; the §2 pool
    # list, §7 unknowns, the §10 pool-list-completeness fact
    # and the JSON record all render from this one value, so
    # they cannot disagree.
    scan = _normalize_owner_scan(
        owner_scan,
        observed_at=generated_at,
    )
    # Liquidity lock: normalize the lock record once; the §10
    # fact and the JSON record render from this one value, so
    # they cannot disagree.
    lock = _normalize_liquidity_lock(
        liquidity_lock,
        observed_at=generated_at,
    )
    # Transfer trace: normalize the trace record once; the §5
    # transfer list, §7 unknowns, §9 next steps, the §10
    # transfer-trace fact and the JSON record all render from
    # this one value, so they cannot disagree.
    trace = _normalize_transfer_trace(
        transfer_trace,
        observed_at=generated_at,
    )
    # Route 4: the §10 risk-relevant facts, built once from the
    # same inputs as the sections above — the Markdown §10 and
    # the JSON ``risk_facts`` record render from this one list,
    # so they cannot disagree.
    risk_facts = _build_risk_facts(
        mint=resolution.mint,
        solana_mint=solana_mint,
        largest=largest,
        observations=observations,
        market_summaries=market_summaries,
        resolution=resolution,
        generated_at=generated_at,
        creator=creator,
        holder_census=census,
        owner_scan=scan,
        liquidity_lock=lock,
        transfer_trace=trace,
        originality=originality,
    )
    # Insight 08: the underused-evidence facts, appended in lane
    # order after the Route 4 facts and BEFORE the
    # forbidden-verdict assertion below, so the assertion covers
    # them too. A read that did not run renders as an UNKNOWN
    # fact with the reason.
    risk_facts.extend(build_underused_evidence_facts(
        token_extensions=token_extensions,
        top_trader_flow=top_trader_flow,
        dev_holding=dev_holding,
        wash_tape=wash_tape,
        generated_at=generated_at,
    ))
    for forbidden in FORBIDDEN_VERDICTS:
        assert forbidden not in "\n".join(
            f"{f['subject']} {f['value']} {f['means']} "
            f"{f['does_not_establish']}" for f in risk_facts
        ), "risk facts must never claim a risk tier"
    # The §6 largest-accounts finding, composed once so the
    # Markdown line and the structured finding carry the same
    # label, subject, text and limitation. None when no lookup
    # ran — an unrun lookup is not a finding.
    largest_md_finding: str | None = None
    largest_structured_finding: dict | None = None
    if largest is not None:
        if largest.get("error"):
            largest_md_finding = (
                "- UNKNOWN — largest token accounts (Solana RPC): "
                f"the lookup failed ({largest['error']}). No account "
                "list is reported."
            )
            largest_structured_finding = {
                "label": "UNKNOWN",
                "subject": "largest token accounts (Solana RPC)",
                "text": (
                    "the lookup failed "
                    f"({largest['error']}). No account list is "
                    "reported."
                ),
                "evidence_refs": [],
                "limitation": None,
            }
        else:
            n_largest = largest["accounts_returned"]
            total_share = largest["total_share_of_supply_pct"]
            top_share = (
                largest["accounts"][0]["share_of_supply_pct"]
                if largest["accounts"] else None
            )
            if total_share is not None and top_share is not None:
                largest_summary = (
                    f"{n_largest} account(s) returned, together "
                    f"holding {total_share:.2f}% of supply; the "
                    f"largest holds {top_share:.2f}% of supply"
                )
            elif total_share is not None:
                largest_summary = (
                    f"{n_largest} account(s) returned, together "
                    f"holding {total_share:.2f}% of supply"
                )
            else:
                largest_summary = (
                    f"{n_largest} account(s) returned; supply is "
                    "unknown, so shares of supply are not shown"
                )
            largest_limitation = (
                "largest token accounts include pool vaults, not "
                "only individual holders; known vaults are "
                "labelled, unrecognised pool vaults may remain; "
                "this is a current snapshot — it establishes no "
                "holder count and no historical claim."
            )
            largest_md_finding = (
                "- OBSERVED — largest token accounts (Solana RPC): "
                f"{largest_summary}. Evidence: Solana RPC "
                "`getTokenLargestAccounts` for this mint (observed "
                f"{generated_at}). Limitation: {largest_limitation}"
            )
            largest_structured_finding = {
                "label": "OBSERVED",
                "subject": "largest token accounts (Solana RPC)",
                "text": f"{largest_summary}.",
                "evidence_refs": [
                    "Solana RPC getTokenLargestAccounts for this mint"
                ],
                "limitation": largest_limitation,
            }

    mint = resolution.mint
    lines: list[str] = []
    lines.append(f"# Tailproof check — `{mint}`")
    lines.append("")
    lines.append(f"Generated (UTC): {generated_at}")
    lines.append(f"Verdict: **{verdict}**")
    lines.append("")
    lines.append(f"> {verdict_reason}")
    lines.append("")
    # F16: one-line abstract under the verdict (verdict string unchanged).
    lines.append(
        _one_line_abstract(
            resolution, market_summaries, observations, verdict,
            degraded_mode=degraded_mode,
            solana_pool_facts=solana_pool_facts,
        )
    )
    lines.append("")
    # F12: "How to read this report" — defines every label the rest of
    # the report uses, in one line each.
    rules_version = next(
        (o.classification_version for o in observations
         if o.classification_version),
        "current rules",
    )
    lines.append("**How to read this report:**")
    lines.append("")
    lines.append(
        "- **EXACT / APPROXIMATE / UNAVAILABLE** are the liquidity "
        f"classifications under rules {rules_version}: EXACT means the "
        "boundary balance was verified by the intervening walk; "
        "APPROXIMATE means it was measured but not verified to that "
        "standard; UNAVAILABLE means no measurement could be made."
    )
    lines.append(
        "- **PARTIAL / complete** describe market volume: PARTIAL "
        "means the fetch hit the page cap, so the volume is a lower "
        "bound, not the window total; complete means the whole window "
        "was retrieved."
    )
    lines.append(
        "- **MEDIUM** (identity confidence) means the mint is "
        "identified but originality is not established — see §6."
    )
    lines.append(
        "- A **measurable candidate** is a pool inside the measurement "
        "scope: a base-side Raydium AMM V4 or PumpSwap pool quoting SOL."
    )
    lines.append(
        "- The **boundary** is the last trade at or before T (the "
        "horizon, creation + 24h); the **walk** is the check of vault "
        "activity between the boundary trade and T."
    )
    lines.append(
        "- **§10 Risk-relevant facts** lists the facts that bear on "
        "risk, each with its value, evidence, observation time and "
        "classification. It states facts only and draws no risk "
        "conclusion."
    )
    lines.append(
        "- **Current liquidity** is a point-in-time OBSERVED read of "
        "the measured pool's vault balances now, priced with the "
        "pool's current prices. It is not the boundary liquidity "
        "and is never EXACT under Route C rules."
    )
    lines.append(
        "- Figures shown are rounded for reading (USD to 2 decimals, "
        "prices to 6 significant figures, percentages to 2 decimals); "
        "full precision is in the JSON record."
    )
    lines.append("")

    # 1. Token identity
    lines.append("## 1. Token identity")
    lines.append("")
    lines.append(f"- Mint: `{mint}`")
    if degraded_mode and resolution.name is None:
        lines.append(
            "- Name / symbol: UNKNOWN — the CoinGecko token lookup "
            "was unavailable in this check; no name or symbol is "
            "asserted from on-chain data."
        )
    else:
        lines.append(
            "- Name / symbol (CoinGecko token endpoint, provider-supplied "
            f"metadata — a matching name/symbol is NOT proof of identity): "
            f"{resolution.name or 'UNKNOWN'} / {resolution.symbol or 'UNKNOWN'}"
        )
    decimals_from_solana = bool(
        degraded_mode
        and resolution.decimals is not None
        and resolution.token_lookup_error is not None
        and isinstance(solana_mint, dict)
        and not solana_mint.get("error")
        and solana_mint.get("decimals") == resolution.decimals
    )
    lines.append(
        "- Decimals: "
        f"{resolution.decimals if resolution.decimals is not None else 'UNKNOWN'}"
        + (" (Solana RPC mint account)" if decimals_from_solana else "")
    )
    lines.append(
        "- Identity confidence: "
        f"{resolution.confidence.value if resolution.confidence else 'UNKNOWN'}"
    )
    if degraded_mode:
        coverage = coingecko_coverage or {}
        lines.append(
            "- CoinGecko coverage: "
            f"{coverage.get('status') or 'unavailable'} — "
            f"{coverage.get('reason') or 'CoinGecko data was unavailable in this check.'} "
            f"(observed at {coverage.get('observed_at') or generated_at})."
        )
        lines.append(
            "- Identity source: independent Solana RPC (degraded "
            "mode). The mint account was verified on-chain; pools "
            "were discovered on-chain (see §2). No CoinGecko data "
            "is presented as live."
        )
    if solana_mint is not None:
        if solana_mint.get("error"):
            lines.append(
                "- On-chain mint (Solana RPC `getAccountInfo`, "
                "independent evidence collected because CoinGecko "
                "pool discovery failed): "
                f"FAILED — {solana_mint['error']}"
            )
        else:
            supply = solana_mint.get("supply")
            supply_text = (
                f"{supply:,} raw units"
                if isinstance(supply, int)
                else "UNKNOWN"
            )
            mint_auth = solana_mint.get("mint_authority")
            freeze_auth = solana_mint.get("freeze_authority")
            lines.append(
                "- On-chain mint (Solana RPC `getAccountInfo`, "
                "independent evidence — complements CoinGecko, does "
                "not replace it): "
                f"supply {supply_text}; "
                f"decimals {solana_mint.get('decimals')}; "
                "mint authority "
                + (f"`{mint_auth}`" if mint_auth else "disabled (none)")
                + "; freeze authority "
                + (
                    f"`{freeze_auth}`"
                    if freeze_auth
                    else "disabled (none)"
                )
                + "."
            )
    if largest is not None:
        if largest.get("error"):
            lines.append(
                "- Largest token accounts (Solana RPC "
                "`getTokenLargestAccounts`): "
                f"FAILED — {largest['error']}"
            )
        else:
            n_largest = largest["accounts_returned"]
            total_share = largest["total_share_of_supply_pct"]
            top_share = (
                largest["accounts"][0]["share_of_supply_pct"]
                if largest["accounts"] else None
            )
            summary = (
                f"{n_largest} account(s) returned"
                + (
                    f"; together they hold {total_share:.2f}% of supply"
                    if total_share is not None else ""
                )
                + (
                    f"; the largest holds {top_share:.2f}% of supply"
                    if top_share is not None else ""
                )
                + (
                    "; supply unknown, so shares are not shown"
                    if total_share is None else ""
                )
            )
            lines.append(
                "- Largest token accounts (Solana RPC "
                "`getTokenLargestAccounts`, observed "
                f"{generated_at}): {summary}. These are the largest "
                "token accounts, not verified human holders — pool "
                "vaults are included (see §5)."
            )
    if resolution.token_lookup_error:
        lines.append(f"- Token lookup: FAILED — {resolution.token_lookup_error}")
    if resolution.launchpad_hint is not None:
        lines.append(
            "- Launchpad hint (CoinGecko `launchpad_details`, hint only — "
            "verified wrong for JOB, never lineage proof): "
            + _launchpad_hint_prose(resolution.launchpad_hint)
        )
    # The lineage note carries the founder's decided wording (F3):
    # for a Pump.fun-launched token it reads "not applicable" (see
    # resolve.launchpad_note_for_pools); the note is rendered
    # verbatim so the §1 line never re-words it.
    lines.append(f"- {resolution.launchpad_note}")
    # Attested pump.fun migration links (Slice 1): a bonding-curve
    # pool whose creation transaction also contains a pump.fun
    # `migrate` instruction naming the PumpSwap pool. This is a
    # pump.fun migration, not a LaunchLab graduation — it is shown
    # as its own line, separately from the lineage line above, per
    # founder decision 2(b); the same links travel in the JSON
    # (`identity.migration_links`) so the frontend can show them.
    for pool in resolution.record.pools:
        if pool.migration is not None and pool.migration.is_attested():
            lines.append(
                "- Pump.fun migration link attested: "
                f"`{pool.migration.source_pool}` → "
                f"`{pool.migration.destination_pool}` (slot "
                f"{pool.migration.slot}, signature "
                f"`{pool.migration.signature}`). The bonding-curve "
                "pool migrated to PumpSwap in the pool's creation "
                "transaction."
            )
    lines.append(
        "- Claim: the token's identity is its mint address. No claim "
        "is made here that the token is original or authentic."
    )
    lines.append("")

    # 2. Pool overview
    lines.append("## 2. Pool overview")
    lines.append("")
    if degraded_mode:
        lines.append(
            f"CoinGecko pool discovery FAILED: {resolution.pools_error}"
        )
        lines.append(
            "The pools below were discovered independently via "
            "Solana RPC `getProgramAccounts` (Raydium AMM V4 + "
            "PumpSwap, base-mint memcmp) because CoinGecko was "
            "unavailable. Only pools where this mint is the base "
            "asset were searched, and pools on other programs were "
            "not searched; absence from this list is not proof no "
            "other pools exist."
        )
        if not resolution.pools:
            lines.append(
                "No pools were found on-chain for this mint "
                "(Raydium AMM V4 + PumpSwap searched)."
            )
        else:
            total = len(resolution.pools)
            base_n = len(resolution.base_side_pools)
            lines.append(
                f"{total} pool(s) discovered on-chain. {base_n} "
                f"{'is a pool' if base_n == 1 else 'are pools'} *of* "
                "this token (base-side)."
            )
            lines.append("")
            for pool in resolution.pools:
                lines.append(
                    f"- `{pool.address}` — {pool.name or 'unnamed'} — "
                    f"program/launchpad: {pool.program} — "
                    f"created: {pool.pool_created_at or 'UNKNOWN'} — "
                    "identified via Solana RPC; not measured in this "
                    "check (Route C needs CoinGecko trades, which "
                    "were unavailable)"
                )
    elif resolution.pools_error:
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
        # F3 (corrected): lead with a three-line summary, then group the
        # rows — measured pool first, then base-side, then quote-side —
        # so the measured pool is not buried in the middle of the list.
        # The base/quote split was already in the headline; the defect
        # was that the measured pool was not surfaced distinctly.
        measured_pools = {o.pool for o in observations if o.error is None}
        total = len(resolution.pools)
        base_n = len(resolution.base_side_pools)
        quote_n = len(resolution.quote_side_pools)
        measured_n = len(
            [p for p in resolution.pools if p.address in measured_pools]
        )
        lines.append(
            f"{total} pools discovered. {base_n} "
            f"{'is a pool' if base_n == 1 else 'are pools'} *of* this token "
            f"(base-side); {quote_n} "
            f"{'is a pool' if quote_n == 1 else 'are pools'} where this "
            "token is the quote asset."
        )
        lines.append(
            f"{measured_n} pool(s) measured; {total - measured_n} "
            "identified but not measured, each with its reason below."
            + ("" if resolution.pools_complete
               else " POOL LIST MAY BE INCOMPLETE.")
        )
        lines.append("")
        ordered_pools = sorted(
            resolution.pools,
            key=lambda p: (
                0 if p.address in measured_pools
                else 1 if p.is_base_side else 2
            ),
        )
        for pool in ordered_pools:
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
        # Route 3: the GeckoTerminal cross-check of this list.
        for gt_line in _geckoterminal_summary_lines(gt_result):
            lines.append(f"- {gt_line}")
        # Owner scan: every in-scope pool that exists on-chain,
        # each marked "in provider lists" / "on-chain-only", with
        # vault balances when read and the 2-program coverage
        # limit stated verbatim. An on-chain-only pool gets NO
        # Route C boundary-liquidity number — its boundary
        # liquidity is UNAVAILABLE (it has no boundary trade),
        # never a number.
        if scan is None:
            lines.append("- No owner scan ran in this check.")
        elif scan.get("status") == "complete":
            lines.append(
                "- On-chain owner scan (Solana RPC "
                "`getMultipleAccounts` over "
                f"{scan.get('owners_scanned') or 0:,} census owners, "
                f"observed {scan.get('observed_at_utc')}; census "
                f"snapshot {scan.get('census_observed_at_utc')}): "
                f"{scan.get('pool_count') or 0} in-scope pool(s) "
                "found on-chain; "
                f"{scan.get('on_chain_only_count') or 0} "
                "on-chain-only; provider lists "
                + (
                    "complete"
                    if scan.get("provider_lists_complete")
                    else "incomplete"
                )
                + "."
            )
            lines.append(f"- {scan.get('coverage')}")
            for pool in scan.get("pools") or []:
                address = pool.get("address") or "UNKNOWN"
                mark = (
                    "in provider lists"
                    if pool.get("in_provider_lists")
                    else "on-chain-only"
                )
                if pool.get("vault_balances_verified"):
                    base_amount = pool.get("base_vault_amount_raw")
                    quote_amount = pool.get("quote_vault_amount_raw")
                    vault_text = (
                        "current vault balances (Solana RPC, "
                        "observed "
                        f"{pool.get('vault_balances_observed_at') or 'UNKNOWN'}"
                        ") — base vault "
                        f"`{pool.get('base_vault')}`: "
                        + (
                            f"{base_amount:,} raw units"
                            if isinstance(base_amount, int)
                            else "UNKNOWN"
                        )
                        + "; quote vault "
                        f"`{pool.get('quote_vault')}`: "
                        + (
                            f"{quote_amount:,} raw units"
                            if isinstance(quote_amount, int)
                            else "UNKNOWN"
                        )
                        + ". Vault mints verified against the "
                        "pool account."
                    )
                elif pool.get("vault_balance_error"):
                    vault_text = (
                        "current vault balances UNKNOWN — "
                        f"{pool['vault_balance_error']}."
                    )
                else:
                    vault_text = (
                        "vault balances not read (bounded reads in "
                        "this check)."
                    )
                boundary_text = (
                    " Boundary liquidity: UNAVAILABLE — this pool "
                    "has no boundary trade, so no "
                    "boundary-liquidity figure is reported."
                    if not pool.get("in_provider_lists")
                    else ""
                )
                lines.append(
                    f"- Pool `{address}` ({pool.get('dex') or 'unknown dex'})"
                    f" — {mark} — {vault_text}{boundary_text} "
                    f"https://solscan.io/account/{address}"
                )
        else:
            lines.append(
                "- Owner scan: "
                f"{str(scan.get('status') or 'failed').upper()} — "
                f"{scan.get('error') or 'the scan did not complete'}. "
                "No on-chain pool list is reported."
            )
    lines.append("")

    # 3. Market activity
    lines.append("## 3. Market activity")
    lines.append("")
    if not market_summaries:
        lines.append("No market summary was produced for this check.")
    if degraded_mode:
        lines.append(
            "Market activity is UNKNOWN: CoinGecko was unavailable, "
            "so no market summary exists and no market figure "
            "(volume, price, FDV) is presented anywhere in this "
            "report."
        )
    for summary in market_summaries:
        lines.append(f"### Pool `{summary.pool}`")
        lines.append("")
        # F15: both window bounds at the same (seconds, UTC) precision.
        lines.append(
            f"- Window: {_fmt_iso_seconds(summary.from_iso)} → "
            f"{_fmt_iso_seconds(summary.to_iso)}"
        )
        if summary.error:
            lines.append(f"- ERROR: {summary.error}")
        if summary.trade_count is None:
            lines.append("- Trade count: UNKNOWN (missing data is never zero)")
            lines.append("- Window volume: UNKNOWN (missing data is never zero)")
        else:
            # F7: one completeness line with the cap stated, then a plain
            # trade-count line without repeating PARTIAL. The fetch cap is
            # 200 pages x 100 trades/page (market.py
            # DEFAULT_TRADES_PAGE_BUDGET), i.e. a 20,000-trade cap.
            if summary.volume_complete:
                lines.append(
                    f"- Window volume (USD): "
                    f"{_fmt_usd(summary.volume_usd)} (complete; data "
                    f"quality: {summary.volume_data_quality})"
                )
            elif summary.pages_fetched:
                lines.append(
                    f"- Window volume (USD): "
                    f"{_fmt_usd(summary.volume_usd)} — PARTIAL: volume is "
                    "a lower bound, not the window total: "
                    f"{summary.trade_count} trades retrieved in "
                    f"{summary.pages_fetched} page(s) (100 trades per "
                    f"page, {DEFAULT_TRADES_PAGE_BUDGET * TRADES_PER_PAGE:,}-trade fetch cap); the true window total "
                    "is unknown and is at least this figure. Coverage "
                    "beyond the cap is unknown, not zero."
                )
            else:
                lines.append(
                    f"- Window volume (USD): "
                    f"{_fmt_usd(summary.volume_usd)} — PARTIAL: volume is "
                    "a lower bound, not the window total; the fetch was "
                    "page-capped, so the true window total is unknown "
                    "and is at least this figure. Coverage beyond the cap "
                    "is unknown, not zero."
                )
            lines.append(f"- Trade count: {summary.trade_count}")
            if summary.skipped_missing_volume:
                lines.append(
                    f"- Trades skipped for missing volume_in_usd: "
                    f"{summary.skipped_missing_volume} (counted, not treated as $0)"
                )
        # F8: CURRENT figures stamped with the generation time (the
        # "CURRENT, pool state at check time" wording is kept verbatim).
        lines.append(
            "- Current price (USD): "
            f"{_fmt_price(summary.current_price_usd) or 'UNKNOWN'} — "
            "CURRENT, pool state at check time, never used as history — "
            f"as of {generated_at}"
        )
        lines.append(
            "- Current FDV (USD): "
            f"{_fmt_usd(summary.current_fdv_usd) or 'UNKNOWN'} — "
            "CURRENT, pool state at check time, never used as history — "
            f"as of {generated_at}"
        )
        lines.append(f"- OHLCV: {summary.ohlcv_status}")
        # F9: the provider reserve is demoted to a single footnote-style
        # line at the end of §3 — same warning content, no longer
        # competing with the real figures.
        if summary.current_reserve_in_usd is not None:
            lines.append(
                "- Provider-reported current reserve_in_usd: "
                f"{_fmt_usd(summary.current_reserve_in_usd)} — "
                f"{summary.reserve_warning}"
            )
        lines.append("")
    lines.append("")

    # 4. Liquidity observations
    lines.append("## 4. Liquidity observations")
    lines.append("")
    if not observations:
        lines.append("No liquidity measurement was performed in this check.")
    if degraded_mode:
        lines.append(
            "No Route C measurement was performed: Route C needs "
            "CoinGecko trades, which were unavailable. Current "
            "vault balances for the discovered pools are in §5 — "
            "current observations at the observation time, not "
            "T-anchored liquidity measurements, and never a USD "
            "value."
        )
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
            # F1: the figure label follows the classification. For EXACT
            # the walk evidence is stated; for anything else the label
            # carries the caution and the specific reason. The bare
            # "NOT proven exact L(T)" phrasing belongs to the
            # classifier's limitation for an unverified measurement
            # (route_c.py) and must never sit above an EXACT figure.
            if obs.classification == "EXACT":
                if (obs.walk_complete
                        and obs.lp_event_count is not None
                        and obs.unknown_event_count is not None):
                    walk_note = (
                        "the intervening walk found no vault-affecting "
                        "event between the boundary and T "
                        f"({obs.lp_event_count} LP events, "
                        f"{obs.unknown_event_count} unknown events), "
                        "which is what EXACT means under rules "
                        f"{obs.classification_version or 'UNKNOWN'}"
                    )
                else:
                    walk_note = (
                        "classified EXACT under rules "
                        f"{obs.classification_version or 'UNKNOWN'}"
                    )
                lines.append(
                    "- Boundary liquidity (USD): "
                    f"{_fmt_usd(obs.boundary_liquidity_usd) or 'UNKNOWN'} — "
                    "the balance at the boundary transaction, seconds "
                    f"before T; {walk_note}."
                )
            else:
                reasons = (
                    "; ".join(obs.classification_reasons)
                    if obs.classification_reasons
                    else "no reason recorded"
                )
                lines.append(
                    "- Boundary liquidity (USD): "
                    f"{_fmt_usd(obs.boundary_liquidity_usd) or 'UNKNOWN'} — "
                    "caution: this measurement is classified "
                    f"{obs.classification or 'UNCLASSIFIED'} under rules "
                    f"{obs.classification_version or 'UNKNOWN'} "
                    f"({reasons}); it is not presented as EXACT."
                )
            # F6: side gap with its meaning and the EXACT limit (2% is
            # SIDE_GAP_EXACT_MAX_PCT in liquidity/classifications.py).
            side_gap = _fmt_pct(obs.side_gap_pct)
            lines.append(
                "- Side gap: "
                + (f"{side_gap}%" if side_gap is not None else "UNKNOWN")
                + " (the two sides of the vault balance disagree by this "
                "much; the EXACT limit under rules "
                f"{obs.classification_version or 'UNKNOWN'} is 2%)"
            )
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
            # F5: the walk as a labelled checklist with a meaning line,
            # not a boolean dump.
            lines.append(
                "- Walk over (boundary, T]: "
                + _bool_word(
                    obs.walk_complete,
                    true_word="complete", false_word="not complete",
                )
                + "; deposit detection: "
                + _bool_word(
                    obs.deposit_detection_verified,
                    true_word="verified", false_word="not verified",
                )
                + "; boundary verified as the last on-chain balance "
                "before T: "
                + _bool_word(obs.boundary_verified_onchain_last)
                + "; LP events between boundary and T: "
                + (str(obs.lp_event_count)
                   if obs.lp_event_count is not None else "not recorded")
                + "; unknown events: "
                + (str(obs.unknown_event_count)
                   if obs.unknown_event_count is not None
                   else "not recorded")
                + "."
            )
            if (obs.walk_complete and obs.lp_event_count == 0
                    and obs.unknown_event_count == 0):
                lines.append(
                    "- Meaning: nothing was found that would change the "
                    "boundary balance before T."
                )
            if obs.limitation:
                limitation = obs.limitation
                if (obs.classification == "EXACT"
                        and "NOT proven exact" in limitation
                        and obs.walk_complete):
                    # A stale stored limitation (recorded before the
                    # service-layer EXACT override existed) would
                    # contradict the classification in the rendered
                    # report. The builder mirrors the service.py
                    # override for EXACT measurements with walk
                    # evidence, so a re-render never contradicts
                    # itself. The JSON data keeps the stored
                    # limitation verbatim (audit trail preserved).
                    limitation = (
                        "Boundary-trade balance: liquidity seconds "
                        "before T. The intervening vault walk over "
                        "(boundary, T] is complete: "
                        f"{obs.lp_event_count} LP events, "
                        f"{obs.unknown_event_count} unknown events — no "
                        "vault-affecting event was found between the "
                        "boundary trade and T."
                    )
                lines.append(f"- Limitation: {limitation}")
            if obs.classification != "EXACT":
                lines.append(
                    "- This measurement is NOT presented as EXACT. "
                    "APPROXIMATE is never presented as EXACT."
                )
        # Route 2 narrow: the CURRENT liquidity for this same pool
        # sits beside the boundary figure, never merged into it —
        # one is the liquidity at the boundary, the other is the
        # liquidity now.
        lines.append(_format_current_liquidity(obs.current_liquidity))
        if obs.evidence_refs:
            # F10: the boundary transaction hash is already the §4
            # boundary line and §5's evidence item — drop it from the
            # Evidence line instead of repeating it a third time.
            refs = [
                r for r in obs.evidence_refs
                if r != obs.boundary_tx_hash
                and not r.startswith("boundary tx ")
            ]
            if refs:
                lines.append("- Evidence: " + "; ".join(refs))
        lines.append("")
    # Exit simulation (insight 04): Jupiter exit quotes for the
    # measured pool, rendered as a §4 subsection — the simulation
    # is a measurement of the measured pool, not a separate
    # verdict. UNKNOWN (no measurable pool / no quote) states its
    # reason and reports no figure.
    lines.extend(render_executability_lines(executability))
    # Ko-Rema executable-liquidity first slice: measured-pool exit
    # depth derived deterministically from the stored tiers above
    # (no new provider call). Coverage is derived from the
    # discovered pool list, never hardcoded. No token-wide
    # liquidity statement exists to render at any coverage: the
    # D-3 80% gate governs manipulation-cost aggregation in a
    # separate capability, not liquidity coverage here.
    _el_pool = (
        executability.get("pool")
        if isinstance(executability, dict) else None
    )
    executable_liquidity = build_executable_liquidity(
        executability,
        pools_discovered=len(resolution.pools),
        discovered_pool_addresses=[
            pool.address for pool in resolution.pools],
        pool_record=next(
            (pool.to_dict() for pool in resolution.pools
             if pool.address == _el_pool),
            None,
        ),
        observation=next(
            (obs.to_dict() for obs in observations
             if obs.pool == _el_pool),
            None,
        ),
    )
    lines.extend(render_executable_liquidity_lines(executable_liquidity))
    # Ko-Rema manipulation cost: what moving the measured
    # pool's price by the material 10% (D-1) would have cost,
    # from the same stored tiers (Lane B interpolation/bounds,
    # D-2) and the Lane A spot-vs-execution residuals (D-7).
    # Scope and coverage render before any figure; below the
    # 80% gate (D-3) the token-wide cost is UNKNOWN. Report
    # section only — the conclusion is untouched (D-6).
    manipulation_cost = build_manipulation_cost(
        executability,
        pools_discovered=len(resolution.pools),
        discovered_pool_addresses=[
            pool.address for pool in resolution.pools],
        pool_record=next(
            (pool.to_dict() for pool in resolution.pools
             if pool.address == _el_pool),
            None,
        ),
        observation=next(
            (obs.to_dict() for obs in observations
             if obs.pool == _el_pool),
            None,
        ),
        spot_observed_at_utc=spot_observed_at_utc,
        decimals_disagree=(
            isinstance(getattr(resolution, "decimals", None), int)
            and isinstance(solana_mint, dict)
            and not solana_mint.get("error")
            and isinstance(solana_mint.get("decimals"), int)
            and resolution.decimals != solana_mint["decimals"]
        ),
    )
    lines.extend(render_manipulation_cost_lines(manipulation_cost))
    lines.append("")

    # 5. Relevant on-chain evidence
    lines.append("## 5. Relevant on-chain evidence")
    lines.append("")
    # F10: §5 earns its place — the boundary transaction with a
    # verifiable link, plus the walk evidence files. A hash without a
    # link is not verifiable from the page.
    for obs in observations:
        if obs.boundary_tx_hash:
            lines.append(
                f"- Boundary transaction for `{obs.pool}`: "
                f"`{obs.boundary_tx_hash}` — "
                f"https://solscan.io/tx/{obs.boundary_tx_hash}"
            )
    walk_files = [
        entry.get("filename")
        for entry in evidence_entries
        if str(entry.get("label", "")).startswith("walk-page")
        and entry.get("filename")
    ]
    if walk_files:
        lines.append(
            "- Walk evidence files: "
            + ", ".join(f"`{name}`" for name in walk_files)
        )
    if solana_mint is not None:
        if solana_mint.get("error"):
            lines.append(
                "- Mint account lookup (Solana RPC `getAccountInfo`): "
                f"FAILED — {solana_mint['error']}"
            )
        else:
            supply = solana_mint.get("supply")
            supply_text = (
                f"{supply:,} raw units"
                if isinstance(supply, int)
                else "UNKNOWN"
            )
            mint_auth = solana_mint.get("mint_authority")
            freeze_auth = solana_mint.get("freeze_authority")
            lines.append(
                f"- Mint account for `{mint}`: Solana RPC "
                f"`getAccountInfo` — "
                f"supply {supply_text}; "
                f"decimals {solana_mint.get('decimals')}; "
                "mint authority "
                + (f"`{mint_auth}`" if mint_auth else "disabled (none)")
                + "; freeze authority "
                + (f"`{freeze_auth}`" if freeze_auth else "disabled (none)")
                + "."
            )
    if largest is not None:
        if largest.get("error"):
            lines.append(
                "- Largest token accounts (Solana RPC "
                "`getTokenLargestAccounts`): "
                f"FAILED — {largest['error']}"
            )
        else:
            lines.append(
                "- Largest token accounts (Solana RPC "
                "`getTokenLargestAccounts`, observed "
                f"{largest['observed_at_utc']}):"
            )
            for rank, acct in enumerate(largest["accounts"], 1):
                share = acct["share_of_supply_pct"]
                share_text = (
                    f"{share:.2f}% of supply"
                    if share is not None
                    else "share of supply UNKNOWN (supply unknown)"
                )
                vault_note = (
                    f" — {acct['vault_label']}"
                    if acct["vault_label"] else ""
                )
                lines.append(
                    f"  - #{rank} `{acct['address']}`: "
                    f"{acct['amount_raw']:,} raw units "
                    f"({share_text}){vault_note}"
                )
            total_share = largest["total_share_of_supply_pct"]
            if total_share is not None:
                lines.append(
                    "- Together, the "
                    f"{largest['accounts_returned']} largest token "
                    f"accounts hold {total_share:.2f}% of supply."
                )
            lines.append(f"- {LARGEST_ACCOUNTS_CAVEAT}")
    if census is not None:
        if census.get("status") == "complete":
            holder_count = census["holder_count"]
            lines.append(
                "- Holder census (Helius DAS `getTokenAccounts`, "
                f"observed {census['observed_at_utc']}): "
                f"{holder_count:,} holders (distinct owners with a "
                "non-zero balance) across "
                f"{census['account_count']:,} token accounts "
                f"({census['zero_balance_account_count']:,} "
                "zero-balance); "
                f"{census['distinct_owners_all']:,} distinct owners "
                "in total."
            )
            top_10 = census.get("top_10_share_pct")
            top_25 = census.get("top_25_share_pct")
            top_50 = census.get("top_50_share_pct")
            top_100 = census.get("top_100_share_pct")
            long_tail = census.get("long_tail_share_pct")
            if (
                top_10 is not None and top_25 is not None
                and top_50 is not None and top_100 is not None
                and long_tail is not None
            ):
                lines.append(
                    "- Distribution of supply (holder census): the "
                    f"top 10 holders hold {top_10:.2f}% of supply, "
                    f"top 25 {top_25:.2f}%, top 50 {top_50:.2f}%, "
                    f"top 100 {top_100:.2f}%, and the remaining "
                    f"{max(holder_count - 100, 0):,} holders hold "
                    f"{long_tail:.2f}% (the long tail)."
                    + _non_vault_concentration_sentence(census)
                )
            else:
                # Shares are None either because supply is unknown
                # or because the distribution itself was not
                # available: say which, never the wrong reason.
                if census.get("supply_known"):
                    lines.append(
                        "- Distribution of supply (holder census): "
                        "the holder distribution is not available "
                        "for this census, so shares of supply are "
                        "not shown."
                    )
                else:
                    lines.append(
                        "- Distribution of supply (holder census): "
                        "supply is unknown, so shares of supply are "
                        "not shown."
                    )
            for rank, owner in enumerate(
                census["distribution"][:10], 1
            ):
                share = owner["share_of_supply_pct"]
                share_text = (
                    f"{share:.2f}% of supply"
                    if share is not None
                    else "share of supply UNKNOWN (supply unknown)"
                )
                vault_note = (
                    f" — {owner['vault_label']}"
                    if owner["vault_label"] else ""
                )
                lines.append(
                    f"  - #{rank} `{owner['owner']}`: "
                    f"{owner['amount_raw']:,} raw units "
                    f"({share_text}){vault_note}"
                )
            lines.append(f"- {HOLDER_CENSUS_CAVEAT}")
        else:
            lines.append(
                "- Holder census (Helius DAS `getTokenAccounts`): "
                f"{str(census.get('status') or 'failed').upper()} — "
                f"{census.get('error') or 'the lookup did not complete'}. "
                "No holder count is reported."
            )
    # Transfer trace: the observed direct transfers for the
    # traced wallets, one line per transfer, each with its
    # from/to token accounts, value, and timestamp — plus each
    # wallet's walked window, so a BOUNDED window is never read
    # as a complete history. The full transfer list is in the
    # JSON record's `transfer_trace`.
    if trace is not None:
        if trace.get("status") in ("complete", "incomplete"):
            lines.append(
                "- Transfer trace (Solana RPC "
                "`getSignaturesForAddress` + `getTransaction`, "
                f"observed {trace['observed_at_utc']}): "
                f"{trace['transfer_count']} direct transfer(s) "
                "observed for "
                f"{trace['wallets_traced']} traced wallet(s)."
            )
            for target in trace.get("targets") or []:
                role_text = (
                    "Creator"
                    if target.get("role") == "creator"
                    else "Creation-transaction signer"
                )
                if target.get("window_complete"):
                    window_text = (
                        "full history walked "
                        f"({target.get('window_oldest') or 'UNKNOWN'} → "
                        f"{target.get('window_newest') or 'UNKNOWN'})"
                    )
                else:
                    window_text = (
                        "BOUNDED window "
                        f"({target.get('window_oldest') or 'UNKNOWN'} → "
                        f"{target.get('window_newest') or 'UNKNOWN'}): "
                        "the walk hit the per-run signature budget, "
                        "so earlier history was not walked"
                    )
                lines.append(
                    f"- {role_text} wallet "
                    f"`{target.get('wallet')}`: "
                    f"{target.get('transfers_found') or 0} "
                    f"transfer(s) in the walked window "
                    f"({window_text})."
                )
            trace_decimals = (
                solana_mint.get("decimals")
                if isinstance(solana_mint, dict) else None
            )
            trace_symbol = resolution.symbol or "token units"
            for event in trace.get("transfers") or []:
                amount_ui = _fmt_token_amount(
                    event.get("amount_raw"), trace_decimals
                )
                amount_text = (
                    f"{amount_ui} {trace_symbol}"
                    if amount_ui is not None
                    else (
                        f"{event.get('amount_raw') or 0:,} raw units"
                    )
                )
                source = event.get("source_token_account") or "UNKNOWN"
                destination = (
                    event.get("destination_token_account") or "UNKNOWN"
                )
                if event.get("source_owner_established"):
                    source_text = (
                        f"`{source}` (owner "
                        f"`{event.get('source_owner')}`)"
                    )
                else:
                    source_text = (
                        f"`{source}` (owner not established)"
                    )
                if event.get("destination_owner_established"):
                    dest_text = (
                        f"`{destination}` (owner "
                        f"`{event.get('destination_owner')}`)"
                    )
                else:
                    dest_text = (
                        f"`{destination}` (owner not established)"
                    )
                lines.append(
                    f"  - `{event.get('block_time') or 'UNKNOWN'}` "
                    f"{event.get('instruction_type') or 'transfer'}: "
                    f"{amount_text} from {source_text} to "
                    f"{dest_text} — "
                    f"`{event.get('signature')}` "
                    f"https://solscan.io/tx/{event.get('signature')}"
                )
            lines.append(f"- {TRANSFER_TRACE_CAVEAT}")
        else:
            lines.append(
                "- Transfer trace: "
                f"{str(trace.get('status') or 'failed').upper()} — "
                f"{trace.get('error') or 'the lookup did not complete'}. "
                "No transfers are reported."
            )
    if rpc_pool_facts:
        lines.append(
            "- Pools discovered on-chain (Solana RPC "
            "`getProgramAccounts`, Raydium AMM V4 + PumpSwap):"
        )
        for pool_fact in rpc_pool_facts:
            address = pool_fact.get("address") or "UNKNOWN"
            dex = pool_fact.get("dex") or "unknown dex"
            if pool_fact.get("vault_balances_verified"):
                base_amount = pool_fact.get("base_vault_amount_raw")
                quote_amount = pool_fact.get("quote_vault_amount_raw")
                lines.append(
                    f"- Pool `{address}` ({dex}): current vault "
                    "balances (Solana RPC, observed "
                    f"{pool_fact.get('vault_balances_observed_at') or 'UNKNOWN'}"
                    ") — base vault "
                    f"`{pool_fact.get('base_vault')}`: "
                    + (
                        f"{base_amount:,} raw units"
                        if isinstance(base_amount, int)
                        else "UNKNOWN"
                    )
                    + "; quote vault "
                    f"`{pool_fact.get('quote_vault')}`: "
                    + (
                        f"{quote_amount:,} raw units"
                        if isinstance(quote_amount, int)
                        else "UNKNOWN"
                    )
                    + ". Vault mints verified against the pool "
                    "account. Current balances only — not a "
                    "T-anchored measurement, no USD value. "
                    f"https://solscan.io/account/{address}"
                )
            elif pool_fact.get("vault_balance_error"):
                lines.append(
                    f"- Pool `{address}` ({dex}): current vault "
                    "balances UNKNOWN — "
                    f"{pool_fact['vault_balance_error']}."
                )
            else:
                lines.append(
                    f"- Pool `{address}` ({dex}): vault balances "
                    "not read (bounded reads in this check)."
                )
    # Route 3: the GeckoTerminal cross-check list. These entries
    # carry no vault addresses and are never rendered as vault
    # observations — the summary below is the whole §5 rendering
    # for them; the full list is in the JSON record's
    # `solana_pools` / `geckoterminal_pools`.
    if gt_result is not None:
        for gt_line in _geckoterminal_summary_lines(gt_result):
            lines.append(f"- {gt_line}")
    if (
        not any(o.boundary_tx_hash for o in observations)
        and not walk_files
        and solana_mint is None
        and largest is None
        and census is None
        and trace is None
        and not rpc_pool_facts
    ):
        lines.append("No on-chain transaction evidence was produced.")
    lines.append("")

    # 6. Findings
    lines.append("## 6. Findings")
    lines.append("")
    # The creator sentence for Finding 05 (deployer/creator
    # fact): Finding 05 stays UNKNOWN on originality, but when
    # the creator is identified it names the wallet with the
    # creation-signature evidence. Composed once so the Markdown
    # line and the structured finding carry the same sentence.
    creator_sentence = ""
    if isinstance(creator, dict) and creator.get("status") == "complete":
        creator_sentence = (
            f" The token's creator is identified: "
            f"`{creator.get('creator')}` (creation transaction "
            f"`{creator.get('creation_signature')}`, slot "
            f"{creator.get('creation_slot') or 'UNKNOWN'}, block time "
            f"{creator.get('creation_block_time') or 'UNKNOWN'}); "
            "see §10."
        )
    # The originality finding (F2) text, composed once so the
    # Markdown line and the structured finding carry the same
    # sentence. The label stays UNKNOWN in every case: the finding
    # is about originality, not confidence. At HIGH confidence the
    # MEDIUM-cap sentence would be false, so the text states the
    # attested confidence and what the ordering did or did not
    # establish; at MEDIUM it keeps the cap sentence and names
    # the unattested pools when the pool-creation record says
    # which they are.
    ordering_earliest = (
        isinstance(originality, dict)
        and originality.get("status") == "complete"
        and originality.get("complete") is True
        and originality.get("is_earliest") is True
    )
    ordering_earlier = (
        isinstance(originality, dict)
        and originality.get("status") == "complete"
        and originality.get("complete") is True
        and originality.get("is_earliest") is False
    )
    unattested_pool_addresses = [
        p.address for p in resolution.record.pools
        if p.creation_signature is None
    ]
    _confidence = (
        resolution.confidence.value if resolution.confidence else "UNKNOWN"
    )
    if resolution.confidence is Confidence.HIGH:
        if ordering_earliest:
            _ordering_sentence = (
                " No earlier same-name/same-symbol mint was found in "
                "the searched set (see §10); the absolute "
                "original-vs-copycat question stays open."
            )
        elif ordering_earlier:
            _ordering_sentence = (
                " An earlier same-name/same-symbol mint exists in the "
                "searched set (see §10)."
            )
        else:
            _ordering_sentence = (
                " Originality cannot be verified from identity "
                "evidence alone — no same-symbol ordering was "
                "established in this check (see §10)."
            )
        originality_finding_text = (
            "confidence HIGH — every base-side pool carries a "
            "creation signature (see §1)."
            f"{_ordering_sentence}"
            f"{creator_sentence}"
        )
    else:
        if resolution.confidence is Confidence.MEDIUM:
            _cap_reason = (
                "it is capped at MEDIUM because the pools have no "
                "creation signature of their own"
            )
        else:
            _cap_reason = f"confidence is {_confidence}"
        _unattested_text = (
            " Unattested pool(s): "
            + ", ".join(f"`{a}`" for a in unattested_pool_addresses)
            + "."
            if unattested_pool_addresses and pool_creations is not None
            else ""
        )
        originality_finding_text = (
            f"confidence {_confidence}; {_cap_reason}, so originality "
            "cannot be verified from the available evidence. No "
            "originality claim is made."
            f"{_unattested_text}"
            f"{creator_sentence}"
        )
    findings: list[str] = []
    if resolution.confidence is Confidence.UNRESOLVED:
        unresolved_evidence = (
            "pool discovery result for this mint"
            + (
                f" ({'; '.join(identity_evidence_refs)})"
                if identity_evidence_refs
                else ""
            )
        )
        if degraded_mode:
            findings.append(
                "- UNKNOWN — token identity: the mint could not be "
                "verified on-chain and CoinGecko was unavailable, "
                "so the mint was not resolved to a single token "
                "with attested pools. Evidence: "
                f"{unresolved_evidence}. Limitation: no downstream "
                "conclusion is possible."
            )
        else:
            findings.append(
                "- UNKNOWN — token identity: the mint could not be resolved "
                "to a single token with attested pools. Evidence: "
                f"{unresolved_evidence}. Limitation: no downstream "
                "conclusion is possible."
            )
    else:
        # F2: split the identity finding in two. What is VERIFIED is
        # that the mint address is the token's identity (the mint *is*
        # the token); what is capped at MEDIUM is the confidence that
        # this mint is the *original* token rather than a copycat.
        # The old single finding said both in one breath and read as
        # a contradiction.
        confidence = (
            resolution.confidence.value if resolution.confidence else "UNKNOWN"
        )
        identity_evidence = (
            "token→pools response for this mint"
            + (
                f" ({'; '.join(identity_evidence_refs)})"
                if identity_evidence_refs
                else ""
            )
        )
        if degraded_mode:
            findings.append(
                "- VERIFIED — token identity (mint): the mint address is "
                "the token's identity (the mint is the token), with "
                f"{len(resolution.base_side_pools)} base-side pool(s) "
                "discovered via independent Solana RPC (degraded "
                "mode — CoinGecko unavailable). Evidence: Solana "
                "pool-discovery record"
                + (
                    f" ({'; '.join(identity_evidence_refs)})"
                    if identity_evidence_refs
                    else ""
                )
                + ". Limitation: name/symbol matching is not "
                "identity proof."
            )
        else:
            findings.append(
                "- VERIFIED — token identity (mint): the mint address is "
                "the token's identity (the mint is the token), with "
                f"{len(resolution.base_side_pools)} base-side pool(s) "
                "returned by CoinGecko. Evidence: "
                f"{identity_evidence}. Limitation: name/symbol matching "
                "is not identity proof."
            )
        findings.append(
            "- UNKNOWN — whether this mint is the original token or a "
            f"copycat: {originality_finding_text}"
        )
    if degraded_mode:
        coverage = coingecko_coverage or {}
        findings.append(
            "- UNKNOWN — CoinGecko market coverage: "
            f"{coverage.get('reason') or 'CoinGecko data was unavailable in this check.'} "
            "No market data is presented in this report; a later "
            "investigation can complete this coverage when "
            "CoinGecko is available."
        )
    if solana_mint is not None:
        if solana_mint.get("error"):
            findings.append(
                "- UNKNOWN — on-chain mint (Solana RPC): the mint "
                f"lookup failed ({solana_mint['error']}). No on-chain "
                "mint facts are reported."
            )
        else:
            supply = solana_mint.get("supply")
            supply_text = (
                f"{supply:,} raw units"
                if isinstance(supply, int)
                else "UNKNOWN"
            )
            mint_auth = solana_mint.get("mint_authority")
            freeze_auth = solana_mint.get("freeze_authority")
            findings.append(
                "- OBSERVED — on-chain mint (Solana RPC): supply "
                f"{supply_text}, decimals {solana_mint.get('decimals')}, "
                "mint authority "
                + (mint_auth if mint_auth else "disabled (none)")
                + ", freeze authority "
                + (freeze_auth if freeze_auth else "disabled (none)")
                + ". Evidence: Solana RPC `getAccountInfo` for this "
                "mint. Limitation: mint facts describe the token "
                "account only; they establish no pools, no market "
                "activity, and no originality."
            )
    if largest_md_finding is not None:
        findings.append(largest_md_finding)
    if resolution.pools:
        measurable_n = len(resolution.measurable_candidates)
        if degraded_mode:
            findings.append(
                "- OBSERVED — pool set (Solana RPC): "
                f"{len(resolution.pools)} pool(s) discovered on-chain, "
                f"of which {measurable_n} "
                f"{'is a' if measurable_n == 1 else 'are'} D-19 "
                "measurable candidates; none was measured in this "
                "check (Route C needs CoinGecko trades). Evidence: "
                "pool addresses listed in §2. Limitation: only "
                "Raydium AMM V4 + PumpSwap were searched; pools on "
                "other programs were not searched, and an "
                "incomplete search is not proof no other pools exist."
            )
        else:
            findings.append(
                "- OBSERVED — pool set: "
                f"{len(resolution.pools)} pool(s) discovered, of which "
                f"{measurable_n} "
                f"{'is a' if measurable_n == 1 else 'are'} D-19 "
                "measurable candidates. Evidence: pool addresses listed "
                "in §2. Limitation: the search is provider-bounded; an "
                "incomplete search is not proof no other pools exist."
            )
    if degraded_mode:
        for pool_fact in solana_pool_facts:
            address = pool_fact.get("address") or "UNKNOWN"
            if pool_fact.get("vault_balances_verified"):
                base_amount = pool_fact.get("base_vault_amount_raw")
                quote_amount = pool_fact.get("quote_vault_amount_raw")
                findings.append(
                    "- OBSERVED — current vault balances for "
                    f"`{address}`: base "
                    + (
                        f"{base_amount:,} raw units"
                        if isinstance(base_amount, int)
                        else "UNKNOWN"
                    )
                    + ", quote "
                    + (
                        f"{quote_amount:,} raw units"
                        if isinstance(quote_amount, int)
                        else "UNKNOWN"
                    )
                    + f" (observed "
                    f"{pool_fact.get('vault_balances_observed_at') or 'UNKNOWN'}"
                    "). Evidence: Solana RPC vault token accounts, "
                    "mints verified against the pool account. "
                    "Limitation: current balances only — not a "
                    "T-anchored liquidity measurement, and no USD "
                    "value (no market price was available)."
                )
            elif pool_fact.get("vault_balance_error"):
                findings.append(
                    "- UNKNOWN — current vault balances for "
                    f"`{address}`: the vault lookup failed "
                    f"({pool_fact['vault_balance_error']}). No "
                    "balance is reported for this pool."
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
                f"{_fmt_usd(obs.boundary_liquidity_usd) or 'UNKNOWN'} USD "
                f"at the boundary transaction `{obs.boundary_tx_hash}`, "
                f"classified EXACT under rules "
                f"{obs.classification_version}. Limitation: the boundary "
                "balance is the liquidity seconds before T as verified "
                "by the intervening walk; it is a measurement, not a "
                "safety claim."
            )
        else:
            findings.append(
                f"- OBSERVED — boundary liquidity for `{obs.pool}`: "
                f"{_fmt_usd(obs.boundary_liquidity_usd) or 'UNKNOWN'} USD "
                f"at `{obs.boundary_tx_hash or 'no boundary trade'}`, "
                f"classified {obs.classification or 'UNCLASSIFIED'}. "
                "Limitation: a non-EXACT measurement cannot support "
                "a conclusion beyond insufficient evidence."
            )
    if not findings:
        findings.append("- UNKNOWN — no findings: nothing was established.")
    lines.extend(findings)
    lines.append("")

    # Structured findings (BEI-2026-12-04-01): the §6 findings above
    # exist only as Markdown strings. The assistant fallback and the
    # Understand/Verify experience need them as data — same label,
    # subject, text, and evidence refs — so both modes can show
    # identical findings from the report JSON instead of re-parsing
    # prose. Built from the same inputs as the §6 lines above (same
    # branches, same values); a test asserts the two agree in count
    # and label order so they cannot drift silently. The evidence
    # refs are the real refs where they exist (observation refs,
    # pool addresses); the identity finding's refs are the stored
    # CoinGecko token→pools artifact reference (WS3, §7.1), passed
    # in as ``identity_evidence_refs`` — empty only on the
    # could_not_run path, where no token→pools response exists and
    # the identity finding is UNKNOWN with an explicit explanation.
    structured_findings: list[dict] = []
    if resolution.confidence is Confidence.UNRESOLVED:
        structured_findings.append({
            "label": "UNKNOWN",
            "subject": "token identity",
            "text": (
                "the mint could not be verified on-chain and "
                "CoinGecko was unavailable, so the mint was not "
                "resolved to a single token with attested pools."
                if degraded_mode
                else "the mint could not be resolved to a single token "
                "with attested pools."
            ),
            # The artifact ref when a token→pools response was
            # actually fetched and stored (e.g. quote-side pools
            # only): the response is the evidence for this
            # finding. Empty only on the could_not_run path,
            # where no response exists.
            "evidence_refs": list(identity_evidence_refs),
            "limitation": "no downstream conclusion is possible.",
        })
    else:
        structured_findings.append({
            "label": "VERIFIED",
            "subject": "token identity (mint)",
            "text": (
                "the mint address is the token's identity, with "
                f"{len(resolution.base_side_pools)} base-side pool(s) "
                + (
                    "discovered via independent Solana RPC "
                    "(degraded mode — CoinGecko unavailable)."
                    if degraded_mode
                    else "returned by CoinGecko."
                )
            ),
            "evidence_refs": list(identity_evidence_refs),
            "limitation": "name/symbol matching is not identity proof.",
        })
        # C4 F2: the originality question is a separate finding from
        # the identity fact — the mint IS the token (verified), but
        # whether it is the original rather than a copycat is capped
        # at MEDIUM with no creation signature for the pools
        # (unknown). When the creator is identified, the finding
        # names the wallet (same sentence as the Markdown line
        # above); originality itself stays UNKNOWN. The text is
        # composed once above (``originality_finding_text``) so the
        # Markdown line and this structured finding cannot drift.
        structured_findings.append({
            "label": "UNKNOWN",
            "subject": (
                "whether this mint is the original token or a copycat"
            ),
            "text": originality_finding_text,
            "evidence_refs": [],
            "limitation": None,
        })
    if degraded_mode:
        coverage = coingecko_coverage or {}
        structured_findings.append({
            "label": "UNKNOWN",
            "subject": "CoinGecko market coverage",
            "text": (
                f"{coverage.get('reason') or 'CoinGecko data was unavailable in this check.'} "
                "No market data is presented in this report; a later "
                "investigation can complete this coverage when "
                "CoinGecko is available."
            ),
            "evidence_refs": [],
            "limitation": None,
        })
    if solana_mint is not None:
        if solana_mint.get("error"):
            structured_findings.append({
                "label": "UNKNOWN",
                "subject": "on-chain mint (Solana RPC)",
                "text": (
                    "the mint lookup failed "
                    f"({solana_mint['error']}). No on-chain mint "
                    "facts are reported."
                ),
                "evidence_refs": [],
                "limitation": None,
            })
        else:
            supply = solana_mint.get("supply")
            supply_text = (
                f"{supply:,} raw units"
                if isinstance(supply, int)
                else "UNKNOWN"
            )
            mint_auth = solana_mint.get("mint_authority")
            freeze_auth = solana_mint.get("freeze_authority")
            structured_findings.append({
                "label": "OBSERVED",
                "subject": "on-chain mint (Solana RPC)",
                "text": (
                    f"supply {supply_text}, decimals "
                    f"{solana_mint.get('decimals')}, mint authority "
                    + (mint_auth if mint_auth else "disabled (none)")
                    + ", freeze authority "
                    + (freeze_auth if freeze_auth else "disabled (none)")
                    + "."
                ),
                "evidence_refs": [
                    f"Solana RPC getAccountInfo for {mint}"
                ],
                "limitation": (
                    "mint facts describe the token account only; "
                    "they establish no pools, no market activity, "
                    "and no originality."
                ),
            })
    if largest_structured_finding is not None:
        structured_findings.append(largest_structured_finding)
    if resolution.pools:
        if degraded_mode:
            structured_findings.append({
                "label": "OBSERVED",
                "subject": "pool set (Solana RPC)",
                "text": (
                    f"{len(resolution.pools)} pool(s) discovered "
                    "on-chain, of which "
                    f"{len(resolution.measurable_candidates)} are D-19 "
                    "measurable candidates; none was measured in "
                    "this check (Route C needs CoinGecko trades)."
                ),
                "evidence_refs": [p.address for p in resolution.pools],
                "limitation": (
                    "only Raydium AMM V4 + PumpSwap were searched; "
                    "pools on other programs were not searched, and "
                    "an incomplete search is not proof no other "
                    "pools exist."
                ),
            })
        else:
            structured_findings.append({
                "label": "OBSERVED",
                "subject": "pool set",
                "text": (
                    f"{len(resolution.pools)} pool(s) discovered, of which "
                    f"{len(resolution.measurable_candidates)} are D-19 "
                    "measurable candidates."
                ),
                "evidence_refs": [p.address for p in resolution.pools],
                "limitation": (
                    "the search is provider-bounded; an incomplete search "
                    "is not proof no other pools exist."
                ),
            })
    if degraded_mode:
        for pool_fact in solana_pool_facts:
            address = pool_fact.get("address") or "UNKNOWN"
            if pool_fact.get("vault_balances_verified"):
                base_amount = pool_fact.get("base_vault_amount_raw")
                quote_amount = pool_fact.get("quote_vault_amount_raw")
                structured_findings.append({
                    "label": "OBSERVED",
                    "subject": f"current vault balances for {address}",
                    "text": (
                        "base "
                        + (
                            f"{base_amount:,} raw units"
                            if isinstance(base_amount, int)
                            else "UNKNOWN"
                        )
                        + ", quote "
                        + (
                            f"{quote_amount:,} raw units"
                            if isinstance(quote_amount, int)
                            else "UNKNOWN"
                        )
                        + f" (observed "
                        f"{pool_fact.get('vault_balances_observed_at') or 'UNKNOWN'}"
                        ")."
                    ),
                    "evidence_refs": [
                        f"Solana RPC vault token accounts for {address}"
                    ],
                    "limitation": (
                        "current balances only — not a T-anchored "
                        "liquidity measurement, and no USD value (no "
                        "market price was available)."
                    ),
                })
            elif pool_fact.get("vault_balance_error"):
                structured_findings.append({
                    "label": "UNKNOWN",
                    "subject": f"current vault balances for {address}",
                    "text": (
                        "the vault lookup failed "
                        f"({pool_fact['vault_balance_error']}). No "
                        "balance is reported for this pool."
                    ),
                    "evidence_refs": [],
                    "limitation": None,
                })
    for obs in observations:
        if obs.error:
            structured_findings.append({
                "label": "UNKNOWN",
                "subject": f"liquidity for {obs.pool}",
                "text": (
                    f"the measurement failed ({obs.error}). No "
                    "liquidity figure is reported for this pool."
                ),
                "evidence_refs": [],
                "limitation": None,
            })
        elif obs.classification == "EXACT":
            structured_findings.append({
                "label": "VERIFIED",
                "subject": f"boundary liquidity for {obs.pool}",
                "text": (
                    f"{obs.boundary_liquidity_usd} USD at the boundary "
                    f"transaction {obs.boundary_tx_hash}, classified "
                    f"EXACT under rules {obs.classification_version}."
                ),
                "evidence_refs": list(obs.evidence_refs),
                "limitation": (
                    "the boundary balance is the liquidity seconds "
                    "before T as verified by the intervening walk; it "
                    "is a measurement, not a safety claim."
                ),
            })
        else:
            structured_findings.append({
                "label": "OBSERVED",
                "subject": f"boundary liquidity for {obs.pool}",
                "text": (
                    f"{obs.boundary_liquidity_usd or 'UNKNOWN'} USD at "
                    f"{obs.boundary_tx_hash or 'no boundary trade'}, "
                    f"classified {obs.classification or 'UNCLASSIFIED'}."
                ),
                "evidence_refs": list(obs.evidence_refs),
                "limitation": (
                    "a non-EXACT measurement cannot support a "
                    "conclusion beyond insufficient evidence."
                ),
            })
    if not structured_findings:
        structured_findings.append({
            "label": "UNKNOWN",
            "subject": "no findings",
            "text": "nothing was established.",
            "evidence_refs": [],
            "limitation": None,
        })

    # 7. Unknowns and limitations
    lines.append("## 7. Unknowns and limitations")
    lines.append("")
    # F14: lead with the unknowns specific to this check, then the
    # standing bullets. The boilerplate is correct and stays; it must
    # not drown the report-specific unknowns.
    lines.append("This check's unknowns:")
    measured_n = len([o for o in observations if o.error is None])
    unmeasured_n = len(resolution.pools) - measured_n
    specifics: list[str] = []
    if degraded_mode:
        coverage = coingecko_coverage or {}
        specifics.append(
            "- CoinGecko data was unavailable in this check "
            f"({coverage.get('kind') or 'unknown'}): "
            f"{coverage.get('reason') or 'no CoinGecko data was available.'} "
            "Identity and pools were established from independent "
            "Solana evidence instead (see §1/§2/§5); no market "
            "intelligence is claimed. "
            f"{coverage.get('recovery') or ''}"
        )
        specifics.append(
            "- Only Raydium AMM V4 + PumpSwap pools were searched "
            "on-chain. Pools on other programs were not searched; "
            "absence from §2 is not proof no other pools exist."
        )
        specifics.append(
            "- Vault balances in §5 are current observations at "
            "the observation time, not T-anchored liquidity "
            "measurements, and carry no USD value."
        )
    elif resolution.pools_error:
        specifics.append(
            "- CoinGecko data was unavailable in this check: token "
            "identity, pool discovery and market intelligence could "
            "not be established from CoinGecko. No market-"
            "intelligence claim is made; any on-chain mint facts "
            "in §1/§5 are independent Solana evidence and do not "
            "replace CoinGecko data."
        )
    if resolution.pools and unmeasured_n > 0:
        specifics.append(
            f"- {unmeasured_n} of {len(resolution.pools)} discovered "
            "pool(s) have no measured liquidity."
        )
    if largest is None:
        specifics.append(
            "- Largest token accounts were not retrieved in this "
            "check: no largest-accounts lookup ran, so who holds "
            "the token is UNKNOWN."
        )
    elif largest.get("error"):
        specifics.append(
            "- Largest token accounts are UNKNOWN: the lookup "
            f"failed ({largest['error']}). No account list is "
            "reported."
        )
    # Holder count: established by a completed census, else
    # UNKNOWN with the reason (a failed census, or no census
    # lookup at all — the largest-accounts read lists the
    # largest accounts, not how many holders exist).
    if census is not None and census.get("status") == "complete":
        pass
    elif census is not None:
        specifics.append(
            "- Holder count is UNKNOWN: the holder-census lookup "
            f"did not complete ({census.get('error') or census.get('status')}). "
            "No holder count is reported."
        )
    elif largest is not None and not largest.get("error"):
        specifics.append(
            "- Holder count is UNKNOWN: the largest-accounts read "
            f"lists the {largest['accounts_returned']} largest "
            "token accounts, not how many holders exist. No "
            "holder-census lookup ran in this check."
        )
    # Owner scan: established by a completed scan, else UNKNOWN
    # with the reason — the provider lists then stand on their
    # own, unverified against the chain. In degraded mode no
    # scan runs by design (no provider pool list to cross-check)
    # and the degraded path's own pool discovery stands, so
    # nothing is recorded here.
    if not degraded_mode:
        if scan is not None and scan.get("status") == "complete":
            pass
        elif scan is not None:
            specifics.append(
                "- Pool-list completeness is UNKNOWN: the owner "
                "scan did not complete "
                f"({scan.get('error') or scan.get('status')}). "
                "No on-chain pool list is reported."
            )
        else:
            specifics.append(
                "- Pool-list completeness is UNKNOWN: no owner "
                "scan ran in this check, so the provider pool "
                "lists were not checked against the chain."
            )
    # Transfer trace: established by a trace that ran (complete
    # or incomplete — an incomplete trace's transfers are OBSERVED
    # facts about its stated windows); a BOUNDED window is an
    # unknown for the history outside it. Otherwise UNKNOWN with
    # the reason. The trace runs on the normal and degraded
    # paths alike (Helius RPC only), so this line is not
    # degraded-gated.
    if trace is not None and trace.get("status") in (
        "complete", "incomplete"
    ):
        for target in trace.get("targets") or []:
            if not target.get("window_complete"):
                specifics.append(
                    "- Transfer trace is BOUNDED for the "
                    f"{target.get('role') or 'traced'} wallet "
                    f"`{target.get('wallet')}`: the walked window "
                    "is "
                    f"{target.get('window_oldest') or 'UNKNOWN'} → "
                    f"{target.get('window_newest') or 'UNKNOWN'}; "
                    "transfers before "
                    f"{target.get('window_oldest') or 'UNKNOWN'} "
                    "are not established."
                )
    elif trace is not None:
        specifics.append(
            "- Transfer trace is UNKNOWN: "
            f"{trace.get('error') or trace.get('status')}. "
            "No transfers are reported."
        )
    else:
        specifics.append(
            "- Transfer trace is UNKNOWN: no transfer-trace lookup "
            "ran in this check, so no transfers are reported."
        )
    # Route 3: the GeckoTerminal cross-check is a limitation of
    # its own when it ran — it cannot surface inactive pools and
    # does not close the identified-only measurement gap — and an
    # inconclusive outcome when it failed. When no cross-check
    # ran (gt_result None) there is nothing to record here.
    if gt_result is not None:
        if gt_result.get("status") == "ok":
            specifics.append(
                "- Pool-list cross-check: the GeckoTerminal list is "
                "a second source for the CoinGecko pool list, not a "
                "more complete discovery — it cannot surface "
                "inactive pools, and it does not close the "
                "identified-only measurement gap (D-19 scope, not "
                "discovery)."
            )
        else:
            specifics.append(
                "- Pool-list cross-check is INCONCLUSIVE: "
                f"{gt_result.get('error') or 'the GeckoTerminal lookup did not complete'} "
                "The CoinGecko list stands on its own; no pool was "
                "added or removed on the basis of this check."
            )
    # Route 2 narrow: the current-liquidity read is a gap of its
    # own when it did not run, failed, or could not be priced.
    for obs in observations:
        if obs.error is not None:
            continue
        current = obs.current_liquidity
        if current is None:
            specifics.append(
                "- Current liquidity for the measured pool was not "
                "read in this check: no current vault-balance read "
                "ran, so the liquidity now is UNKNOWN."
            )
        elif current.get("error"):
            specifics.append(
                "- Current liquidity for the measured pool is "
                f"UNKNOWN: the vault-balance lookup failed "
                f"({current['error']}). No partial figure is "
                "reported."
            )
        elif current.get("liquidity_usd") is None:
            specifics.append(
                "- Current liquidity for the measured pool has no "
                "USD total: "
                f"{current.get('unpriced_reason') or 'a price was not available'}"
                ". The vault balances are reported in native units "
                "in §4."
            )
    if any(
        not s.volume_complete and s.trade_count is not None
        for s in market_summaries
    ):
        specifics.append(
            "- Market volume is a PARTIAL lower bound (see §3); the "
            "true window total is unknown."
        )
    if any(
        "not available" in (s.ohlcv_status or "").lower()
        for s in market_summaries
    ):
        specifics.append("- OHLCV was not available in this check (see §3).")
    if resolution.confidence is Confidence.MEDIUM:
        _unattested = [
            p.address for p in resolution.record.pools
            if p.creation_signature is None
        ]
        specifics.append(
            "- Identity confidence is capped at MEDIUM: the pools have "
            "no creation signature of their own."
            + (
                " Unattested pool(s): "
                + ", ".join(f"`{a}`" for a in _unattested)
                + "."
                if _unattested and pool_creations is not None
                else ""
            )
        )
    if isinstance(pool_creations, dict) and pool_creations.get("status") in (
        "partial", "incomplete",
    ):
        _failed = [
            _entry.get("pool")
            for _entry in (pool_creations.get("pools") or {}).values()
            if isinstance(_entry, dict)
            and _entry.get("status") == "failed"
            and _entry.get("pool")
        ]
        if _failed:
            specifics.append(
                "- Pool creation lookup FAILED for: "
                + ", ".join(f"`{a}`" for a in _failed)
                + " — the lookup failed (see §6); no creation "
                "signature is claimed for those pools."
            )
    if specifics:
        lines.extend(specifics)
    else:
        lines.append(
            "- None specific to this check beyond the standing "
            "limitations below."
        )
    lines.append("")
    # F3: the standing lineage line follows the note — a
    # Pump.fun-launched token is "not applicable", anything else
    # keeps the honest UNKNOWN.
    if LAUNCHLAB_NOT_APPLICABLE_PUMPFUN in (resolution.launchpad_note or ""):
        lines.append(
            "- LaunchLab lineage: not applicable — launched on Pump.fun (see §1)."
        )
    else:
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
    # D-PROD-1: the standing OHLCV line is true only when no candles
    # were retrieved in this check. When any pool's OHLCV series is
    # present (§3 reports it as available), the blanket claim would
    # contradict §3, so it is omitted. The signal is the retrieved
    # candles themselves, the same signal the available state uses.
    if not any(s.ohlcv_candles for s in market_summaries):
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

    # 9. Suggested next investigations (F13) — a deterministic mapping
    # from the report's own gaps to named next steps. No new data, no
    # new inference; each item states its blocker where one exists.
    lines.append("## 9. Suggested next investigations")
    lines.append("")
    next_steps: list[str] = []
    if degraded_mode:
        next_steps.append(
            "- Re-run this investigation when CoinGecko is available "
            "to complete market coverage (identity, pool discovery, "
            "market summary and Route C measurement). Blocker: "
            "CoinGecko was unavailable in this check (see §7)."
        )
    # F3: the migration-link step fires only when no attested link
    # exists in this check — a fresh run that attests the link in §1
    # must not also ask for it in §9. The wording names the actual
    # lineage question: the Pump.fun migration for a Pump.fun-launched
    # token, the LaunchLab lineage when the origin is unknown. Any
    # other note value (e.g. a test fixture with no open gap) adds
    # no step.
    attested_links = [
        p
        for p in resolution.record.pools
        if p.migration is not None and p.migration.is_attested()
    ]
    if not attested_links:
        if LAUNCHLAB_NOT_APPLICABLE_PUMPFUN in (
            resolution.launchpad_note or ""
        ):
            next_steps.append(
                "- Establish an attested Pump.fun migration link (slot + signature) "
                "for this token's migration to its trading pool, or confirm none exists. "
                "Blocker: no attested migration link was established in this check."
            )
        elif "UNKNOWN" in (resolution.launchpad_note or ""):
            next_steps.append(
                "- Establish an attested migration link (slot + signature) "
                "for the LaunchLab lineage, or confirm none exists. "
                "Blocker: no attested-link source exists in the current check."
            )
    unmeasured_n = len(resolution.pools) - len(
        [o for o in observations if o.error is None]
    )
    if resolution.pools and unmeasured_n > 0:
        next_steps.append(
            f"- Measure the next measurable pool or extend the "
            f"measurement scope: {unmeasured_n} pool(s) were identified "
            "but not measured in this check."
        )
    if any(
        not s.volume_complete and s.trade_count is not None
        for s in market_summaries
    ):
        next_steps.append(
            "- Complete the market window (checkpoint resume across "
            "checks) or compare with a recent window."
        )
    if any(
        "not available" in (s.ohlcv_status or "").lower()
        for s in market_summaries
    ):
        next_steps.append(
            "- OHLCV was not available in this check; do not substitute "
            "another pool's candles."
        )
    if resolution.confidence is Confidence.MEDIUM:
        _unattested = [
            p.address for p in resolution.record.pools
            if p.creation_signature is None
        ]
        _unattested_text = (
            " Unattested pool(s): "
            + ", ".join(f"`{a}`" for a in _unattested)
            + "."
            if _unattested and pool_creations is not None
            else ""
        )
        next_steps.append(
            "- Obtain a creation signature to lift the identity "
            "confidence cap (one per pool)."
            f"{_unattested_text}"
        )
    # Pool-creation lookup gap: a record that exists but is not
    # complete is a named next step with its blocker (an
    # incomplete walk resumes in a later investigation).
    if isinstance(pool_creations, dict) \
            and pool_creations.get("status") == "incomplete":
        next_steps.append(
            "- Complete the pool-creation lookup. Blocker: the "
            "oldest-signature walk is incomplete "
            f"({pool_creations.get('pages_walked', 0)} page(s) walked "
            "at the per-run budget; resume in a later investigation)."
        )
    # Same-symbol ordering gap: an incomplete or failed search is a
    # named next step — it never supports a "no earlier mint
    # exists" claim, so the ordering stays UNKNOWN until a
    # complete search runs.
    if isinstance(originality, dict) \
            and originality.get("status") in ("incomplete", "failed"):
        next_steps.append(
            "- Complete the same-symbol first-creation search. "
            f"Blocker: {originality.get('error') or 'the search did not complete'} "
            "(see §10)."
        )
    # The creator gap: a creator record that exists but is not
    # complete is a named next step with its blocker (an
    # incomplete walk resumes in a later investigation). When
    # no creator lookup ran at all there is no step — that state
    # only arises with a client that cannot do the lookup, and
    # the §10 creator fact already records it.
    if isinstance(creator, dict) and creator.get("status") != "complete":
        if creator.get("status") == "incomplete":
            creator_blocker = (
                "the creation-signature walk is incomplete "
                f"({creator.get('pages_walked', 0)} page(s) walked "
                "at the per-run budget; resume in a later "
                "investigation)"
            )
        else:
            creator_blocker = (
                creator.get("error")
                or "the creator lookup did not complete"
            )
        next_steps.append(
            "- Identify the token's creator. Blocker: "
            f"{creator_blocker} (see §10)."
        )
    if largest is None or largest.get("error"):
        next_steps.append(
            "- Retrieve the largest token accounts for this token. "
            "Blocker: the largest-accounts lookup did not run or "
            "failed in this check (see §7)."
        )
    elif census is None or census.get("status") != "complete":
        # The holder count is still open: a failed census names
        # its blocker; no census lookup ran at all otherwise.
        # A completed census closes this step.
        census_blocker = (
            census.get("error")
            if census is not None and census.get("error")
            else "no holder-census lookup ran in this check"
        )
        next_steps.append(
            "- Establish the holder count for this token. Blocker: "
            f"{census_blocker} (see §10)."
        )
    # The transfer-trace gap: a trace that ran but is incomplete
    # names its blocker (the per-run signature budget; the walk
    # resumes in a later investigation). When no trace lookup ran
    # at all — and the creator IS identified, so targets exist —
    # there is a step too. When the creator is not identified the
    # creator step above already covers it.
    if isinstance(creator, dict) and creator.get("status") == "complete":
        if trace is not None and trace.get("status") == "incomplete":
            next_steps.append(
                "- Extend the transfer-trace window for this token. "
                "Blocker: the per-wallet walk hit its per-run "
                "signature budget; resume in a later investigation "
                "(see §10)."
            )
        elif trace is None or trace.get("status") in (
            "failed", "not_attempted"
        ):
            trace_blocker = (
                trace.get("error")
                if trace is not None and trace.get("error")
                else "no transfer-trace lookup ran in this check"
            )
            next_steps.append(
                "- Trace the observed direct transfers for the "
                "creator wallet and the other creation-transaction "
                f"participants. Blocker: {trace_blocker} (see §10)."
            )
    # Route 2 narrow: a missing, failed or unpriced current
    # read is a gap with a named next step, like the other gaps.
    if any(
        o.error is None
        and (
            o.current_liquidity is None
            or o.current_liquidity.get("error")
            or o.current_liquidity.get("liquidity_usd") is None
        )
        for o in observations
    ):
        next_steps.append(
            "- Read the measured pool's current vault balances to "
            "establish its current liquidity. Blocker: the "
            "current-liquidity read did not run, failed, or could "
            "not be priced in this check (see §4/§7)."
        )
    # Route 4 fix (verifier note): the old `elif largest is not
    # None:` was always true here, so the identity step below it
    # could never run. It is now a separate step, added whenever
    # identity is LOW or UNRESOLVED.
    if resolution.confidence in (Confidence.LOW, Confidence.UNRESOLVED):
        next_steps.append(
            "- Establish the token's identity with attested pools before "
            "drawing any conclusion."
        )
    if next_steps:
        lines.extend(next_steps)
    else:
        lines.append(
            "- No open investigations follow from this check's gaps."
        )
    lines.append("")

    # 10. Risk-relevant facts (Route 4) — the facts that bear on
    # risk, each with its value, evidence, observation time and
    # classification, plus a plain-language line saying what it
    # means and what it does not establish. Rendered from the
    # single ``risk_facts`` list built above, so the Markdown and
    # the JSON record cannot disagree. Facts only: this section
    # states what was established and what was not, and draws no
    # risk conclusion — see the verdict above.
    lines.append("## 10. Risk-relevant facts")
    lines.append("")
    lines.append(
        "Facts that bear on risk, each with its value, evidence, "
        "observation time and classification. This section states "
        "facts only; it draws no risk conclusion."
    )
    # Insight 08: the written disclaimer for the underused-
    # evidence checks — passing them proves nothing about risk.
    lines.append(UNDERUSED_EVIDENCE_DISCLAIMER)
    lines.append("")
    for fact in risk_facts:
        value_text = fact["value"]
        if fact["address"]:
            value_text += f" (`{fact['address']}`)"
        lines.append(f"### {fact['subject']}")
        lines.append("")
        lines.append(f"- Classification: **{fact['classification']}**")
        lines.append(f"- Value: {value_text}")
        lines.append(
            f"- Evidence: {fact['evidence']} (observed "
            f"{fact['observed_at_utc']})"
        )
        lines.append(f"- What this means: {fact['means']}")
        lines.append(
            f"- What this does not establish: "
            f"{fact['does_not_establish']}"
        )
        lines.append("")
    lines.append("")

    # 11. Source disagreements (Insight 03) — both values for
    # every compared pair; a disagreement is UNKNOWN, never
    # resolved silently.
    disagreements = detect_disagreements(
        resolution=resolution,
        solana_mint=solana_mint,
        geckoterminal_pools=gt_result,
        observations=observations,
        generated_at=generated_at,
        executability=executability,
        spot_observed_at_utc=spot_observed_at_utc,
    )
    disagreement_lines, disagreement_records = (
        render_disagreement_section(disagreements)
    )
    lines.extend(disagreement_lines)

    # R1 conclusion (readability programme, founder D1):
    # computed from the same values the data dict below serialises
    # (verdict, verdict_reason, identity, market, observations,
    # census/scan/trace, degraded mode, errors, plus the §10 risk
    # facts, §11 disagreements, creator and originality the R1
    # builder reads) — the verdict above is untouched; this only
    # assesses what the engine already established.
    conclusion = conclusion_from_report_data({
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "identity": resolution.to_dict(),
        "market": [s.to_dict() for s in market_summaries],
        "liquidity_observations": [o.to_dict() for o in observations],
        "holder_census": census,
        "largest_accounts": largest,
        "owner_scan": scan,
        "transfer_trace": trace,
        "degraded_mode": degraded_mode,
        "coingecko_coverage": coingecko_coverage,
        "errors": errors,
        # R1 inputs — existing report fields only, passed through
        # so the stored-dict builder and build_report derive the
        # same conclusion from the same data. The normalized lock
        # record is included so the build-time conclusion and the
        # stored-dict derivation agree on whether the lock status
        # is determined.
        "liquidity_lock": lock,
        "solana_mint": solana_mint,
        "underused_evidence": {
            "token_extensions": token_extensions,
            "top_trader_flow": top_trader_flow,
            "dev_holding": dev_holding,
            "wash_tape": wash_tape,
        },
        "risk_facts": risk_facts,
        "disagreements": disagreement_records,
        "creator": creator,
        "originality": originality,
    })

    # 12. Adversarial review (Ko-Rema bounded first slice) —
    # each material finding challenged with the evidence in this
    # record before the report is served. Built from the same
    # values the data dict below serialises, so the Markdown,
    # the JSON record and the serve-time derivation for stored
    # records cannot disagree. Report-only: it never edits the
    # conclusion; a failed challenge is recorded and revision
    # goes through R6 on a follow-up investigation.
    adversarial_review = build_adversarial_review({
        "verdict": verdict,
        "conclusion": conclusion,
        "identity": resolution.to_dict(),
        "liquidity_lock": lock,
        "holder_census": census,
        "risk_facts": risk_facts,
        "disagreements": disagreement_records,
        "executability": executability,
        "executable_liquidity": executable_liquidity,
        # Manipulation-cost section: the built dict, same value
        # serialised into the data dict below, so generation-time
        # and serve-time reviews challenge the same figures;
        # serve time passes the full stored report,
        # manipulation_cost included (derived first when absent).
        "manipulation_cost": manipulation_cost,
    })
    lines.extend(render_adversarial_lines(adversarial_review))

    # Attribution footer (founder decision 3, FD-2026-12-04-05):
    # "Powered by CoinGecko" with a link wherever CoinGecko-derived
    # market data is presented, and Solana evidence distinguished
    # from it. When CoinGecko data was unavailable, the footer says
    # so instead of attributing data that is not there. The footer
    # travels with the stored Markdown + JSON to the web interface,
    # Telegram reports, API responses and MCP outputs.
    has_coingecko_data = (
        bool(market_summaries)
        or resolution.name is not None
        or (
            bool(resolution.pools)
            and resolution.pools_source == "coingecko"
        )
    )
    has_solana_evidence = (
        bool(observations)
        or bool(evidence_entries)
        or bool(rpc_pool_facts)
        or bool(solana_mint and not solana_mint.get("error"))
        or bool(largest and not largest.get("error"))
        or bool(census and census.get("status") == "complete")
        or bool(trace and trace.get("status") in (
            "complete", "incomplete"))
        or bool(
            isinstance(creator, dict)
            and creator.get("status") == "complete"
        )
    )
    lines.append("---")
    lines.append("")
    if has_coingecko_data:
        lines.append(
            "Market data: Powered by CoinGecko "
            f"({COINGECKO_ATTRIBUTION_URL})."
        )
    else:
        lines.append(
            "Market data: CoinGecko data was unavailable in this "
            "check; no CoinGecko-derived market data is presented."
        )
    if has_solana_evidence:
        lines.append(
            "On-chain evidence: independent Solana RPC observations."
        )
    if gt_result is not None:
        # Route 3: the GeckoTerminal list is a second API source,
        # not Solana RPC evidence — it gets its own attribution
        # line and never counts toward has_solana_evidence above.
        lines.append(
            "Pool list cross-check: GeckoTerminal (free endpoint, "
            "second source for the CoinGecko pool list)."
        )
    if executability is not None:
        # Insight 04: the exit simulation quotes Jupiter; no swap
        # was executed and no token was bought or sold.
        lines.append(
            "Exit simulation: Jupiter Swap API v1 quote endpoint "
            "(keyless; quotes only, no swap executed)."
        )
    lines.append("")

    markdown = "\n".join(lines)
    data = {
        "mint": mint,
        "generated_at_utc": generated_at,
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "conclusion": conclusion,
        "verdict_rule": (
            "When token identity is unresolved or LOW, required "
            "evidence is missing, a required retrieval fails, or "
            "any liquidity measurement is not EXACT, the verdict "
            "is INSUFFICIENT EVIDENCE; otherwise the verdict is a "
            "plain-language summary of the checks actually run."
        ),
        "attribution": {
            "market_data": (
                COINGECKO_ATTRIBUTION
                if has_coingecko_data
                else "CoinGecko data unavailable in this check"
            ),
            "on_chain_evidence": (
                SOLANA_ATTRIBUTION if has_solana_evidence else None
            ),
        },
        "solana_mint": solana_mint,
        "largest_accounts": largest,
        "holder_census": census,
        "owner_scan": scan,
        "liquidity_lock": lock,
        "transfer_trace": trace,
        "creator": creator,
        "underused_evidence": {
            "token_extensions": token_extensions,
            "top_trader_flow": top_trader_flow,
            "dev_holding": dev_holding,
            "wash_tape": wash_tape,
        },
        "pool_creations": pool_creations,
        "originality": originality,
        "candidate_discovery": candidate_discovery,
        "degraded_mode": degraded_mode,
        "coingecko_coverage": coingecko_coverage,
        "solana_pools": solana_pool_facts,
        "geckoterminal_pools": gt_result,
        "sections": [
            "1. Token identity",
            "2. Pool overview",
            "3. Market activity",
            "4. Liquidity observations",
            "5. Relevant on-chain evidence",
            "6. Findings",
            "7. Unknowns and limitations",
            "8. Evidence references",
            "9. Suggested next investigations",
            "10. Risk-relevant facts",
            "11. Source disagreements",
            "12. Adversarial review",
        ],
        "identity": resolution.to_dict(),
        "market": [s.to_dict() for s in market_summaries],
        "liquidity_observations": [o.to_dict() for o in observations],
        "executability": executability,
        "executable_liquidity": executable_liquidity,
        "manipulation_cost": manipulation_cost,
        "findings": structured_findings,
        # L3 next steps (readability programme, Phase 1): the §9
        # list built above, serialised verbatim — the same list
        # object the Markdown renders, so the JSON and the
        # Markdown §9 cannot disagree. When no step follows from
        # this check's gaps, the single fallback line the
        # Markdown renders is serialised instead of an empty
        # list. No new inference, no new data: each bullet is
        # "- <step>[ Blocker: <blocker>]" exactly as built above.
        "next_steps": (
            next_steps
            if next_steps
            else ["- No open investigations follow from this check's gaps."]
        ),
        "risk_facts": risk_facts,
        "disagreements": disagreement_records,
        "adversarial_review": adversarial_review,
        "errors": errors,
        "evidence_entries": evidence_entries,
    }
    return CheckReport(
        mint=mint, verdict=verdict, verdict_reason=verdict_reason,
        markdown=markdown, data=data,
    )
