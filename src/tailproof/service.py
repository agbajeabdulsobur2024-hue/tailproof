"""The shared Tailproof intelligence engine (service layer).

One engine, many callers: the CLI (``scripts/tailproof_check.py``)
is a thin caller of :func:`check_mint`. Future interfaces (web,
Telegram, API, MCP) must call this same service — never rebuild
the investigation logic per interface. Deterministic intelligence
works without an LLM; no LLM work lives here or anywhere in this
milestone.

Pipeline (one mint check):

mint -> identity resolution -> pool discovery -> market summary
-> Route C liquidity measurement (+ intervening-activity walk)
-> classification -> static report (Markdown + JSON, written once
into the evidence store).

Provider access goes through the dedicated adapters
(:class:`CoinGeckoClient`, :class:`SolanaRpcClient`); CoinGecko
response formats are normalised at the adapter boundary
(``tailproof.providers.coingecko.client`` dataclasses and
``tailproof.market``), never scattered through this service.

Research boundaries (blueprint §21, authoritative): frozen
Signal A, D-19 scope, D-20/D-21 rules, D-22 synthesis. No
measurement is silently promoted to EXACT, no backtest runs on
inadmissible measurements, no Feb–Sep indexer.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

from .executability import simulate_exit, unknown_executability
from .experiments.eligibility import save_boundary_trade
from .experiments.evidence import EvidenceStore
from .identity.census import resolve_holder_census
from .identity.liquidity_lock import resolve_liquidity_lock
from .identity.creator import (
    resolve_creator,
    resolve_creator_holding,
)
from .identity.dev_holding import resolve_dev_holding
from .identity.originality import (
    discover_candidates,
    resolve_originality,
)
from .identity.owner_scan import resolve_owner_scan
from .identity.pool_creation import resolve_pool_creations
from .identity.token_extensions import resolve_token_extensions
from .identity.top_trader_flow import resolve_top_trader_flow
from .identity.transfer_trace import resolve_transfer_trace
from .identity.wash_tape import (
    DETECTION_DEFERRED_REASON,
    resolve_wash_tape,
)
from .identity.lineage import (
    Confidence,
    TokenRecord,
    validate_mint_address,
)
from .identity.resolve import (
    TokenResolution,
    apply_pool_creations,
    resolve_token,
)
from .identity.solana_resolve import build_degraded_resolution
from .liquidity.classifications import attach_classification
from .liquidity.route_c import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_PROGRAM_ID,
    WSOL_MINT,
    measure_boundary_liquidity,
)
from .liquidity.walk import walk_pool_vaults
from .market import MarketSummary, summarize_pool_market
from .providers.coingecko.client import CoinGeckoClient
from .providers.coingecko.errors import CoinGeckoError
from .providers.geckoterminal.client import GeckoTerminalClient
from .providers.helius.das import HeliusDasClient
from .providers.jupiter.client import JupiterClient
from .providers.solana_rpc.client import SolanaRpcClient
from .providers.solana_rpc.pools import (
    MAX_VAULT_BALANCE_POOLS,
    SolanaPoolDiscovery,
    collect_pool_vault_balances,
    discover_pools_for_mint,
)
from .report import CheckReport, LiquidityObservation, build_report

__all__ = [
    "CheckOutcome",
    "check_mint",
    "store_report",
    "validate_mint_address",
]

logger = logging.getLogger("tailproof.engine")

# Plain-language failure kind (audit §3). The observation error
# and the errors entry carry this — never a raw provider/RPC
# exception: both reach the UI (liquidity section, Findings list,
# Unknowns list, verdict reason). The full exception goes to the
# server log where it is caught.
LIQUIDITY_MEASUREMENT_FAILED = (
    "Liquidity measurement failed for this pool"
)

# Investigation time budget (large-token timeout fix, 11 Dec 2026;
# verifier defects D1-D4 fixed same day). Each optional identity
# stage was individually page-bounded, but the bounds summed far
# beyond the starter's 600s timeout for large tokens (creator
# 200p + pool creations 200p/pool + census 100p + owner scan 500
# batches + trace 1,000 sig/wallet, all sequential):
# mSOL/bSOL/rhea/chex/HNT timed out at 600s with no report.
#
# This is heuristic scaling, NOT a hard bound: per-unit estimates
# include pacing plus typical latency and the known multipliers
# (census supply-mismatch retry walks up to 2x its page cap;
# liquidity lock walks up to 10 DAS pages per pool; pool creations
# fetch one creation transaction per completed pool; the transfer
# trace cap is a TOTAL across all traced wallets, each signature
# fetching its transaction), but a single transport call can
# still retry for far longer than its estimate (DAS/RPC retry
# chains), so no estimate here can guarantee finishing inside
# 600s without a transport-level deadline. The deadlines below
# therefore keep wide reserves: optional stages share a 330s soft
# budget, market pages are scaled to finish by ~370s (30s
# reserved for current-state + OHLCV reads after them), the
# Route C vault walk is scaled/skipped against a 480s deadline,
# and ~60s is reserved after it for current liquidity, the
# Jupiter exit simulation and report build/store, inside a 540s
# hard target. Time spent before check_mint (prior-record
# lookups in the starter) counts via ``elapsed_before_s``.
#
# A scaled stage that completes anyway (prior-record reuse, or a
# short walk inside the reduced cap) is NOT disclosed as partial:
# reductions are pending until the stage returns and are only
# recorded when its coverage actually is incomplete. When the
# soft budget is exhausted, expensive optional stages are skipped
# outright (disclosed) instead of running on a floor; cheap
# stages keep a 1-unit floor so zero-call reuse still runs.
INVESTIGATION_SOFT_BUDGET_S = 330.0
INVESTIGATION_MARKET_DEADLINE_S = 400.0
INVESTIGATION_WALK_DEADLINE_S = 480.0
INVESTIGATION_HARD_BUDGET_S = 540.0
# Per-unit cost estimates (seconds), multipliers included.
_UNIT_CREATOR_PAGE_S = 0.75      # page + creation-tx fetch amortised
_UNIT_POOL_CREATION_PAGE_S = 1.0  # page + per-completed-pool tx fetch
_UNIT_SEARCH_PAGE_S = 0.8        # search page + fixed enrichment reads
_UNIT_CENSUS_PAGE_S = 4.0        # 2.0s/page x supply-mismatch retry (2x)
_UNIT_OWNER_BATCH_S = 0.6
_UNIT_LIQUIDITY_POOL_S = 20.0    # up to 10 DAS pages/pool at 2.0s
_UNIT_TRACE_SIGNATURE_S = 0.3    # tx pace + fetch, per signature total
_UNIT_MARKET_PAGE_S = 0.5
_MARKET_TAIL_RESERVE_S = 30.0    # current-state + OHLCV after pages


class _InvestigationBudget:
    """Remaining-time scaler for optional-stage page/batch caps.

    ``elapsed_before_s`` is time already spent inside the
    starter's 600s window before check_mint was entered
    (prior-record lookups); it counts against every deadline.
    Reductions are pending until :meth:`confirm` sees the stage's
    record: complete coverage drops the disclosure, incomplete
    or skipped coverage records it in ``errors``.
    """

    def __init__(self, soft_budget_s: float = INVESTIGATION_SOFT_BUDGET_S,
                 elapsed_before_s: float = 0.0):
        self.soft_budget_s = float(soft_budget_s)
        self._started = time.monotonic() - max(0.0, float(elapsed_before_s))
        self.errors: list[str] = []
        self._pending: dict[str, tuple[str, int]] = {}

    def elapsed_s(self) -> float:
        return time.monotonic() - self._started

    def remaining_s(self) -> float:
        return self.soft_budget_s - self.elapsed_s()

    def scaled(self, stage: str, cap: int, unit_s: float,
               floor: int = 0, share: float = 1.0) -> int:
        """Cap scaled to a share of remaining soft-budget time.

        Returns ``cap`` unchanged while the remaining time covers
        it (small-token behaviour unchanged); otherwise the number
        of units that fit, at least ``floor`` (0 = skip the stage
        when nothing fits). ``share`` splits the remaining time
        between two caps sized at once (owner scan batches vs its
        possible census re-walk) so together they cannot claim
        the same seconds twice. A reduction stays pending until
        :meth:`confirm`.
        """
        fits = int((self.remaining_s() * share) // unit_s)
        value = max(floor, min(cap, fits))
        if value < cap:
            self._pending[stage] = (
                f"{stage} budget reduced from {cap} to {value} by "
                "the investigation time budget; coverage for this "
                "stage is partial and resumes in a later "
                "investigation",
                value,
            )
        return value

    def confirm(self, stage: str, record, *, skipped: bool = False,
                used: int | None = None,
                bound: bool | None = None) -> None:
        """Disclose a pending reduction only if it actually bound.

        A stage that completed inside its reduced cap (reuse or a
        short walk) drops the disclosure — claiming partial
        coverage for a complete record would be false. So does a
        stage whose reduced cap never bound it (``used`` units
        consumed below the reduced cap, or ``bound`` False): its
        incompleteness has another cause, already stated in its
        own record. A stage that never ran for an unrelated
        reason (``record`` None, not ``skipped``) also drops it;
        its own UNKNOWN reason stands.
        """
        pending = self._pending.pop(stage, None)
        if pending is None:
            return
        message, value = pending
        if isinstance(record, dict) and record.get("status") == "complete":
            return
        if record is None and not skipped:
            return
        if bound is False:
            return
        if used is not None and used < value:
            return
        self.errors.append(message)

    def gate(self, stage: str, cost_s: float) -> bool:
        """True if an unscaled optional stage may run.

        Stages with no page cap to scale (GeckoTerminal
        cross-check, extensions, top-trader, dev holding, wash
        tape) run only while the soft budget can cover their
        worst-case cost; otherwise they are skipped and the skip
        is disclosed, instead of spending past exhaustion.
        """
        if self.remaining_s() >= cost_s:
            return True
        self.errors.append(
            f"{stage} skipped by the investigation time budget; "
            "coverage for this stage is partial and resumes in a "
            "later investigation"
        )
        return False

    def core_scaled(self, stage: str, cap: int, unit_s: float,
                    floor: int = 1) -> int:
        """Market pages scaled to the market deadline (core).

        Reserves time after the pages for the current-state and
        OHLCV reads that follow them inside the market summary.
        """
        remaining = (
            INVESTIGATION_MARKET_DEADLINE_S - _MARKET_TAIL_RESERVE_S
            - self.elapsed_s()
        )
        fits = int(remaining // unit_s)
        value = max(floor, min(cap, fits))
        if value < cap:
            self._pending[stage] = (
                f"{stage} budget reduced from {cap} to {value} by "
                "the investigation time budget; coverage for this "
                "stage is partial",
                value,
            )
        return value

    def walk_caps(self) -> tuple[int, int]:
        """(pages per vault, transaction fetches) for Route C.

        The intervening vault walk (2 vaults, one transaction
        fetch per in-window signature) is scaled to the walk
        deadline, splitting the remaining time between signature
        pages and transaction fetches; (0, 0) means skip the walk
        entirely so current liquidity, Jupiter and the report
        keep their reserve. A scaled/skipped walk is incomplete
        by construction and can never earn EXACT.
        """
        remaining = INVESTIGATION_WALK_DEADLINE_S - self.elapsed_s()
        if remaining <= 0:
            return 0, 0
        pages = int((remaining * 0.5) // (2 * 0.6))
        fetches = int((remaining * 0.5) // 0.35)
        if pages < 1 or fetches < 1:
            return 0, 0
        return min(100, pages), fetches


def _prior_complete(record) -> bool:
    return isinstance(record, dict) and record.get("status") == "complete"


_PROGRAM_NAMES = {
    RAYDIUM_AMM_V4_PROGRAM_ID: "raydium_amm_v4",
    PUMPSWAP_PROGRAM_ID: "pumpswap",
}


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _to_unix(value: str) -> int | None:
    try:
        return int(_parse_iso(value).timestamp())
    except (ValueError, TypeError):
        return None


def _find_post_t_anchor(
    cg: CoinGeckoClient, *, pool: str, horizon: datetime
) -> str | None:
    """A vault signature just after T, to anchor the intervening walk.

    The walk pages ``getSignaturesForAddress`` backwards from this
    signature (``before``) to the boundary (``until``). Without an
    anchor the walk would page from the vault's newest signature
    through its whole later history. The anchor is the oldest trade
    strictly after T in the first non-empty post-T window; any trade
    shortly after T touches the vaults, so it is in the vault's
    signature list. Returns None when no trade is found within 7
    days after T — the walk then pages from newest and fails loud
    at its page cap.
    """
    for hours in (1, 24, 24 * 7):
        start = horizon.strftime("%Y-%m-%dT%H:%M")
        end = (horizon + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
        try:
            result = cg.trades_range(
                pool, start, end, max_pages=1, truncate_ok=True
            )
        except (CoinGeckoError, ValueError):
            return None
        # Newest-first: scan oldest-first and take the first trade
        # strictly after T. The window start is minute-truncated,
        # so the oldest trade in the window can predate T — using
        # it as the anchor would exclude the (anchor, boundary]
        # rows from the walk and fake an empty, "complete" walk.
        for trade in reversed(result.trades):
            ts = _to_unix(trade.block_timestamp) if trade.block_timestamp else None
            if ts is not None and ts > int(horizon.timestamp()):
                return trade.tx_hash or None
    return None


def _collect_solana_mint_evidence(rpc, mint: str) -> dict | None:
    """Independent Solana mint facts when CoinGecko is unavailable.

    Founder decision 4 (FD-2026-12-04-05): when CoinGecko cannot
    establish pools, collect the on-chain mint facts the RPC can
    actually verify (supply, decimals, mint/freeze authority).
    This complements CoinGecko; it does not replace it — no pool
    discovery or market intelligence comes from this path.

    Never raises: an RPC failure is returned as
    ``{"error": <plain-language reason>}``, and a client without
    the lookup returns None. Missing data is never a zero or a
    fabricated authority.
    """
    get_mint_info = getattr(rpc, "get_mint_info", None)
    if not callable(get_mint_info):
        return None
    try:
        info = get_mint_info(mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Solana mint lookup failed for mint %s: %s", mint, exc,
        )
        return {"error": "Solana mint lookup failed"}
    if info is None:
        return {"error": "Solana mint account was not established"}
    return dict(info)


def _collect_largest_accounts(rpc, mint: str) -> dict | None:
    """Top-20 token accounts via ``getTokenLargestAccounts`` (Route 1).

    Runs after identity resolution, alongside the on-chain mint
    facts: one RPC call, zero CoinGecko cost. Never raises: an
    RPC failure is returned as ``{"error": <plain-language
    reason>}``, and a client without the lookup returns None.
    Missing data is never a zero balance or an invented holder.
    The returned accounts are the largest token accounts at the
    read slot — pool vaults are labelled later, at report time,
    from the measured pool's vaults (Route C identifies them
    after this call runs).
    """
    get_largest = getattr(rpc, "get_token_largest_accounts", None)
    if not callable(get_largest):
        return None
    try:
        result = get_largest(mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Largest token accounts lookup failed for mint %s: %s",
            mint, exc,
        )
        return {"error": "Largest token accounts lookup failed"}
    if result is None:
        return {"error": "Largest token accounts were not returned"}
    return dict(result)


def _collect_creator(
    rpc,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_creator_record: dict | None = None,
    largest_accounts: dict | None = None,
    max_pages: int | None = None,
) -> dict | None:
    """Deployer/creator identification + current holding.

    Runs after identity resolution, alongside the on-chain mint
    facts: a bounded, checkpoint-resumed walk to the mint's
    earliest signature (Helius RPC only, zero CoinGecko cost),
    identified three ways; the holding is matched against the
    largest-accounts read first, else a single
    ``getTokenAccountsByOwner`` read for the creator wallet.
    Never raises: an RPC failure is returned as a creator record
    with the status and reason stated (the report renders
    UNKNOWN, never a crash), and a client without the lookup
    returns None (no lookup ran). The holding is always read
    fresh in this run — a reused prior record supplies identity
    only; the balance is a snapshot, never carried forward.
    """
    try:
        record = resolve_creator(
            rpc, mint,
            checkpoint_dir=checkpoint_dir,
            prior_creator_record=prior_creator_record,
            **({"max_pages": max_pages} if max_pages is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Creator lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "creator": None,
            "creation_signature": None,
            "creation_slot": None,
            "creation_block_time": None,
            "creation_block_time_unix": None,
            "token_name": None,
            "token_symbol": None,
            "confirmations": [],
            "first_purchase_amount_raw": None,
            "first_purchase_token_account": None,
            "pages_walked": 0,
            "pages_walked_this_run": 0,
            "signatures_walked": 0,
            "walk_complete": False,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "creator lookup failed",
            "holding": None,
            "holding_error": None,
        }
    if record.get("status") == "not_attempted":
        return None
    if record.get("status") == "complete":
        try:
            holding, holding_error = resolve_creator_holding(
                rpc, mint, record, largest_accounts=largest_accounts,
            )
        except Exception as exc:  # noqa: BLE001 - recorded, not raised
            logger.warning(
                "Creator-holding lookup failed for mint %s: %s",
                mint, exc,
            )
            holding, holding_error = None, "creator-holding lookup failed"
        record["holding"] = holding
        record["holding_error"] = holding_error
    return record


def _collect_pool_creations(
    rpc,
    pools,
    *,
    mint: str,
    checkpoint_dir: str | Path | None = None,
    prior_pool_creations_record: dict | None = None,
    creator_record: dict | None = None,
    max_pages_total: int | None = None,
) -> dict | None:
    """Pool creation signatures: one attestation per base-side pool.

    Runs after identity resolution and the creator collection:
    a bounded, checkpoint-resumed oldest-signature walk per pool
    (Helius RPC only, zero CoinGecko cost), Tier 1 instruction
    verification where a decoder exists, Tier 2 oldest-signature
    + timestamp-match attestation for the verified-PDA DEXes.
    The bonding-curve pool takes the creator record's signature
    with zero new calls. Never raises: an RPC failure is returned
    as a pool-creations record with the status and reason stated
    (the report renders MEDIUM, never a crash), and a client
    without the lookup returns None (no lookup ran). ``pools``
    are the base-side pools (DiscoveredPools, or dicts with
    address / dex / pool_created_at) — only base-side pools
    count toward identity confidence.
    """
    if not pools:
        return None
    try:
        return resolve_pool_creations(
            rpc, pools,
            mint=mint,
            checkpoint_dir=checkpoint_dir,
            prior_record=prior_pool_creations_record,
            creator_record=creator_record,
            **({"max_pages_total": max_pages_total}
               if max_pages_total is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Pool-creation lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "mint": mint,
            "status": "failed",
            "pools": {},
            "attested_count": 0,
            "pool_count": len(list(pools)),
            "pages_walked": 0,
            "pages_walked_this_run": 0,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "pool-creation lookup failed",
        }


def _collect_originality(
    coingecko,
    *,
    mint: str,
    name: str | None,
    symbol: str | None,
    prior_originality_record: dict | None = None,
    max_pages: int | None = None,
) -> dict | None:
    """Same-name/same-symbol first-creation ordering.

    Runs after identity resolution, once the token name/symbol
    are known: a paged CoinGecko search for the symbol, exact
    name+symbol match filter, distinct-mint set, earliest
    creation ordering. Never raises: a provider failure is
    returned as an originality record with the status and reason
    stated (the report renders UNKNOWN, never a crash). A missing
    client or a missing name/symbol returns None (no search ran).
    A complete record observed within 24 hours is reused with
    zero CoinGecko calls.
    """
    if coingecko is None or not name or not symbol:
        return None
    try:
        return resolve_originality(
            coingecko,
            mint=mint, name=name, symbol=symbol,
            prior_record=prior_originality_record,
            **({"max_pages": max_pages} if max_pages is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Same-symbol ordering lookup failed for mint %s: %s",
            mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "name": name,
            "symbol": symbol,
            "query": symbol,
            "network": "solana",
            "pages_fetched": 0,
            "complete": False,
            "candidate_mints": [],
            "candidate_count": 0,
            "queried_mint_found": False,
            "is_earliest": None,
            "earlier_mint": None,
            "earlier_mint_created_at": None,
            "earliest_mint": None,
            "earliest_mint_created_at": None,
            "error": "same-symbol ordering lookup failed",
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
        }


def _collect_candidate_discovery(
    coingecko,
    jupiter_tokens,
    das,
    *,
    mint: str,
    name: str | None,
    symbol: str | None,
    submitted_metadata: dict | None = None,
    max_pages: int | None = None,
) -> dict | None:
    """Candidate discovery (D-19A): competing mints, never verdicts.

    Runs after identity resolution and the same-symbol ordering,
    once the token name/symbol are known: the CoinGecko ordering
    is reused as the enumeration source, Jupiter Token API v2
    adds verification/links/dev per candidate, and one Helius DAS
    ``getAssetBatch`` (10 credits) enriches the whole candidate
    set with Metaplex metadata. Never raises: a provider failure
    is returned as a discovery record with the status and
    boundary stated (``complete: False`` — an incomplete search
    never becomes "no competing token found"). A missing
    name/symbol returns None (no discovery ran). ``jupiter_tokens``
    may be None (the Jupiter source is then recorded
    not-attempted — the service layer never auto-builds a live
    client inside a check, so tests with stub clients make no
    network calls); ``das`` may be None (DAS recorded
    not-attempted — the caller passes the DAS client it built
    from the RPC URL, or None when there is none).
    """
    if coingecko is None and jupiter_tokens is None and das is None:
        return None
    if not name or not symbol:
        return None
    try:
        return discover_candidates(
            coingecko, jupiter_tokens, das,
            mint=mint, name=name, symbol=symbol,
            submitted_metadata=submitted_metadata,
            **({"max_pages": max_pages} if max_pages is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Candidate discovery failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "incomplete",
            "mint": mint,
            "name": name,
            "symbol": symbol,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "complete": False,
            "coverage_boundaries": ["candidate discovery failed"],
            "sources": {},
            "candidate_count": 0,
            "candidates": [],
            "error": "candidate discovery failed",
        }


def _build_das_client(rpc) -> HeliusDasClient | None:
    """A DAS client for this check, or None when there is none.

    The DAS endpoint is the same Helius host the RPC client
    already uses, so the client is built from the RPC URL
    (which carries the api-key query param — it is never
    logged). DAS is a Helius method: the public Solana endpoint
    does not serve it, so when the RPC URL is not a Helius host
    no lookup is attempted and this returns None (the census
    is then "no lookup ran", never a slow doomed retry). A
    client without a URL (stubs in tests) likewise returns None.
    """
    url = getattr(rpc, "rpc_url", None)
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    if "helius" not in host:
        return None
    return HeliusDasClient(url)


def _census_supply(solana_mint: dict | None) -> int | None:
    """The mint's total supply for the census cross-check, or None.

    Only a successful mint read supplies it: a failed or unrun
    read means the cross-check cannot run, and the census then
    completes without it (``supply_match`` None).
    """
    if not isinstance(solana_mint, dict) or solana_mint.get("error"):
        return None
    supply = solana_mint.get("supply")
    if isinstance(supply, int) and not isinstance(supply, bool) \
            and supply > 0:
        return supply
    return None


def _collect_holder_census(
    das,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_census_record: dict | None = None,
    largest_accounts: dict | None = None,
    supply: int | None = None,
    max_pages: int | None = None,
) -> dict | None:
    """Full holder census via Helius DAS ``getTokenAccounts``.

    Runs after the largest-accounts collection: a paginated walk
    (11 pages, ~10 s for JOB) grouped by owner, with the holder
    count as the distinct-owner non-zero count and the supply
    cross-check run when ``supply`` is known. Never raises: a
    DAS failure is returned as a census record with the status
    and reason stated (the report renders UNKNOWN, never a
    crash), and a client without the lookup returns None (no
    lookup ran). ``largest_accounts`` is accepted for symmetry
    with :func:`_collect_creator` — the census does not need it:
    known vaults are labelled at report time from the
    known-vault addresses the report already holds.
    """
    get_token_accounts = getattr(das, "get_token_accounts", None)
    if das is None or not callable(get_token_accounts):
        return None
    try:
        record = resolve_holder_census(
            das, mint,
            checkpoint_dir=checkpoint_dir,
            prior_census_record=prior_census_record,
            supply=supply,
            **({"max_pages": max_pages} if max_pages is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Holder-census lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "holder_count": None,
            "account_count": 0,
            "zero_balance_account_count": 0,
            "distinct_owners_all": 0,
            "non_zero_supply_sum_raw": 0,
            "supply": supply,
            "supply_match": None,
            "supply_known": supply is not None,
            "top_owners": [],
            "pages_walked": 0,
            "pages_walked_this_run": 0,
            "walk_complete": False,
            "last_indexed_slot": None,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "holder-census lookup failed",
        }
    if record.get("status") == "not_attempted":
        return None
    return record


def _collect_liquidity_lock(
    rpc,
    das,
    mint: str,
    *,
    pools: list | None = None,
    creator_wallet: str | None = None,
    max_pools: int | None = None,
) -> dict | None:
    """Liquidity-lock status per pool, from on-chain evidence (R4).

    Runs after the owner scan on the normal path (the scan's pools
    carry the LP mint) or after pool discovery in degraded mode.
    A per-pool determination — locked / unlocked / unresolved —
    with evidence references and observation time; never a
    guessed status. Never raises: a lookup failure is returned
    as a lock record with the status and reason stated (the
    report renders UNKNOWN, never a crash), and no usable
    clients — or no pools supplied — returns None (no check
    ran). ``creator_wallet`` is the identified creator wallet
    when the engine established one; LP holders equal to it are
    flagged on the pool result.
    """
    if not pools:
        return None
    if rpc is None and das is None:
        return None
    try:
        record = resolve_liquidity_lock(
            rpc, das, mint,
            pools=pools,
            creator_wallet=creator_wallet,
            **({"max_pools": max_pools} if max_pools is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Liquidity-lock lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "pools": [],
            "pools_attempted": 0,
            "pools_determined": 0,
            "pools_unresolved": 0,
            "pools_skipped": 0,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "liquidity-lock lookup failed",
        }
    if record.get("status") == "not_attempted":
        return None
    return record


def _collect_owner_scan(
    rpc,
    das,
    mint: str,
    *,
    census_record: dict | None = None,
    prior_scan_record: dict | None = None,
    checkpoint_dir: str | Path | None = None,
    supply: int | None = None,
    provider_addresses=None,
    max_batches: int | None = None,
    census_max_pages: int | None = None,
) -> tuple[dict | None, dict | None]:
    """On-chain owner scan: enumerate the mint's in-scope pools.

    Runs after the holder-census collection (and the
    GeckoTerminal cross-check, so the provider-address union is
    available): batched ``getMultipleAccounts`` over the census
    owners, program-before-parse, base/quote verification, vault
    balances via the existing bounded read. Returns
    ``(scan_record, census_to_use)`` — the scan record (None when
    no scan ran: the RPC client has no ``getMultipleAccounts``),
    and the census record the report should carry: the input
    census record normally, or the fresh census record when the
    scan forced a live re-walk (the scan was computed from the
    fresh snapshot; using the reused census with a scan from a
    different snapshot would be inconsistent). Never raises: a
    scan failure is returned as a record with the status and
    reason stated (the report renders UNKNOWN, never a crash).
    """
    get_multiple_accounts = getattr(rpc, "get_multiple_accounts", None)
    if rpc is None or not callable(get_multiple_accounts):
        return None, census_record
    try:
        scan_record, fresh_census = resolve_owner_scan(
            rpc, das, mint,
            checkpoint_dir=checkpoint_dir,
            prior_scan_record=prior_scan_record,
            census_record=census_record,
            supply=supply,
            provider_addresses=provider_addresses,
            **({"max_batches": max_batches}
               if max_batches is not None else {}),
            **({"census_max_pages": census_max_pages}
               if census_max_pages is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Owner-scan lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "pools": [],
            "pool_count": 0,
            "on_chain_only_count": 0,
            "in_provider_lists_count": 0,
            "provider_lists_complete": None,
            "owners_scanned": 0,
            "batches": 0,
            "census_observed_at_utc": (
                census_record.get("observed_at_utc")
                if isinstance(census_record, dict) else None
            ),
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "owner-scan lookup failed",
            "coverage": None,
        }, census_record
    return scan_record, (
        fresh_census if fresh_census is not None else census_record
    )


def _collect_transfer_trace(
    rpc,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_trace_record: dict | None = None,
    creator_record: dict | None = None,
    max_signatures_total: int | None = None,
) -> dict | None:
    """Observed direct token transfers for the traced wallets.

    Runs after the creator collection (the trace targets are
    derived from the creator record: the creator wallet plus the
    other signers of the creation transaction): a bounded,
    checkpoint-resumed per-wallet walk of ``getSignaturesForAddress``
    with each non-failed signature's transaction decoded for SPL
    ``transfer`` / ``transferChecked`` / ``transferCheckedWithFee``
    instructions filtered to this mint. A completed record
    observed within 24 hours is reused with zero RPC calls; an
    incomplete record resumes from its cursor (the durable path —
    Postgres, via ``prior_trace_record``), and a complete but
    stale record refreshes incrementally. Never raises: a lookup
    failure is returned as a trace record with the status and
    reason stated (the report renders UNKNOWN, never a crash),
    and a client without the lookup returns None (no lookup ran).
    Unlike the census collector, a "not_attempted" record is
    returned rather than None: "the creator is not identified, so
    no trace targets exist" is a reason the report must state,
    not a silent "no lookup ran".
    """
    get_signatures = getattr(rpc, "get_signatures_for_address", None)
    get_transaction = getattr(rpc, "get_transaction", None)
    if (
        rpc is None
        or not callable(get_signatures)
        or not callable(get_transaction)
    ):
        return None
    try:
        record = resolve_transfer_trace(
            rpc, mint,
            checkpoint_dir=checkpoint_dir,
            prior_trace_record=prior_trace_record,
            creator_record=creator_record,
            **({"max_signatures_total": max_signatures_total}
               if max_signatures_total is not None else {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Transfer-trace lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "targets": [],
            "transfers": [],
            "transfer_count": 0,
            "wallets_traced": 0,
            "signatures_walked": 0,
            "signatures_walked_this_run": 0,
            "transactions_fetched": 0,
            "transactions_fetched_this_run": 0,
            "transactions_skipped_failed": 0,
            "transactions_fetch_failed": 0,
            "transfers_skipped_unverified": 0,
            "instructions_unparsed": 0,
            "derivation": None,
            "creation_signature": None,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "retrieved_from": None,
            "error": "transfer-trace lookup failed",
        }
    return record


def _collect_token_extensions(rpc, mint: str) -> dict | None:
    """Token-2022 extensions audit (insight 08a).

    One Solana RPC ``getAccountInfo`` read for the mint, zero
    CoinGecko cost. Runs on the normal path and in degraded
    mode (RPC-only, like the creator / census / trace reads).
    Never raises: a client without the lookup returns None (no
    lookup ran); a failed lookup is a record with the status
    and reason stated (the report renders UNKNOWN, never a
    crash).
    """
    get_account_info = getattr(rpc, "get_account_info", None)
    if rpc is None or not callable(get_account_info):
        return None
    try:
        return resolve_token_extensions(rpc, mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Token-2022 extensions lookup failed for mint %s: %s",
            mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "program": None,
            "extensions": [],
            "audited": {},
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "source": f"Solana RPC getAccountInfo for {mint}",
            "error": "Token-2022 extensions lookup failed",
        }


def _collect_top_trader_flow(coingecko, mint: str) -> dict | None:
    """Top-trader sell-only flow (insight 08b).

    One CoinGecko ``top_traders`` call for the mint (rate
    limiting, retries, per-request accounting via the client's
    authenticated entry point). Normal path only: in degraded
    mode there is no CoinGecko client. Never raises: a missing
    client returns None (no lookup ran); a failed lookup is a
    record with the status and reason stated (the report
    renders UNKNOWN, never a crash). A 401/403 is recorded by
    the resolver as ``blocked``, not raised.
    """
    if coingecko is None:
        return None
    if not callable(getattr(coingecko, "_request", None)):
        return None
    try:
        return resolve_top_trader_flow(coingecko, mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Top-trader lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "status": "failed",
            "mint": mint,
            "trader_count": None,
            "outflow_only_count": None,
            "both_direction_count": None,
            "outflow_only": [],
            "http_status": None,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "source": (
                "CoinGecko GET /onchain/networks/solana/tokens/"
                f"{mint}/top_traders"
            ),
            "error": "top-trader lookup failed",
        }


def _collect_dev_holding(
    coingecko, pool: str | None, *, mint: str,
) -> dict | None:
    """Developer holding % (insight 08c).

    One CoinGecko pool ``/info`` call for the measured pool
    (rate limiting, retries, per-request accounting via the
    client's authenticated entry point). Runs after pool
    selection: with no selected pool there is no pool to query
    and no lookup runs (None). Normal path only: in degraded
    mode there is no CoinGecko client. Never raises: a missing
    client returns None (no lookup ran); a failed lookup is a
    record with the status and reason stated (the report
    renders UNKNOWN, never a crash). A 401/403 is recorded by
    the resolver as ``blocked``, not raised. An absent
    developer-holding field is UNKNOWN, never zero — the
    resolver records that, not this collector.
    """
    if coingecko is None or pool is None:
        return None
    if not callable(getattr(coingecko, "_request", None)):
        return None
    try:
        return resolve_dev_holding(coingecko, pool, mint=mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Developer-holding lookup failed for pool %s: %s",
            pool, exc,
        )
        return {
            "status": "failed",
            "pool": pool,
            "mint": mint,
            "developer_address": None,
            "developer_holding_percentage": None,
            "developer_holding_known": False,
            "http_status": None,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "source": (
                "CoinGecko GET /onchain/networks/solana/pools/"
                f"{pool}/info"
            ),
            "error": "developer-holding lookup failed",
        }


def _collect_wash_tape(
    pool: str | None, *, fetch_trades=None,
) -> dict | None:
    """Recent pool-trade flow (insight 08d, wash-trade tape).

    The most recent 300 pool trades from the keyless
    GeckoTerminal endpoint (zero CoinGecko cost), observed as
    flow statistics only — wash trading is not established by
    this pattern and detection stays deferred (the record
    carries that, with the reason). Runs after pool selection:
    with no selected pool there is no pool to query and no
    lookup runs (None). Normal path only, mirroring the other
    pool-dependent reads. Never raises: a failed fetch is a
    record with the status and reason stated (the report
    renders UNKNOWN, never a crash). ``fetch_trades`` is a test
    seam (a fake returning a saved response); the live default
    is the module's keyless fetch.
    """
    if pool is None:
        return None
    try:
        return resolve_wash_tape(pool, fetch_trades=fetch_trades)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Pool-trade flow lookup failed for pool %s: %s",
            pool, exc,
        )
        return {
            "status": "failed",
            "pool": pool,
            "trade_count": None,
            "wallet_count": None,
            "both_direction_wallets": None,
            "alternation_counts": None,
            "top_wallets": [],
            "wash_trading": "not_established",
            "detection": "deferred",
            "detection_deferred_reason": DETECTION_DEFERRED_REASON,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "source": (
                "GeckoTerminal GET /api/v2/networks/solana/pools/"
                f"{pool}/trades (keyless, most recent 300 trades)"
            ),
            "error": "pool-trade flow lookup failed",
        }


def _collect_geckoterminal_pools(
    geckoterminal, mint: str, coingecko_addresses: set[str] | None = None,
) -> dict | None:
    """Pool-list cross-check via free keyless GeckoTerminal (Route 3).

    Runs after identity resolution, alongside the on-chain mint
    facts: 1-2 calls to a separate free endpoint, zero CoinGecko
    cost. The result is a SECOND SOURCE for the CoinGecko pool
    list, not a more complete discovery — both read the same
    underlying data, and GeckoTerminal lists never surface
    inactive pools. It does not close the identified-only
    measurement gap (D-19 scope, not discovery).

    Never raises: a client without the lookup returns None (no
    cross-check ran); a client-level failure is returned as a
    ``status="failed"`` result dict so the report can record the
    attempt honestly. Missing data is never an empty pool list
    presented as a complete discovery — see the client's
    ``empty_after_retries`` status.
    """
    get_token_pools = getattr(geckoterminal, "get_token_pools", None)
    if not callable(get_token_pools):
        return None
    try:
        result = get_token_pools(
            mint, coingecko_addresses=coingecko_addresses,
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "GeckoTerminal pool lookup failed for mint %s: %s", mint, exc,
        )
        return {
            "source": "geckoterminal",
            "mint": mint,
            "status": "failed",
            "pools": [],
            "pool_count": 0,
            "pages_fetched": 0,
            "attempts": 0,
            "empty_responses": 0,
            "retries": 0,
            "truncated": False,
            "observed_at_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "error": "GeckoTerminal pool lookup failed",
            "comparison": None,
        }
    to_dict = getattr(result, "to_dict", None)
    if callable(to_dict):
        return dict(to_dict())
    if isinstance(result, dict):
        return dict(result)
    logger.warning(
        "GeckoTerminal pool lookup returned an unusable result for "
        "mint %s: %r", mint, type(result),
    )
    return {
        "source": "geckoterminal",
        "mint": mint,
        "status": "failed",
        "pools": [],
        "pool_count": 0,
        "pages_fetched": 0,
        "attempts": 0,
        "empty_responses": 0,
        "retries": 0,
        "truncated": False,
        "observed_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "error": "GeckoTerminal pool lookup returned an unusable result",
        "comparison": None,
    }


def _parse_price(value) -> Decimal | None:
    """A current price as a Decimal, or None when it is missing
    or unparseable — a bad price is missing data, never a zero
    and never a crash."""
    if value is None:
        return None
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if price <= 0:
        return None
    return price


def _collect_current_liquidity(
    rpc, *, pool: str, sol_vault, token_vault,
    token_price_usd, sol_price_usd, token_symbol: str | None = None,
) -> dict | None:
    """Current liquidity for the already-measured pool (Route 2
    narrow): the two vault balances now, priced in USD.

    Route C already identified the pool's two vault addresses
    (verified against the boundary transaction's
    ``postTokenBalances``); this reads their CURRENT balances
    with ``getTokenAccountBalance`` (2 RPC calls, zero
    CoinGecko cost) and prices them with the pool's CURRENT
    prices from the market summary — the token price for the
    token vault, the quote price for the SOL vault, and only
    when the SOL vault's mint is WSOL (the D-19 SOL-quote
    scope). Decimals come from the vault accounts themselves,
    never hardcoded. Never raises: an RPC failure is returned
    as ``{"error": <plain-language reason>}``, a client without
    the lookup returns None, and a failed or half-finished read
    reports no figure at all — never a one-sided balance as a
    total. When a side cannot be priced from existing data the
    balances are still reported in native units and the USD
    total is None with the reason stated, never invented.
    """
    get_balance = getattr(rpc, "get_token_account_balance", None)
    if not callable(get_balance):
        return None
    observed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        sol = get_balance(sol_vault.address)
        token = get_balance(token_vault.address)
        if sol is None or token is None:
            missing = (
                "vaults" if sol is None and token is None
                else "SOL vault" if sol is None else "token vault"
            )
            logger.warning(
                "Current vault-balance lookup returned no balance "
                "for pool %s (%s)", pool, missing,
            )
            return {
                "error": (
                    "Current vault-balance lookup did not return "
                    f"a balance for the {missing}"
                )
            }
        sol_ui = Decimal(sol["ui_amount"])
        token_ui = Decimal(token["ui_amount"])
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Current vault-balance lookup failed for pool %s: %s",
            pool, exc,
        )
        return {"error": "Current vault-balance lookup failed"}
    token_price = _parse_price(token_price_usd)
    # The quote price prices the quote token. It is the SOL price
    # only when the SOL vault actually holds WSOL; any other mint
    # leaves the SOL side unpriced rather than mispriced.
    sol_price = (
        _parse_price(sol_price_usd)
        if sol_vault.mint == WSOL_MINT else None
    )
    unpriced: list[str] = []
    if token_price is None:
        unpriced.append("token price was not available")
    if sol_price is None:
        unpriced.append(
            "SOL price was not available"
            if sol_vault.mint == WSOL_MINT
            else "the SOL vault does not hold WSOL, so the pool's "
            "quote price does not price it"
        )
    sol_usd = sol_ui * sol_price if sol_price is not None else None
    token_usd = token_ui * token_price if token_price is not None else None
    total = (
        sol_usd + token_usd
        if sol_usd is not None and token_usd is not None
        else None
    )
    return {
        "pool": pool,
        "classification": "OBSERVED",
        "sol_vault": sol_vault.address,
        "token_vault": token_vault.address,
        "sol_amount": sol["amount"],
        "sol_decimals": sol["decimals"],
        "sol_ui_amount": sol["ui_amount"],
        "token_amount": token["amount"],
        "token_decimals": token["decimals"],
        "token_ui_amount": token["ui_amount"],
        "token_symbol": token_symbol,
        "sol_price_usd": str(sol_price) if sol_price is not None else None,
        "token_price_usd": (
            str(token_price) if token_price is not None else None
        ),
        "sol_usd": str(sol_usd) if sol_usd is not None else None,
        "token_usd": str(token_usd) if token_usd is not None else None,
        "liquidity_usd": str(total) if total is not None else None,
        "unpriced_reason": (
            "; ".join(unpriced) if unpriced else None
        ),
        "sol_slot": sol.get("slot"),
        "token_slot": token.get("slot"),
        "observed_at_utc": observed_at,
    }


def _spot_observed_at_from_request_log(coingecko, pool, *, not_after=None):
    """Spot observation time from the CoinGecko request log (D-11).

    The latest successful ``get_pool`` request for the measured
    pool in the client's per-request accounting ledger at or
    before ``not_after`` (the first Jupiter quote time, when
    known) — a later read of the same pool must not manufacture
    simultaneity with quotes taken before it. No new
    report field records the spot time at collection; the
    comparison record carries this timestamp. Returns None when
    the ledger has no such record (stub clients, degraded mode)
    — the price comparison then records simultaneity as
    unestablished rather than substituting another time. Never
    raises.
    """
    if coingecko is None or not pool:
        return None
    accounting = getattr(coingecko, "accounting", None)
    all_records = getattr(accounting, "all_records", None)
    if not callable(all_records):
        return None
    suffix = f"/pools/{pool}"
    try:
        records = all_records()
    except Exception:  # noqa: BLE001 - advisory, never fatal
        return None
    latest = None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        endpoint = str(record.get("endpoint") or "")
        if not endpoint.endswith(suffix):
            continue
        if record.get("outcome") not in ("success", "cached"):
            continue
        timestamp = record.get("timestamp")
        if not_after and timestamp and timestamp > not_after:
            continue
        if timestamp and (latest is None or timestamp > latest):
            latest = timestamp
    return latest


def _collect_executability(
    jupiter, *, mint: str, pool: str | None, spot_price_usd,
    sol_price_usd, decimals, store: EvidenceStore,
    evidence_entries: list,
) -> dict | None:
    """Exit simulation for the measured pool (insight 04).

    ``jupiter`` may be None (the default): no simulation runs
    and the report renders UNKNOWN with the not-run reason — the
    same seam pattern as ``geckoterminal``. With a client, the
    three tiers are quoted against the measured pool (or UNKNOWN
    with the reason when there is no measurable pool, no spot /
    SOL price, or no decimals). Each quoted tier's raw Jupiter
    response is stored write-once in the evidence store (one
    file per tier, label ``jupiter-quote-<tier>``) and the
    entries join ``evidence_entries`` so §8 lists them; a
    same-second label collision retries once after 1.1 s,
    mirroring :func:`_store_identity_artifact`. Never raises:
    a storage failure is logged and the simulation is still
    returned (its tiers are OBSERVED quotes; the missing
    artifact is visible in the empty refs).
    """
    if jupiter is None:
        return None
    result = simulate_exit(
        jupiter=jupiter, mint=mint, pool=pool,
        spot_price_usd=spot_price_usd, sol_price_usd=sol_price_usd,
        decimals=decimals,
    )
    refs: list[str] = []
    for tier, quote in zip(result.tiers, result.quotes):
        payload = json.dumps(quote.raw, indent=2, sort_keys=True).encode()
        stored = None
        for attempt in range(2):
            try:
                stored = store.store(
                    payload,
                    label=f"jupiter-quote-{tier.sell_usd}",
                    suffix=".json",
                    note=(
                        "Jupiter Swap API v1 exit quote for mint "
                        f"{mint} (${tier.sell_usd} tier, "
                        f"{quote.endpoint})"
                    ),
                )
                break
            except FileExistsError:
                if attempt == 1:
                    logger.warning(
                        "Jupiter quote artifact already exists for "
                        "tier %s; keeping the stored file",
                        tier.sell_usd,
                    )
                    break
                time.sleep(1.1)
        if stored is not None:
            entry = stored.as_dict()
            evidence_entries.append(entry)
            refs.append(
                f"evidence {entry['filename']} sha256 {entry['sha256']}"
            )
    result.evidence_refs = refs
    return result.to_dict()


def _store_identity_artifact(
    store: EvidenceStore, mint: str, pools_response: dict,
) -> dict:
    """Persist the CoinGecko token→pools response (WS3, §7.1).

    Stores the normalised response already fetched by
    :func:`resolve_token` — zero new live calls, no change to the
    CoinGecko client. The stored JSON is exactly what
    ``TokenResolution.pools_response`` carries: endpoint, mint,
    network, observation time, pages fetched, completeness, and
    the pool records as returned. Write-once through the
    evidence store (never overwritten; ``verify()`` re-hashes);
    a same-second label collision retries once after 1.1 s,
    mirroring :func:`store_report`. Returns the entry dict
    (filename, sha256, timestamp) for the report's evidence
    references. Only called when a response exists — on the
    could_not_run path there is none.
    """
    payload = json.dumps(pools_response, indent=2, sort_keys=True).encode()
    pages = pools_response.get("pages_fetched")
    for attempt in range(2):
        try:
            entry = store.store(
                payload,
                label=f"coingecko-token-pools-{mint[:8]}",
                suffix=".json",
                note=(
                    "CoinGecko token→pools response for mint "
                    f"{mint} (endpoint "
                    f"{pools_response.get('endpoint')}, "
                    f"{pages} page(s))"
                ),
            )
            return entry.as_dict()
        except FileExistsError:
            if attempt == 1:
                raise
            time.sleep(1.1)
    raise RuntimeError("unreachable")


def _store_solana_discovery_artifact(
    store: EvidenceStore, mint: str, discovery: SolanaPoolDiscovery,
) -> dict:
    """Persist the on-chain pool-discovery record (WS7 gap 46).

    The normalised discovery that was actually fetched — program
    ids, memcmp method, pool records as parsed, per-program
    errors, vault-balance facts — stored write-once so the
    degraded identity finding carries a real artifact reference
    (the WS3 §7.1 pattern, for the Solana source). Zero new live
    calls: the discovery was already performed. Returns the
    entry dict (filename, sha256, timestamp).
    """
    payload = json.dumps(discovery.to_dict(), indent=2, sort_keys=True).encode()
    for attempt in range(2):
        try:
            entry = store.store(
                payload,
                label=f"solana-pools-{mint[:8]}",
                suffix=".json",
                note=(
                    "Solana RPC pool discovery for mint "
                    f"{mint} (getProgramAccounts, Raydium AMM V4 + "
                    "PumpSwap, base-mint memcmp)"
                ),
            )
            return entry.as_dict()
        except FileExistsError:
            if attempt == 1:
                raise
            time.sleep(1.1)
    raise RuntimeError("unreachable")


def _coingecko_coverage(resolution: TokenResolution) -> dict:
    """Degraded-mode CoinGecko coverage record for the report.

    States exactly what is missing and why, when it was
    observed, and how it recovers: a later investigation
    re-attempts CoinGecko normally. Recovery is across
    investigations, never inside one run — a budget block must
    never be re-tried in the same run, and a transient failure
    has already exhausted the transport's bounded retries.
    """
    kind = resolution.pools_error_kind or "unknown"
    status = "blocked" if kind == "budget_blocked" else "unavailable"
    if kind == "budget_blocked":
        reason = (
            "CoinGecko spend was refused by the budget breaker "
            "before this run (usage unknown or at/above 90% of the "
            "monthly allowance); no CoinGecko call was made."
        )
    elif kind == "rate_limited":
        reason = (
            "CoinGecko rate-limited the request (HTTP 429); the "
            "client's bounded retries were exhausted."
        )
    elif kind == "server_error":
        reason = "CoinGecko returned a server error (HTTP 5xx)."
    elif kind == "transport_unavailable":
        reason = (
            "CoinGecko is not configured on this deployment "
            "(no API key or helper available); no CoinGecko call "
            "reached the provider."
        )
    elif kind == "transport_error":
        reason = (
            "CoinGecko could not be reached (network failure or "
            "timeout); the client's bounded retries were exhausted."
        )
    elif kind == "auth_error":
        reason = (
            "CoinGecko rejected the request (HTTP 401/403 — key or "
            "plan error)."
        )
    elif kind == "not_found":
        reason = "CoinGecko returned no data for this mint (HTTP 404)."
    else:
        reason = (
            "CoinGecko pool discovery failed for this mint "
            f"(failure kind: {kind})."
        )
    return {
        "status": status,
        "kind": kind,
        "reason": reason,
        "observed_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "recovery": (
            "Re-run this investigation when CoinGecko is available: "
            "a later run re-attempts CoinGecko normally and can "
            "complete identity, pool discovery, market coverage "
            "and Route C measurement. This report's Solana findings "
            "stand on their own evidence and are not invalidated "
            "by the missing market data."
        ),
    }


def _run_degraded_investigation(
    mint: str,
    *,
    rpc,
    store: EvidenceStore,
    resolution: TokenResolution,
    pool: str | None,
    coingecko_block_reason: str | None,
    progress=None,
    creator_checkpoint_dir: str | Path | None = None,
    prior_creator_record: dict | None = None,
    prior_census_record: dict | None = None,
    prior_trace_record: dict | None = None,
    prior_pool_creations_record: dict | None = None,
    das=None,
    budget: _InvestigationBudget | None = None,
) -> CheckOutcome:
    """Full degraded-mode investigation (WS7 gap 46).

    CoinGecko could not establish pools (``resolution`` carries
    the failure) or was never called (budget block). The
    investigation proceeds on independent Solana evidence:

    1. on-chain mint facts (supply, decimals, authorities);
    2. pool discovery from the Solana RPC (Raydium AMM V4 +
       PumpSwap, base-mint memcmp);
    3. current vault balances for the discovered base-side pools
       (bounded reads, verified against the pool accounts).

    No CoinGecko call is made here, and no market summary or
    Route C measurement is attempted — both need CoinGecko
    trades. The report marks CoinGecko coverage unavailable /
    blocked explicitly, carries the recovery note, and its
    verdict stays INSUFFICIENT EVIDENCE: no risk conclusion is
    drawn from a degraded run.

    When the RPC cannot do pool discovery at all (no
    ``get_program_accounts`` — e.g. the WS4-era stubs), the
    legacy mint-facts path is preserved exactly: a
    ``could_not_run`` outcome with the on-chain mint facts and
    no invented pools.

    Status: ``"completed"`` when the on-chain mint was verified
    (the investigation ran and produced findings); otherwise
    ``"could_not_run"``. A caller-input error (unknown requested
    pool) raises ValueError before anything is stored.
    """
    def _say(message: str) -> None:
        if callable(progress):
            progress(message)

    if budget is None:
        budget = _InvestigationBudget()
    errors: list[str] = [resolution.pools_error or "Pool discovery failed"]
    # Confirmed budget reductions disclose in the report errors.
    budget.errors = errors
    evidence_entries: list[dict] = []
    identity_evidence_refs: list[str] = []

    _say("CoinGecko unavailable — continuing on Solana evidence")
    solana_mint = _collect_solana_mint_evidence(rpc, mint)
    largest_accounts = _collect_largest_accounts(rpc, mint)
    # Creator identification is Helius-RPC-only, so it runs in
    # degraded mode too: the walk needs no CoinGecko data.
    creator = _collect_creator(
        rpc, mint,
        checkpoint_dir=creator_checkpoint_dir,
        prior_creator_record=prior_creator_record,
        largest_accounts=largest_accounts,
        max_pages=budget.scaled(
            "creator walk", 200, _UNIT_CREATOR_PAGE_S, floor=1),
    )
    budget.confirm(
        "creator walk", creator,
        used=(creator.get("pages_walked_this_run")
              if isinstance(creator, dict) else None))
    # Holder census is DAS-only, so it runs in degraded mode
    # too: the walk needs no CoinGecko data. The supply
    # cross-check runs from the mint read above.
    das_client = (
        das if das is not None else _build_das_client(rpc)
    )
    census_pages = budget.scaled(
        "holder census", 50, _UNIT_CENSUS_PAGE_S)
    if census_pages == 0 and not _prior_complete(prior_census_record):
        holder_census = None
        budget.confirm(
            "holder census", None,
            skipped=das_client is not None)
    else:
        holder_census = _collect_holder_census(
            das_client, mint,
            checkpoint_dir=creator_checkpoint_dir,
            prior_census_record=prior_census_record,
            max_pages=max(1, census_pages),
            largest_accounts=largest_accounts,
            supply=_census_supply(solana_mint),
        )
        budget.confirm(
            "holder census", holder_census,
            used=(holder_census.get("pages_walked_this_run")
                  if isinstance(holder_census, dict) else None))
    if holder_census is not None:
        _say(
            "holder census: "
            f"{holder_census.get('status')}"
            + (
                f" ({holder_census.get('holder_count', 0):,} holders)"
                if holder_census.get("holder_count") is not None
                else ""
            )
        )
    # Transfer trace is Helius-RPC-only, so it runs in degraded
    # mode too: the walk needs no CoinGecko data. The targets
    # come from the creator record collected above.
    trace_total = budget.scaled(
        "transfer trace", 1000, _UNIT_TRACE_SIGNATURE_S)
    if trace_total == 0 and not _prior_complete(prior_trace_record):
        transfer_trace = None
        budget.confirm(
            "transfer trace", None,
            skipped=_prior_complete(creator))
    else:
        transfer_trace = _collect_transfer_trace(
            rpc, mint,
            checkpoint_dir=creator_checkpoint_dir,
            prior_trace_record=prior_trace_record,
            creator_record=creator,
            max_signatures_total=max(1, trace_total),
        )
        budget.confirm(
            "transfer trace", transfer_trace,
            used=(transfer_trace.get("signatures_walked_this_run")
                  if isinstance(transfer_trace, dict) else None))
    if transfer_trace is not None:
        _say(
            "transfer trace: "
            f"{transfer_trace.get('status')}"
            + (
                f" ({transfer_trace.get('transfer_count', 0)} "
                "transfer(s))"
                if transfer_trace.get("transfer_count") is not None
                else ""
            )
        )
    # Token-2022 extensions audit (insight 08a) is RPC-only,
    # so it runs in degraded mode too, like the creator /
    # census / trace reads. The CoinGecko reads (08b/08c) and
    # the pool-trade flow (08d) have no client / no selected
    # pool here, so they do not run and render UNKNOWN.
    token_extensions = (
        _collect_token_extensions(rpc, mint)
        if budget.gate("token extensions", 15.0) else None
    )
    if token_extensions is not None:
        _say(
            "token extensions: "
            f"{token_extensions.get('status')}"
        )
    # Liquidity lock (R4): collected after pool discovery
    # below, whose pools carry the LP mint. It stays None on
    # the legacy path (no pool discovery): no pools means no
    # check ran, and the §10 fact stays UNKNOWN with the
    # reason.
    liquidity_lock = None
    if not callable(getattr(rpc, "get_program_accounts", None)):
        # Legacy WS4 path (founder decision 4): the RPC cannot
        # discover pools, so only the on-chain mint facts are
        # collected. The report still records the CoinGecko
        # failure and claims no market intelligence from them.
        _say("Solana pool discovery is not available from this RPC client")
        report = build_report(
            resolution=resolution, market_summaries=[],
            observations=[], evidence_entries=[],
            errors=errors,
            solana_mint=solana_mint,
            largest_accounts=largest_accounts,
            identity_evidence_refs=identity_evidence_refs,
            creator=creator,
            holder_census=holder_census,
            transfer_trace=transfer_trace,
            token_extensions=token_extensions,
            liquidity_lock=liquidity_lock,
        )
        entries = store_report(store, mint, report)
        return CheckOutcome(
            mint=mint, status="could_not_run", exit_code=2,
            resolution=resolution, errors=errors,
            report=report, report_entries=entries,
        )

    discovery = discover_pools_for_mint(rpc, mint)
    for program, error in discovery.errors.items():
        errors.append(f"Solana {program} pool discovery: {error}")
    _say(
        f"Solana pool discovery: {len(discovery.pools)} pool(s) "
        f"({', '.join(sorted({p.dex for p in discovery.pools})) or 'none'})"
    )
    # Pool creation signatures are RPC-only, so they run in
    # degraded mode too: the walks need no CoinGecko data. The
    # bonding-curve pool takes the creator record's signature
    # with zero new calls (collected above). Only base-side pools
    # are walked — only they count toward identity confidence.
    pool_creations = _collect_pool_creations(
        rpc,
        [p for p in discovery.pools if p.base_mint == mint],
        mint=mint,
        checkpoint_dir=creator_checkpoint_dir,
        prior_pool_creations_record=prior_pool_creations_record,
        creator_record=creator,
        max_pages_total=budget.scaled(
            "pool creations", 400, _UNIT_POOL_CREATION_PAGE_S,
            floor=1),
    )
    budget.confirm(
        "pool creations", pool_creations,
        used=(pool_creations.get("pages_walked_this_run")
              if isinstance(pool_creations, dict) else None))
    if pool_creations is not None:
        _say(
            "pool creations: "
            f"{pool_creations.get('attested_count', 0)}/"
            f"{pool_creations.get('pool_count', 0)} pool(s) attested"
        )
    degraded = build_degraded_resolution(
        mint=mint,
        coingecko_resolution=resolution,
        solana_mint=solana_mint,
        discovery=discovery,
        coingecko_block_reason=coingecko_block_reason,
        pool_creations=pool_creations,
    )
    # Caller-input error (unknown requested pool) raises before
    # anything is stored, mirroring the normal path.
    if pool is not None:
        selected = next(
            (p for p in degraded.base_side_pools if p.address == pool),
            None,
        )
        if selected is None:
            raise ValueError(
                f"pool {pool} is not a discovered base-side pool for "
                f"mint {mint}; refusing to measure an undiscovered pool"
            )
    base_side = [p for p in discovery.pools if p.base_mint == mint]
    collect_pool_vault_balances(rpc, base_side)
    discovery.vault_balance_pools_read = sum(
        1 for p in base_side
        if p.vault_balances_observed_at is not None
    )
    discovery.vault_balance_pools_skipped = max(
        0, len(base_side) - MAX_VAULT_BALANCE_POOLS
    )
    _say(
        f"vault balances read for {discovery.vault_balance_pools_read} "
        f"pool(s)"
    )
    # Liquidity lock (R4): per-pool lock status from the LP
    # mint, read here — after pool discovery, whose pools
    # carry the LP mint — on the same terms as the normal
    # path. The creator wallet is passed only when the creator
    # lookup completed.
    liquidity_pools = budget.scaled(
        "liquidity lock", 10, _UNIT_LIQUIDITY_POOL_S)
    if liquidity_pools == 0:
        liquidity_lock = None
        budget.confirm(
            "liquidity lock", None, skipped=bool(discovery.pools))
    else:
        liquidity_lock = _collect_liquidity_lock(
            rpc, das_client, mint,
            pools=[p.to_dict() for p in discovery.pools],
            creator_wallet=(
                creator.get("creator")
                if isinstance(creator, dict)
                and creator.get("status") == "complete"
                else None
            ),
            max_pools=liquidity_pools,
        )
        budget.confirm(
            "liquidity lock", liquidity_lock,
            bound=(isinstance(liquidity_lock, dict)
                   and bool(liquidity_lock.get("pools_skipped"))))
    if liquidity_lock is not None:
        _say(
            "liquidity lock: "
            f"{liquidity_lock.get('status')}"
            + (
                f" ({liquidity_lock.get('pools_determined', 0)} of "
                f"{liquidity_lock.get('pools_attempted', 0)} "
                "pool(s) determined)"
                if liquidity_lock.get("pools_attempted")
                else ""
            )
        )
    artifact = _store_solana_discovery_artifact(store, mint, discovery)
    evidence_entries.append(artifact)
    identity_evidence_refs = [
        f"evidence {artifact['filename']} sha256 {artifact['sha256']}"
    ]
    coverage = _coingecko_coverage(degraded)
    report = build_report(
        resolution=degraded,
        market_summaries=[],
        observations=[],
        evidence_entries=evidence_entries,
        errors=errors,
        solana_mint=solana_mint,
        largest_accounts=largest_accounts,
        solana_pool_facts=[p.to_dict() for p in discovery.pools],
        degraded_mode=True,
        coingecko_coverage=coverage,
        identity_evidence_refs=identity_evidence_refs,
        creator=creator,
        holder_census=holder_census,
        transfer_trace=transfer_trace,
        token_extensions=token_extensions,
        pool_creations=pool_creations,
        liquidity_lock=liquidity_lock,
    )
    entries = store_report(store, mint, report)
    mint_verified = bool(
        isinstance(solana_mint, dict) and not solana_mint.get("error")
    )
    if mint_verified:
        return CheckOutcome(
            mint=mint, status="completed", exit_code=0,
            resolution=degraded, errors=errors,
            evidence_entries=evidence_entries,
            report=report, report_entries=entries,
        )
    return CheckOutcome(
        mint=mint, status="could_not_run", exit_code=2,
        resolution=degraded, errors=errors,
        evidence_entries=evidence_entries,
        report=report, report_entries=entries,
    )


def store_report(
    store: EvidenceStore, mint: str, report: CheckReport
) -> tuple[dict, dict]:
    """Store the Markdown + JSON report write-once; return both entries.

    Retries once after a 1.1 s pause if both files land in the same
    UTC second as an earlier report for this mint (the store
    refuses overwrites; a same-second collision is a retry, not a
    silent rename).
    """
    for attempt in range(2):
        try:
            md_entry = store.store(
                report.markdown.encode(), label=f"check-{mint[:8]}",
                suffix=".md",
                note=f"Tailproof check report (Markdown) for mint {mint}",
            )
            json_entry = store.store(
                json.dumps(report.data, indent=2).encode(),
                label=f"check-{mint[:8]}", suffix=".json",
                note=f"Tailproof check report (JSON) for mint {mint}",
            )
            return md_entry.as_dict(), json_entry.as_dict()
        except FileExistsError:
            if attempt == 1:
                raise
            time.sleep(1.1)
    raise RuntimeError("unreachable")


@dataclass
class CheckOutcome:
    """Everything one :func:`check_mint` call established.

    ``status`` is ``"completed"`` when the check ran to a report
    (even when the verdict is INSUFFICIENT EVIDENCE) and
    ``"could_not_run"`` when pool discovery failed — a report is
    still written in that case, so the failure is on the record,
    and ``exit_code`` is 2. Caller-input errors (invalid mint,
    unknown or unmeasurable requested pool) raise ValueError
    before anything is stored.
    """

    mint: str
    status: str
    exit_code: int
    resolution: TokenResolution | None = None
    selected_pool: object = None
    market_summaries: list[MarketSummary] = field(default_factory=list)
    observations: list[LiquidityObservation] = field(default_factory=list)
    evidence_entries: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    report: CheckReport | None = None
    report_entries: tuple[dict, dict] | None = None


def check_mint(
    mint: str,
    *,
    coingecko: CoinGeckoClient | None = None,
    rpc: SolanaRpcClient,
    store: EvidenceStore,
    pool: str | None = None,
    progress: object = None,
    market_checkpoint_dir: str | Path | None = None,
    coingecko_block_reason: str | None = None,
    geckoterminal: GeckoTerminalClient | None = None,
    jupiter: JupiterClient | None = None,
    jupiter_tokens=None,
    creator_checkpoint_dir: str | Path | None = None,
    prior_creator_record: dict | None = None,
    prior_census_record: dict | None = None,
    prior_owner_scan_record: dict | None = None,
    prior_trace_record: dict | None = None,
    prior_pool_creations_record: dict | None = None,
    prior_originality_record: dict | None = None,
    das=None,
    time_budget_s: float = INVESTIGATION_SOFT_BUDGET_S,
    elapsed_before_s: float = 0.0,
) -> CheckOutcome:
    """Run one full mint check through the shared engine.

    ``progress`` is an optional callable taking one string (a
    human-readable progress line); callers that present progress
    pass it, headless callers leave it unset. Raises ValueError
    for caller-input errors (requested pool unknown or not
    measurable for this mint) before anything is stored.

    ``market_checkpoint_dir`` enables checkpoint resume for the
    market summary (Phase C, C1): the creation+24h window is
    fetched at most ``max_new_pages`` pages per check and completes
    across checks instead of re-fetching the first pages every
    time. Unset (the default) keeps the original single-shot
    page-capped fetch.

    ``coingecko`` may be None: the budget breaker refused the
    CoinGecko spend before the run, so no CoinGecko client
    exists for this run and no CoinGecko call is possible. The
    investigation then runs in degraded mode on Solana evidence
    (WS7 gap 46) with ``coingecko_block_reason`` recorded as
    the coverage reason. The same degraded path runs when a
    provided CoinGecko client fails pool discovery (outage,
    rate limit, timeout, auth/plan error).

    ``geckoterminal`` may be None (the default): no GeckoTerminal
    cross-check runs and the report's ``solana_pools`` stays []
    on the normal path, as before. When provided (Route 3), the
    free keyless GeckoTerminal token->pools endpoint is called
    once per investigation (1-2 calls, zero CoinGecko cost) as a
    second source / cross-check of the CoinGecko pool list, and
    the report carries it as ``solana_pools`` with each entry
    labelled ``source: "geckoterminal"`` plus the full attempt
    outcome in ``geckoterminal_pools``. It runs on the normal
    path only: in degraded mode there is no CoinGecko list to
    cross-check, and ``solana_pools`` there already carries the
    RPC-discovered pools. The same client also supplies the
    hourly OHLCV for the measured pool when CoinGecko OHLCV is
    unavailable (PumpSwap pools, and any pool whose CoinGecko
    OHLCV returns empty or errors): the keyless GeckoTerminal
    ``ohlcv/hour`` endpoint, threaded through
    ``summarize_pool_market`` as ``geckoterminal``. Candles are
    recorded OBSERVED with their source, and the candle volume
    sum stays a cross-check only — the window volume still comes
    from trade rows.

    ``creator_checkpoint_dir`` enables checkpoint resume for the
    creator walk (``tailproof.identity.creator``): the walk to
    the mint's earliest signature runs at most
    ``CREATOR_WALK_PAGE_BUDGET`` pages per check and completes
    across checks instead of re-paging from the newest signature
    every time. Unset (the default) it falls back to
    ``market_checkpoint_dir`` — the same ``checkpoints/``
    sibling of the evidence store. ``prior_creator_record`` is
    a completed creator record from a stored investigation
    (the durable path — Postgres); when valid it is reused with
    zero RPC calls, and only the holding is re-read fresh.

    ``prior_census_record`` is a completed holder-census record
    from a stored investigation (the durable path — Postgres);
    when valid AND observed within 24 hours it is reused with
    zero DAS calls, otherwise the census is re-fetched. A census
    is a snapshot: the reused record carries its observation
    time, and the report states it.

    ``prior_owner_scan_record`` is a completed owner-scan record
    from a stored investigation (the durable path — Postgres);
    when valid AND observed within 24 hours AND computed from
    this investigation's census snapshot it is reused with zero
    RPC calls, otherwise the scan runs. ``das`` is an injected DAS
    client (a test seam, like ``coingecko`` / ``geckoterminal``);
    when None the client is built from the RPC URL — the DAS
    endpoint is the same Helius host — and when the RPC URL is
    not a Helius host no census lookup runs.

    ``prior_trace_record`` is a transfer-trace record from a
    stored investigation (the durable path — Postgres); when
    valid AND complete AND observed within 24 hours it is reused
    with zero RPC calls. Otherwise the trace resumes: a
    complete-but-stale record refreshes incrementally (only
    signatures newer than its newest are walked) and an
    incomplete record resumes from its cursor — a creator-scale
    wallet cannot complete in one run, so the durable resume
    state must survive a deploy in Postgres, not only in the
    ephemeral checkpoint file.

    ``jupiter`` may be None (the default): no exit simulation
    runs and the report's ``executability`` is None (rendered
    UNKNOWN, "no exit simulation ran"). When provided (insight
    04), the keyless Jupiter Swap API v1 quote endpoint is
    called once per tier ($500 / $2,500 / $10,000, zero cost)
    for the measured pool, and the report carries the quoted
    tiers as OBSERVED measurements with their quote times, plus
    the CoinGecko-spot-vs-Jupiter gap in bps. It runs on the
    normal path only, after the Route C measurement: when no
    measurable pool exists the simulation is UNKNOWN with the
    reason — never a simulated number from an unmeasured pool.
    Each quoted tier's raw Jupiter response is stored write-once
    in the evidence store.

    ``jupiter_tokens`` may be None (the default): the Jupiter
    source of candidate discovery is recorded not-attempted and
    the discovery record states ``complete: False`` with that
    boundary. When provided (D-19A), the keyless Jupiter Token
    API v2 search endpoint is called once per investigation
    (name/symbol search, zero cost) and the report carries the
    CandidateDiscovery record with the Jupiter-sourced
    candidates (verification, links, dev). It runs on the normal
    path only. The service layer never auto-builds a live token
    client inside a check, so tests with stub clients make no
    network calls; the engine builds it (like the quote client)
    on the non-blocked path.

    ``prior_pool_creations_record`` is a pool-creations record
    from a stored investigation (the durable path — Postgres);
    completed per-pool entries are reused with zero RPC calls
    and incomplete entries resume from their stored cursor, so
    a busy pool's walk completes across investigations instead
    of restarting. ``prior_originality_record`` is a complete
    same-symbol ordering record from a stored investigation;
    when complete and observed within 24 hours it is reused
    with zero CoinGecko calls, since a later copycat cannot
    displace the earliest mint.
    """
    mint = validate_mint_address(mint)
    budget = _InvestigationBudget(
        time_budget_s, elapsed_before_s=elapsed_before_s)

    def _say(message: str) -> None:
        if callable(progress):
            progress(message)

    errors: list[str] = []
    # Confirmed budget reductions disclose in the report errors.
    budget.errors = errors
    evidence_entries: list[dict] = []
    # WS3 (§7.1): the identity finding's evidence refs. Empty on
    # the could_not_run path (no token→pools response exists);
    # filled after pool selection (see below) when a response was
    # fetched and persisted as a write-once artifact.
    identity_evidence_refs: list[str] = []

    _say(f"Resolving identity and discovering pools for {mint}")
    if coingecko is None:
        # CoinGecko blocked before the run (budget breaker): no
        # CoinGecko call is possible in this run. The
        # investigation proceeds in degraded mode on Solana
        # evidence (WS7 gap 46) — never a failed record with no
        # report while Solana work remains available.
        _say("CoinGecko blocked for this run — degraded mode")
        resolution = TokenResolution(
            mint=mint,
            name=None,
            symbol=None,
            decimals=None,
            record=TokenRecord(mint=mint, pools=[]),
            token_lookup_error=(
                "CoinGecko unavailable: "
                f"{coingecko_block_reason or 'budget block'}"
            ),
            token_error_kind="budget_blocked",
            pools_error="Pool discovery failed",
            pools_error_kind="budget_blocked",
            pools_source="none",
            pools_complete=False,
        )
        resolution.record.confidence = Confidence.UNRESOLVED
        return _run_degraded_investigation(
            mint, rpc=rpc, store=store, resolution=resolution,
            pool=pool, coingecko_block_reason=coingecko_block_reason,
            progress=progress,
            creator_checkpoint_dir=(
                creator_checkpoint_dir or market_checkpoint_dir
            ),
            prior_creator_record=prior_creator_record,
            prior_census_record=prior_census_record,
            prior_trace_record=prior_trace_record,
            prior_pool_creations_record=prior_pool_creations_record,
            das=das,
            budget=budget,
        )
    resolution = resolve_token(mint, coingecko)
    _say(
        f"identity confidence: {resolution.confidence.value}; "
        f"{len(resolution.pools)} pool(s) discovered "
        f"({len(resolution.base_side_pools)} base-side, "
        f"{len(resolution.measurable_candidates)} measurable candidates)"
    )
    if resolution.pools_error:
        _say(f"POOL DISCOVERY FAILED: {resolution.pools_error}")
        # Degraded mode (WS7 gap 46): CoinGecko could not
        # establish pools, so the investigation continues on
        # independent Solana evidence — identity, pool discovery
        # and current vault facts from the RPC — instead of
        # stopping at the WS4 mint-facts report. The report
        # still records the CoinGecko failure and claims no
        # market intelligence from the Solana facts.
        return _run_degraded_investigation(
            mint, rpc=rpc, store=store, resolution=resolution,
            pool=pool, coingecko_block_reason=None,
            progress=progress,
            creator_checkpoint_dir=(
                creator_checkpoint_dir or market_checkpoint_dir
            ),
            prior_creator_record=prior_creator_record,
            prior_census_record=prior_census_record,
            prior_trace_record=prior_trace_record,
            prior_pool_creations_record=prior_pool_creations_record,
            das=das,
            budget=budget,
        )

    # B7 (master closure): the normal CoinGecko path never
    # collected the independent on-chain mint facts, so every
    # normal-path report carried solana_mint=None even when the
    # RPC could have established them (run-3 §3D). Collect them
    # once here — one RPC get_mint_info read, zero CoinGecko
    # cost — and pass them to every normal-path build_report
    # below. When the RPC has no get_mint_info this returns
    # None (unchanged behaviour); on failure it returns
    # {"error": ...}, the same semantics as the degraded path.
    # solana_pools stays [] on the normal path when no
    # GeckoTerminal client is provided: no Solana pool discovery
    # runs, and the boundary vault balances Route C records are
    # post-boundary-tx balances, not current getProgramAccounts
    # discoveries — shaping them into SolanaPool entries would
    # mislabel them. With a GeckoTerminal client (Route 3), the
    # free keyless token->pools list populates solana_pools as a
    # second source / cross-check of the CoinGecko list, each
    # entry labelled source "geckoterminal" — those entries carry
    # no vault addresses and are never shaped into SolanaPool
    # entries either (see _collect_geckoterminal_pools).
    solana_mint = _collect_solana_mint_evidence(rpc, mint)
    # Route 1: the top-20 token accounts, one RPC call, zero
    # CoinGecko cost. Collected here — after identity
    # resolution, before pool selection — so every normal-path
    # report carries it, including the no-measurable-pool paths.
    # The measured pool's vaults are labelled at report time
    # (Route C identifies them later in this run).
    largest_accounts = _collect_largest_accounts(rpc, mint)
    # Creator identification (deployer/creator fact): the bounded,
    # checkpoint-resumed walk to the mint's earliest signature,
    # Helius RPC only, zero CoinGecko cost. Collected here — after
    # the largest-accounts read, so the holding can be matched
    # against it — and carried into every normal-path report
    # below. The checkpoint dir defaults to the market
    # checkpoint dir (the same `checkpoints/` sibling); a valid
    # prior record from a stored investigation is reused with
    # zero walk calls, and only the holding is re-read fresh.
    creator = _collect_creator(
        rpc, mint,
        checkpoint_dir=creator_checkpoint_dir or market_checkpoint_dir,
        prior_creator_record=prior_creator_record,
        largest_accounts=largest_accounts,
        max_pages=budget.scaled(
            "creator walk", 200, _UNIT_CREATOR_PAGE_S, floor=1),
    )
    budget.confirm(
        "creator walk", creator,
        used=(creator.get("pages_walked_this_run")
              if isinstance(creator, dict) else None))
    if creator is not None:
        _say(
            "creator lookup: "
            f"{creator.get('status')}"
            + (
                f" ({creator.get('creator', '')[:8]})"
                if creator.get("creator") else ""
            )
        )
    # Pool creation signatures (identity confidence): the bounded,
    # checkpoint-resumed oldest-signature walk per base-side pool,
    # Helius RPC only, zero CoinGecko cost. Collected here — after
    # the creator collection, so the bonding-curve pool takes the
    # creator record's signature with zero new calls — and applied
    # to the resolution at once, so every normal-path report below
    # (including the no-measurable-pool paths) carries the attested
    # confidence. A valid prior record from a stored investigation
    # reuses completed per-pool entries with zero walk calls, and
    # incomplete entries resume from their stored cursor.
    pool_creations = _collect_pool_creations(
        rpc, resolution.base_side_pools,
        mint=mint,
        checkpoint_dir=creator_checkpoint_dir or market_checkpoint_dir,
        prior_pool_creations_record=prior_pool_creations_record,
        creator_record=creator,
        max_pages_total=budget.scaled(
            "pool creations", 400, _UNIT_POOL_CREATION_PAGE_S,
            floor=1),
    )
    budget.confirm(
        "pool creations", pool_creations,
        used=(pool_creations.get("pages_walked_this_run")
              if isinstance(pool_creations, dict) else None))
    if pool_creations is not None:
        apply_pool_creations(resolution, pool_creations)
        _say(
            "pool creations: "
            f"{pool_creations.get('attested_count', 0)}/"
            f"{pool_creations.get('pool_count', 0)} pool(s) attested; "
            f"identity confidence: {resolution.confidence.value}"
        )
    # Same-symbol first-creation ordering (originality evidence):
    # a paged CoinGecko search for the symbol, exact name+symbol
    # match, distinct-mint set, earliest creation ordering.
    # Collected here — after identity resolution, so the token
    # name/symbol are known — and carried into every normal-path
    # report below. A complete record observed within 24 hours is
    # reused with zero CoinGecko calls. Runs on the normal path
    # only: in degraded mode there is no CoinGecko client and no
    # name/symbol to search by.
    originality = _collect_originality(
        coingecko,
        mint=mint,
        name=resolution.name,
        symbol=resolution.symbol,
        prior_originality_record=prior_originality_record,
        max_pages=budget.scaled(
            "same-symbol ordering", 30, _UNIT_SEARCH_PAGE_S,
            floor=1),
    )
    budget.confirm(
        "same-symbol ordering", originality,
        used=(originality.get("pages_fetched")
              if isinstance(originality, dict) else None))
    if originality is not None:
        _say(
            "same-symbol ordering: "
            f"{originality.get('status')}"
            + (
                f" ({originality.get('candidate_count', 0)} candidate "
                "mint(s))"
                if originality.get("candidate_count") is not None
                else ""
            )
        )
    # Candidate discovery (D-19A): competing mints with match
    # reasons, metadata, verification status, and pool chronology
    # — candidates, never copycat verdicts. Runs after the
    # ordering (it reuses the CoinGecko candidate set) and after
    # the DAS client exists: Jupiter Token API v2 adds
    # verification/links/dev, one Helius DAS getAssetBatch (10
    # credits) enriches the whole set with Metaplex metadata.
    # ``jupiter_tokens`` may be None (Jupiter recorded
    # not-attempted); ``das_client`` is the same client the
    # census below reuses (None for stubs / non-Helius hosts).
    # mint_created_at stays null on every candidate until
    # D-19C(i). Normal path only.
    das_client = das if das is not None else _build_das_client(rpc)
    candidate_discovery = _collect_candidate_discovery(
        coingecko, jupiter_tokens, das_client,
        mint=mint,
        name=resolution.name,
        symbol=resolution.symbol,
        max_pages=budget.scaled(
            "candidate discovery", 30, _UNIT_SEARCH_PAGE_S,
            floor=1),
    )
    budget.confirm("candidate discovery", candidate_discovery)
    if candidate_discovery is not None:
        _say(
            "candidate discovery: "
            f"{candidate_discovery.get('status')}"
            + (
                f" ({candidate_discovery.get('candidate_count', 0)} "
                "candidate(s))"
                if candidate_discovery.get("candidate_count")
                is not None
                else ""
            )
        )
    # Holder census (Helius DAS getTokenAccounts): the full
    # holder census for this mint, grouped by owner. Collected
    # here — after the largest-accounts read, so the supply for
    # the cross-check is already in hand — and carried into
    # every normal-path report below. A valid prior record from
    # a stored investigation observed within 24 hours is reused
    # with zero DAS calls; otherwise the walk runs (11 pages,
    # ~10 s for JOB) and resumes from its checkpoint when the
    # per-run budget is hit. ``das`` is an injected DAS client
    # (a test seam, like ``coingecko`` / ``geckoterminal``);
    # otherwise the client is built from the RPC URL — the DAS
    # endpoint is the same Helius host. (``das_client`` was built
    # above for candidate discovery and is reused here.)
    census_pages = budget.scaled(
        "holder census", 50, _UNIT_CENSUS_PAGE_S)
    if census_pages == 0 and not _prior_complete(prior_census_record):
        holder_census = None
        budget.confirm(
            "holder census", None,
            skipped=das_client is not None)
    else:
        holder_census = _collect_holder_census(
            das_client, mint,
            checkpoint_dir=creator_checkpoint_dir or market_checkpoint_dir,
            prior_census_record=prior_census_record,
            largest_accounts=largest_accounts,
            supply=_census_supply(solana_mint),
            max_pages=max(1, census_pages),
        )
        budget.confirm(
            "holder census", holder_census,
            used=(holder_census.get("pages_walked_this_run")
                  if isinstance(holder_census, dict) else None))
    if holder_census is not None:
        _say(
            "holder census: "
            f"{holder_census.get('status')}"
            + (
                f" ({holder_census.get('holder_count', 0):,} holders)"
                if holder_census.get("holder_count") is not None
                else ""
            )
        )
    # Route 3: the GeckoTerminal pool-list cross-check, 1-2 calls
    # to a separate free endpoint, zero CoinGecko cost. Collected
    # here — after identity resolution, so the CoinGecko pool
    # addresses are available for the comparison — and carried
    # into every normal-path report below. A missing client means
    # no cross-check ran (None); a failed or inconclusive fetch
    # is recorded as such in the result, never as an empty list.
    geckoterminal_pools = (
        _collect_geckoterminal_pools(
            geckoterminal, mint,
            coingecko_addresses={p.address for p in resolution.pools},
        )
        if (geckoterminal is None
            or budget.gate("GeckoTerminal cross-check", 50.0))
        else None
    )
    if geckoterminal_pools is not None:
        _say(
            "GeckoTerminal cross-check: "
            f"{geckoterminal_pools.get('status')} "
            f"({geckoterminal_pools.get('pool_count', 0)} pools, "
            f"{geckoterminal_pools.get('attempts', 0)} attempt(s))"
        )
    # Owner scan (DAS census + vault-owner scan): enumerate the
    # mint's in-scope pools on-chain and cross-check them against
    # the provider lists. Runs here — after the census and the
    # GeckoTerminal cross-check, so the provider-address union
    # (CoinGecko pool list + GeckoTerminal pool list when it ran)
    # is available — and on the normal path only: in degraded
    # mode there is no provider pool list to cross-check, and
    # the degraded path's own pool discovery stands. When the
    # scan forced a live census re-walk (bootstrap path), the
    # fresh census replaces the reused one below: the scan was
    # computed from the fresh snapshot.
    provider_addresses = {p.address for p in resolution.pools}
    if isinstance(geckoterminal_pools, dict):
        for gt_pool in geckoterminal_pools.get("pools") or []:
            if isinstance(gt_pool, dict) and gt_pool.get("address"):
                provider_addresses.add(gt_pool["address"])
    # Split the remaining time: batches and a possible forced
    # census re-walk (2x pages on supply-mismatch retry) must not
    # each claim all of it.
    owner_batches = budget.scaled(
        "owner scan", 500, _UNIT_OWNER_BATCH_S, share=0.5)
    owner_census_pages = budget.scaled(
        "owner-scan census", 50, _UNIT_CENSUS_PAGE_S, share=0.5)
    census_before_owner = holder_census
    if owner_batches == 0 and not _prior_complete(
            prior_owner_scan_record):
        owner_scan = None
        budget.confirm(
            "owner scan", None,
            skipped=_prior_complete(holder_census))
        budget.confirm("owner-scan census", None)
    else:
        owner_scan, holder_census = _collect_owner_scan(
            rpc, das_client, mint,
            census_record=holder_census,
            prior_scan_record=prior_owner_scan_record,
            checkpoint_dir=creator_checkpoint_dir or market_checkpoint_dir,
            supply=_census_supply(solana_mint),
            provider_addresses=provider_addresses,
            max_batches=max(1, owner_batches),
            census_max_pages=max(1, owner_census_pages),
        )
        budget.confirm(
            "owner scan", owner_scan,
            bound=(isinstance(owner_scan, dict)
                   and "batch per-run budget"
                   in (owner_scan.get("error") or "")))
        # The re-walk reduction is disclosed only when a re-walk
        # actually happened (fresh census replaced the input)
        # and did not complete.
        budget.confirm(
            "owner-scan census",
            holder_census
            if holder_census is not census_before_owner else None,
        )
    if owner_scan is not None:
        _say(
            "owner scan: "
            f"{owner_scan.get('status')}"
            + (
                f" ({owner_scan.get('pool_count', 0)} in-scope "
                f"pool(s), {owner_scan.get('on_chain_only_count', 0)} "
                "on-chain-only)"
                if owner_scan.get("status") == "complete"
                else ""
            )
        )
    # Liquidity lock (R4): per-pool lock status from the LP
    # mint, read here — after the owner scan, whose pools
    # carry the LP mint — and carried into every normal-path
    # report below. The creator wallet is passed only when the
    # creator lookup completed, so LP holders are flagged
    # against an identified wallet, never a guessed one. No
    # pools (no scan, or an incomplete one) means no check ran:
    # the collector returns None and the §10 fact stays UNKNOWN
    # with the reason.
    liquidity_pools = budget.scaled(
        "liquidity lock", 10, _UNIT_LIQUIDITY_POOL_S)
    if liquidity_pools == 0:
        liquidity_lock = None
        budget.confirm(
            "liquidity lock", None,
            skipped=bool(isinstance(owner_scan, dict)
                         and owner_scan.get("pools")))
    else:
        liquidity_lock = _collect_liquidity_lock(
            rpc, das_client, mint,
            pools=(
                owner_scan.get("pools")
                if isinstance(owner_scan, dict) else None
            ),
            creator_wallet=(
                creator.get("creator")
                if isinstance(creator, dict)
                and creator.get("status") == "complete"
                else None
            ),
            max_pools=liquidity_pools,
        )
        budget.confirm(
            "liquidity lock", liquidity_lock,
            bound=(isinstance(liquidity_lock, dict)
                   and bool(liquidity_lock.get("pools_skipped"))))
    if liquidity_lock is not None:
        _say(
            "liquidity lock: "
            f"{liquidity_lock.get('status')}"
            + (
                f" ({liquidity_lock.get('pools_determined', 0)} of "
                f"{liquidity_lock.get('pools_attempted', 0)} "
                "pool(s) determined)"
                if liquidity_lock.get("pools_attempted")
                else ""
            )
        )
    # Transfer trace (observed direct token transfers): the
    # traced wallets' transfers for this mint, decoded from
    # their transactions. Runs here — after the creator
    # collection, so the trace targets (the creator wallet plus
    # the other signers of the creation transaction) are derived
    # from the creator record — and is carried into every
    # normal-path report below. A completed record observed
    # within 24 hours is reused with zero RPC calls; otherwise
    # the bounded per-wallet walk runs and resumes from its
    # checkpoint (or the stored record) in a later investigation.
    trace_total = budget.scaled(
        "transfer trace", 1000, _UNIT_TRACE_SIGNATURE_S)
    if trace_total == 0 and not _prior_complete(prior_trace_record):
        transfer_trace = None
        budget.confirm(
            "transfer trace", None,
            skipped=_prior_complete(creator))
    else:
        transfer_trace = _collect_transfer_trace(
            rpc, mint,
            checkpoint_dir=creator_checkpoint_dir or market_checkpoint_dir,
            prior_trace_record=prior_trace_record,
            creator_record=creator,
            max_signatures_total=max(1, trace_total),
        )
        budget.confirm(
            "transfer trace", transfer_trace,
            used=(transfer_trace.get("signatures_walked_this_run")
                  if isinstance(transfer_trace, dict) else None))
    if transfer_trace is not None:
        _say(
            "transfer trace: "
            f"{transfer_trace.get('status')}"
            + (
                f" ({transfer_trace.get('transfer_count', 0)} "
                "transfer(s))"
                if transfer_trace.get("transfer_count") is not None
                else ""
            )
        )
    # Insight 08 (underused evidence): the RPC-only extensions
    # audit and the CoinGecko top-trader flow run here — after
    # identity resolution, before pool selection — and are
    # carried into every normal-path report below. The
    # pool-dependent reads (developer holding, pool-trade flow)
    # run after pool selection, once a pool exists.
    token_extensions = (
        _collect_token_extensions(rpc, mint)
        if budget.gate("token extensions", 15.0) else None
    )
    if token_extensions is not None:
        _say(
            "token extensions: "
            f"{token_extensions.get('status')}"
        )
    top_trader_flow = (
        _collect_top_trader_flow(coingecko, mint)
        if budget.gate("top-trader flow", 15.0) else None
    )
    if top_trader_flow is not None:
        _say(
            "top-trader flow: "
            f"{top_trader_flow.get('status')}"
            + (
                f" ({top_trader_flow.get('trader_count', 0)} "
                "trader(s))"
                if top_trader_flow.get("trader_count") is not None
                else ""
            )
        )

    # -- pool selection ---------------------------------------------------
    if pool is not None:
        selected = next(
            (p for p in resolution.base_side_pools if p.address == pool),
            None,
        )
        if selected is None:
            raise ValueError(
                f"pool {pool} is not a discovered base-side pool for "
                f"mint {mint}; refusing to measure an undiscovered pool"
            )
        if not selected.measurable_candidate:
            raise ValueError(
                f"pool {pool} is identified but not measured — "
                f"{selected.not_measured_reason}"
            )
    else:
        candidates = sorted(
            resolution.measurable_candidates,
            key=lambda p: p.pool_created_at or "9999",
        )
        selected = candidates[0] if candidates else None
    # Insight 08 (continued): the pool-dependent reads run once
    # a pool is selected — developer holding from the CoinGecko
    # pool info, pool-trade flow from the keyless GeckoTerminal
    # trades endpoint. With no measurable pool neither runs and
    # both render UNKNOWN. This sits after pool selection on
    # purpose, like the WS3 artifact below: a caller-input error
    # (unknown or unmeasurable requested pool) raises before
    # any of these reads run.
    dev_holding = None
    wash_tape = None
    if selected is not None:
        dev_holding = (
            _collect_dev_holding(
                coingecko, selected.address, mint=mint,
            )
            if budget.gate("developer holding", 15.0) else None
        )
        if dev_holding is not None:
            _say(
                "developer holding: "
                f"{dev_holding.get('status')}"
            )
        wash_tape = (
            _collect_wash_tape(selected.address)
            if budget.gate("pool-trade flow", 20.0) else None
        )
        if wash_tape is not None:
            _say(
                "pool-trade flow: "
                f"{wash_tape.get('status')}"
                + (
                    f" ({wash_tape.get('trade_count', 0)} trade(s))"
                    if wash_tape.get("trade_count") is not None
                    else ""
                )
            )
    # WS3 (§7.1): close the CoinGecko artifact hole. The
    # token→pools response was already fetched by resolve_token;
    # persist it write-once now so the identity finding carries
    # a real artifact reference. Only when a response exists:
    # on the could_not_run path (pool discovery failed) there
    # is none, and the identity finding stays UNKNOWN with empty
    # refs and an explicit explanation. This sits AFTER pool
    # selection on purpose: a caller-input error (unknown or
    # unmeasurable requested pool) raises before anything is
    # stored, so a rejected check leaves the evidence store
    # empty.
    if resolution.pools_response is not None:
        artifact = _store_identity_artifact(
            store, mint, resolution.pools_response
        )
        evidence_entries.append(artifact)
        identity_evidence_refs = [
            f"evidence {artifact['filename']} sha256 {artifact['sha256']}"
        ]
    if selected is None:
        _say("no measurable pool: every discovered pool is identified, "
             "not measured (see report §2)")
        report = build_report(
            resolution=resolution, market_summaries=[],
            observations=[], evidence_entries=evidence_entries, errors=errors,
            identity_evidence_refs=identity_evidence_refs,
            solana_mint=solana_mint,
            largest_accounts=largest_accounts,
            geckoterminal_pools=geckoterminal_pools,
            creator=creator,
            holder_census=holder_census,
            owner_scan=owner_scan,
            transfer_trace=transfer_trace,
            token_extensions=token_extensions,
            top_trader_flow=top_trader_flow,
            dev_holding=dev_holding,
            wash_tape=wash_tape,
            # Insight 04: no measurable pool means no measured exit
            # venue — UNKNOWN, never a simulated number.
            executability=unknown_executability(
                mint=mint, pool=None,
                reason=(
                    "No measurable pool exists for this token, so "
                    "there is no measured exit venue to quote "
                    "against."
                ),
            ).to_dict(),
            pool_creations=pool_creations,
            originality=originality,
            candidate_discovery=candidate_discovery,
            liquidity_lock=liquidity_lock,
        )
        entries = store_report(store, mint, report)
        return CheckOutcome(
            mint=mint, status="completed", exit_code=0,
            resolution=resolution, errors=errors,
            evidence_entries=evidence_entries,
            report=report, report_entries=entries,
        )
    _say(f"Selected pool {selected.address} "
         f"({selected.name}, {selected.program})")

    if not selected.pool_created_at:
        errors.append(
            f"pool {selected.address} has no pool_created_at; the "
            "creation+24h window cannot be anchored"
        )
        report = build_report(
            resolution=resolution, market_summaries=[],
            observations=[], evidence_entries=evidence_entries, errors=errors,
            identity_evidence_refs=identity_evidence_refs,
            solana_mint=solana_mint,
            largest_accounts=largest_accounts,
            geckoterminal_pools=geckoterminal_pools,
            creator=creator,
            holder_census=holder_census,
            owner_scan=owner_scan,
            transfer_trace=transfer_trace,
            token_extensions=token_extensions,
            top_trader_flow=top_trader_flow,
            dev_holding=dev_holding,
            wash_tape=wash_tape,
            # Insight 04: the pool could not be anchored, so no
            # measurement ran and there is no exit venue.
            executability=unknown_executability(
                mint=mint, pool=selected.address,
                reason=(
                    "No exit simulation ran: the measured pool has "
                    "no creation time, so the investigation could "
                    "not establish a measured exit venue."
                ),
            ).to_dict(),
            pool_creations=pool_creations,
            originality=originality,
            candidate_discovery=candidate_discovery,
            liquidity_lock=liquidity_lock,
        )
        entries = store_report(store, mint, report)
        return CheckOutcome(
            mint=mint, status="completed", exit_code=0,
            resolution=resolution, selected_pool=selected, errors=errors,
            evidence_entries=evidence_entries,
            report=report, report_entries=entries,
        )

    created = _parse_iso(selected.pool_created_at)
    horizon = created + timedelta(hours=24)
    from_iso = created.strftime("%Y-%m-%dT%H:%M")
    to_iso = horizon.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    _say(f"Market summary for [{from_iso}, {to_iso})")
    market_pages = budget.core_scaled(
        "market summary", 200, _UNIT_MARKET_PAGE_S)
    market = summarize_pool_market(
        coingecko, pool_address=selected.address, token_mint=mint,
        from_iso=from_iso, to_iso=to_iso, dex=selected.dex,
        checkpoint_dir=market_checkpoint_dir,
        geckoterminal=geckoterminal,
        # Both caps: max_new_pages binds on the checkpoint-resume
        # path, max_pages on the no-checkpoint (CLI) path —
        # scaling only one left the other unbounded.
        max_pages=market_pages,
        max_new_pages=market_pages,
    )
    budget.confirm(
        "market summary",
        {"status": "complete"}
        if market.volume_complete and not market.error else None,
        skipped=not market.volume_complete,
    )
    if market.error:
        _say(f"market summary incomplete: {market.error}")
        errors.append(market.error)
    else:
        _say(f"{market.trade_count} trades, volume ${market.volume_usd} "
             f"({'complete' if market.volume_complete else 'PARTIAL'})")

    _say(f"Route C measurement at T = {to_iso}")
    observations: list[LiquidityObservation] = []
    try:
        result = measure_boundary_liquidity(
            pool_address=selected.address,
            token_mint=mint,
            creation_iso=selected.pool_created_at,
            horizon_iso=to_iso,
            coingecko=coingecko,
            rpc=rpc,
        )
    except Exception as exc:  # MissingDataError / VaultIdentificationError / RPC
        _say("MEASUREMENT FAILED")
        logger.warning(
            "Route C measurement failed for pool %s: %s",
            selected.address, exc,
        )
        observations.append(LiquidityObservation(
            pool=selected.address, token_mint=mint, horizon_iso=to_iso,
            error=LIQUIDITY_MEASUREMENT_FAILED,
        ))
        errors.append(LIQUIDITY_MEASUREMENT_FAILED)
    else:
        _say(f"boundary tx {result.boundary_tx_hash}; "
             f"boundary liquidity ${result.boundary_liquidity_usd}; "
             f"side gap {result.side_gap_pct}%")
        if result.boundary_trade is not None:
            try:
                evidence_entries.append(save_boundary_trade(
                    store, result.boundary_trade,
                    note=f"boundary trade for pool {selected.address}"))
            except FileExistsError:
                pass
        program = None
        instructions = (
            result.vault_evidence.pool_instructions
            if result.vault_evidence else []
        )
        for program_id in instructions:
            program = _PROGRAM_NAMES.get(program_id)
            if program:
                break
        boundary_unix = _to_unix(result.boundary_block_timestamp)
        horizon_unix = int(horizon.timestamp())
        walk = None
        if boundary_unix is not None:
            walk_pages, walk_fetches = budget.walk_caps()
            if walk_pages == 0:
                # Tail reserve: no time for the intervening walk
                # without endangering current liquidity, the exit
                # simulation and the report. The measurement
                # stays partial (never EXACT) and the skip is
                # disclosed.
                errors.append(
                    "Route C intervening vault walk skipped by "
                    "the investigation time budget; the boundary "
                    "measurement is partial and cannot be "
                    "classified EXACT"
                )
                _say("intervening vault walk skipped (time budget)")
            else:
                _say("finding a post-T anchor for the intervening walk ...")
                anchor = _find_post_t_anchor(
                    coingecko, pool=selected.address, horizon=horizon)
                _say(f"walking vaults over (boundary, T] "
                     f"(anchor: {anchor[:12] if anchor else 'none'}) ...")
                walk = walk_pool_vaults(
                    rpc, pool=selected.address, token_mint=mint,
                    sol_vault=result.sol_vault.address,
                    token_vault=result.token_vault.address,
                    boundary_signature=result.boundary_tx_hash,
                    boundary_block_time_unix=boundary_unix,
                    horizon_unix=horizon_unix,
                    program=program,
                    before_signature=anchor,
                    store=store,
                    max_pages_per_vault=walk_pages,
                    max_tx_fetches=walk_fetches,
                )
                _say(f"walk: {walk.rows_seen} rows, "
                     f"{walk.in_window_signatures} in-window, "
                     f"{walk.lp_event_count} LP events, "
                     f"{walk.unknown_count} unknown, "
                     f"complete={walk.walk_complete}")
                evidence_entries.extend(walk.evidence_entries)
        measurement = result.to_dict()
        if walk is not None:
            measurement.update({
                "intervening_check_performed": True,
                "intervening_check_partial": walk.intervening_check_partial,
                "walk_complete": walk.walk_complete,
                "walk_truncated": not walk.walk_complete,
                "walk_error": "; ".join(walk.walk_reasons) or None,
                "deposit_detection_verified": walk.deposit_detection_verified,
                "deposit_detection_program": walk.deposit_detection_program,
                "deposit_detection_evidence": walk.deposit_detection_evidence,
                "intervening_lp_events": walk.lp_event_count,
                "intervening_events": [
                    {"kind": e["kind"]} for e in walk.events
                ],
                "intervening_unexplained": walk.unknown_count,
                "boundary_verified_onchain_last": (
                    walk.boundary_verified_onchain_last
                ),
                "pool_program": program,
                "quote_asset": "SOL",
            })
        else:
            measurement.update({
                "intervening_check_performed": False,
                "boundary_verified_onchain_last": None,
                "pool_program": program,
                "quote_asset": "SOL",
            })
        classified = attach_classification(measurement)
        # The Route C limitation note ("that check has not been done")
        # describes the bare measurement. Once the classifier has
        # judged this measurement EXACT, the intervening evidence was
        # sufficient — including via the empty-window exemption (no
        # in-window vault transaction at all, so no deposit
        # classification was needed) — and the observation must say
        # so. The classifier is the authority here, not a re-stated
        # conjunction: re-implementing its gate would drift from
        # rules v2026-12-03.3.
        limitation = result.limitation
        if (walk is not None
                and classified.get("classification") == "EXACT"):
            limitation = (
                "Boundary-trade balance: liquidity seconds before T. "
                "The intervening vault walk over (boundary, T] is "
                "complete: "
                f"{walk.rows_seen} rows examined, "
                f"{walk.lp_event_count} LP events, "
                f"{walk.unknown_count} unknown events — no "
                "vault-affecting event was found between the boundary "
                "trade and T."
            )
        observations.append(LiquidityObservation(
            pool=selected.address,
            token_mint=mint,
            horizon_iso=to_iso,
            boundary_tx_hash=result.boundary_tx_hash,
            boundary_liquidity_usd=str(result.boundary_liquidity_usd),
            side_gap_pct=str(result.side_gap_pct),
            data_quality=result.data_quality,
            classification=classified.get("classification"),
            classification_reasons=list(
                classified.get("classification_reasons") or []),
            classification_version=classified.get("classification_version"),
            limitation=limitation,
            walk_complete=walk.walk_complete if walk else None,
            deposit_detection_verified=(
                walk.deposit_detection_verified if walk else None),
            boundary_verified_onchain_last=(
                walk.boundary_verified_onchain_last if walk else None),
            lp_event_count=walk.lp_event_count if walk else None,
            unknown_event_count=walk.unknown_count if walk else None,
            # Vault-walk row count (validator-584-fact): the walk ran
            # here, so its row count is known; None when no walk ran.
            walk_rows_examined=walk.rows_seen if walk else None,
            # On-chain locators (BEI-2026-12-04-01): carried into
            # the report JSON so the UI/AI can show and link them
            # instead of digging them out of the raw-tx file.
            boundary_slot=result.slot,
            boundary_block_time=result.block_time,
            sol_vault=result.sol_vault.address,
            token_vault=result.token_vault.address,
            evidence_refs=[
                f"boundary tx {result.boundary_tx_hash}",
                f"pool {selected.address}",
                *(f"evidence {e['filename']} sha256 {e['sha256']}"
                  for e in evidence_entries),
            ],
            # Route 2 narrow: the CURRENT vault balances for this
            # same pool, read now and priced with the pool's
            # current prices. Runs only on a successful
            # measurement — a failed measurement identifies no
            # vaults, so there is nothing to read.
            current_liquidity=_collect_current_liquidity(
                rpc, pool=selected.address,
                sol_vault=result.sol_vault,
                token_vault=result.token_vault,
                token_price_usd=market.current_price_usd,
                sol_price_usd=market.current_quote_price_usd,
                token_symbol=resolution.symbol,
            ),
        ))
        _say(f"classification: {classified.get('classification')} "
             f"(rules {classified.get('classification_version')})")

    # Insight 04: the exit simulation for the measured pool.
    # Runs after the Route C measurement, whatever its outcome —
    # the simulation needs the measured pool, the CoinGecko spot
    # and SOL prices, and the token decimals, not the
    # classification. Decimals come from the on-chain mint facts
    # first, falling back to the current-liquidity vault read
    # (whose decimals come from the vault accounts themselves);
    # when neither establishes them the simulation is UNKNOWN.
    _decimals = None
    if isinstance(solana_mint, dict):
        _raw_decimals = solana_mint.get("decimals")
        if isinstance(_raw_decimals, int) and not isinstance(
                _raw_decimals, bool):
            _decimals = _raw_decimals
    if _decimals is None and observations:
        _current = observations[0].current_liquidity
        if isinstance(_current, dict):
            _raw_decimals = _current.get("token_decimals")
            if isinstance(_raw_decimals, int) and not isinstance(
                    _raw_decimals, bool):
                _decimals = _raw_decimals
    if (jupiter is not None
            and budget.elapsed_s() >= INVESTIGATION_HARD_BUDGET_S - 30.0):
        errors.append(
            "exit simulation skipped by the investigation time "
            "budget; coverage for this stage is partial"
        )
    executability = _collect_executability(
        jupiter
        if budget.elapsed_s() < INVESTIGATION_HARD_BUDGET_S - 30.0
        else None,
        mint=mint, pool=selected.address,
        spot_price_usd=market.current_price_usd,
        sol_price_usd=market.current_quote_price_usd,
        decimals=_decimals,
        store=store, evidence_entries=evidence_entries,
    )
    if executability is not None:
        _say(f"exit simulation: {executability.get('status')} "
             f"({len(executability.get('tiers') or [])} tier(s) quoted)")

    _say("Writing report")
    report = build_report(
        resolution=resolution,
        market_summaries=[market],
        observations=observations,
        evidence_entries=evidence_entries,
        errors=errors,
        identity_evidence_refs=identity_evidence_refs,
        solana_mint=solana_mint,
        largest_accounts=largest_accounts,
        geckoterminal_pools=geckoterminal_pools,
        creator=creator,
        holder_census=holder_census,
        owner_scan=owner_scan,
        transfer_trace=transfer_trace,
        token_extensions=token_extensions,
        top_trader_flow=top_trader_flow,
        dev_holding=dev_holding,
        wash_tape=wash_tape,
        executability=executability,
        spot_observed_at_utc=_spot_observed_at_from_request_log(
            coingecko, selected.address,
            not_after=min(
                (t.get("quoted_at_utc") for t in
                 ((executability or {}).get("tiers") or [])
                 if t.get("quoted_at_utc")),
                default=None,
            ),
        ),
        pool_creations=pool_creations,
        originality=originality,
        candidate_discovery=candidate_discovery,
        liquidity_lock=liquidity_lock,
    )
    entries = store_report(store, mint, report)
    return CheckOutcome(
        mint=mint, status="completed", exit_code=0,
        resolution=resolution, selected_pool=selected,
        market_summaries=[market], observations=observations,
        evidence_entries=evidence_entries, errors=errors,
        report=report, report_entries=entries,
    )
