"""Intervening-activity walk driver for Route C measurements.

Walks ``getSignaturesForAddress`` over both pool vaults for the
window (boundary, T], fetches each in-window transaction and
classifies it with :mod:`tailproof.liquidity.events` (discriminator-
first, so LP deposits/withdrawals hidden inside mixed transactions
are still found).

This is the work that can earn EXACT back under classification
rules v2026-12-03.3: EXACT requires ``deposit_detection_verified``
(or the empty-window exemption — no in-window vault transaction
at all) plus proven walk completeness (page exhaustion). The walk
fails loud: an incomplete walk (page cap, RPC error, a transaction
that cannot be fetched, a row without ``blockTime``) records
``walk_complete=False`` and ``intervening_check_partial=True``,
which the classifier downgrades to APPROXIMATE — an incomplete
walk never silently produces EXACT.

Walk-level retries: the RPC client already retries transport
failures per call; each signature page is additionally retried
here (up to 3 attempts) so one dropped page does not abort the
whole walk. Signature pages are saved write-once via
:class:`EvidenceStore` when a store is supplied.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field

from ..experiments.evidence import EvidenceStore
from ..providers.solana_rpc.client import (
    SolanaRpcClient,
    SolanaRpcError,
    TransactionNotFoundError,
)
from .events import (
    check_walk,
    classify_vault_event,
    deposit_detection_verified_for,
    order_vault_signatures,
)

__all__ = ["WalkResult", "walk_pool_vaults"]

logger = logging.getLogger(__name__)

DEFAULT_PAGE_LIMIT = 1000  # getSignaturesForAddress maximum
DEFAULT_MAX_PAGES = 100  # fail-loud cap: a hotter window is incomplete, not sampled
PAGE_ATTEMPTS = 3


@dataclass
class WalkResult:
    """Outcome of walking both vaults over (boundary, T]."""

    pool: str
    token_mint: str
    program: str | None
    boundary_signature: str
    horizon_unix: int
    rows_seen: int = 0
    in_window_signatures: int = 0
    pages_fetched: int = 0
    events: list[dict] = field(default_factory=list)
    lp_event_count: int = 0
    unknown_count: int = 0
    intervening_check_performed: bool = True
    intervening_check_partial: bool = False
    walk_complete: bool = False
    walk_reasons: list[str] = field(default_factory=list)
    boundary_verified_onchain_last: bool | None = None
    deposit_detection_verified: bool = False
    deposit_detection_program: str | None = None
    deposit_detection_evidence: str | None = None
    evidence_entries: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "pool": self.pool,
            "token_mint": self.token_mint,
            "program": self.program,
            "boundary_signature": self.boundary_signature,
            "horizon_unix": self.horizon_unix,
            "rows_seen": self.rows_seen,
            "in_window_signatures": self.in_window_signatures,
            "pages_fetched": self.pages_fetched,
            "events": self.events,
            "lp_event_count": self.lp_event_count,
            "unknown_count": self.unknown_count,
            "intervening_check_performed": self.intervening_check_performed,
            "intervening_check_partial": self.intervening_check_partial,
            "walk_complete": self.walk_complete,
            "walk_reasons": list(self.walk_reasons),
            "boundary_verified_onchain_last": self.boundary_verified_onchain_last,
            "deposit_detection_verified": self.deposit_detection_verified,
            "deposit_detection_program": self.deposit_detection_program,
            "deposit_detection_evidence": self.deposit_detection_evidence,
            "evidence_entries": self.evidence_entries,
        }


def _fetch_page(rpc: SolanaRpcClient, vault: str, params: dict) -> list:
    """One getSignaturesForAddress page, retried at walk level."""
    last_error: Exception | None = None
    for attempt in range(PAGE_ATTEMPTS):
        try:
            rows = rpc.call("getSignaturesForAddress", [vault, params])
        except SolanaRpcError as exc:
            last_error = exc
            if attempt < PAGE_ATTEMPTS - 1:
                time.sleep(1.0 * (2 ** attempt))
                continue
            raise
        if not isinstance(rows, list):
            raise SolanaRpcError(
                f"getSignaturesForAddress for {vault[:8]} returned non-list"
            )
        return rows
    raise last_error or SolanaRpcError("page fetch failed without an error")


def _walk_one_vault(
    rpc: SolanaRpcClient,
    *,
    vault: str,
    pool: str,
    boundary_signature: str,
    before_signature: str | None = None,
    store: EvidenceStore | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> tuple[list[dict], list[int], bool, str | None, list[dict]]:
    """Page one vault newest-first until exhaustion (or the cap).

    Returns (rows, page_sizes, extra_page_empty, walk_error,
    evidence_entries). ``until`` is EXCLUSIVE (verified): the
    boundary signature never appears in its own walk, so
    completeness is proven by page exhaustion, never by seeing
    the boundary. ``before_signature`` (when given) is a vault
    signature just after T: paging starts there instead of at the
    newest signature, so the walk covers (boundary, T] without
    paging through the vault's whole later history.
    """
    rows: list[dict] = []
    page_sizes: list[int] = []
    entries: list[dict] = []
    before: str | None = before_signature
    extra_page_empty = False
    walk_error: str | None = None
    page_no = 0
    probing = False  # True when the page being fetched is the extra-page probe
    while True:
        page_no += 1
        if page_no > max_pages:
            walk_error = (
                f"walk stopped at the {max_pages}-page cap for "
                f"vault {vault[:8]}; the un-walked remainder may hide a "
                "deposit"
            )
            break
        params: dict = {"limit": DEFAULT_PAGE_LIMIT, "until": boundary_signature}
        if before is not None:
            params["before"] = before
        try:
            page = _fetch_page(rpc, vault, params)
        except SolanaRpcError as exc:
            walk_error = f"page {page_no} fetch failed after retries: {exc}"
            break
        page_sizes.append(len(page))
        if store is not None:
            try:
                entry = store.store(
                    json.dumps(page, indent=2).encode(),
                    label=f"walk-page-{pool[:8]}-{vault[:8]}-p{page_no}",
                    suffix=".json",
                    note=f"getSignaturesForAddress page {page_no} for vault {vault}",
                )
                entries.append(entry.as_dict())
            except FileExistsError:
                # Same-second label collision: the page content is
                # already stored under this label; record nothing
                # twice and keep walking.
                pass
        rows.extend(page)
        if len(page) < DEFAULT_PAGE_LIMIT:
            if probing or not page:
                # The probe returned empty (or this was the probe
                # itself): pagination is exhausted.
                extra_page_empty = not page
                break
            # Short non-empty page: fetch one extra page to prove
            # exhaustion; its rows are processed as a normal page.
            probing = True
            before = str(page[-1].get("signature"))
            continue
        before = str(page[-1].get("signature"))
    return rows, page_sizes, extra_page_empty, walk_error, entries


def walk_pool_vaults(
    rpc: SolanaRpcClient,
    *,
    pool: str,
    token_mint: str,
    sol_vault: str,
    token_vault: str,
    boundary_signature: str,
    boundary_block_time_unix: int,
    horizon_unix: int,
    program: str | None = None,
    before_signature: str | None = None,
    store: EvidenceStore | None = None,
    max_pages_per_vault: int = DEFAULT_MAX_PAGES,
    max_tx_fetches: int | None = None,
) -> WalkResult:
    """Walk both vaults over (boundary, T] and classify every in-window tx.

    ``program`` is ``"pumpswap"`` / ``"raydium_amm_v4"`` when
    established (from the swap instruction); deposit detection is
    verified for that program only on the basis of the attestation
    in :mod:`tailproof.liquidity.events`. Any other program has no
    attestation and ``deposit_detection_verified`` stays False.
    ``before_signature`` is a vault signature just after T (an
    anchor): without it the walk pages from the vault's newest
    signature, which for an old pool means paging through its
    whole later history before reaching T.
    """
    result = WalkResult(
        pool=pool,
        token_mint=token_mint,
        program=program,
        boundary_signature=boundary_signature,
        horizon_unix=horizon_unix,
    )
    attestation = (
        deposit_detection_verified_for(program) if program else None
    )
    if attestation is not None:
        result.deposit_detection_verified = True
        result.deposit_detection_program = program
        result.deposit_detection_evidence = str(
            attestation.get("evidence") or ""
        ) or None

    all_rows: list[dict] = []
    reasons: list[str] = []
    # Duplicate vault addresses would double-walk the same vault.
    for vault in dict.fromkeys((sol_vault, token_vault)):
        rows, page_sizes, extra_empty, walk_error, entries = _walk_one_vault(
            rpc, vault=vault, pool=pool,
            boundary_signature=boundary_signature,
            before_signature=before_signature, store=store,
            max_pages=max_pages_per_vault,
        )
        result.pages_fetched += len(page_sizes)
        result.evidence_entries.extend(entries)
        if walk_error:
            reasons.append(f"vault {vault[:8]}: {walk_error}")
        check = check_walk(
            rows, page_sizes=page_sizes, page_limit=DEFAULT_PAGE_LIMIT,
            extra_page_empty=extra_empty, walk_error=walk_error,
        )
        if not check.complete:
            reasons.extend(f"vault {vault[:8]}: {r}" for r in check.reasons)
        all_rows.extend(rows)

    ordered = order_vault_signatures(all_rows)
    result.rows_seen = len(all_rows)
    in_window: dict[str, dict] = {}
    for row in ordered.ordered:
        block_time = row.get("blockTime")
        if not isinstance(block_time, int):
            # order_vault_signatures already flagged it; it cannot
            # be placed in the window, so the walk is incomplete.
            continue
        # Lower bound is INCLUSIVE (block_time >= boundary time),
        # not strict: every row this walk returns is already proven
        # newer than the boundary by signature order (`until` is
        # exclusive and getSignaturesForAddress orders by slot /
        # transactionIndex), so a row sharing the boundary's second
        # is a genuine successor, never the boundary itself. The
        # old strict `>` filter hid such a successor: the walk
        # reported boundary_verified_onchain_last=True while a
        # later same-second vault transaction (e.g. an LP event)
        # was never examined, and the classifier could then earn
        # EXACT on an unchecked window. blockTime only bounds the
        # top of the window (<= horizon).
        if boundary_block_time_unix <= block_time <= horizon_unix:
            sig = str(row.get("signature", ""))
            if sig:
                in_window.setdefault(sig, row)
    result.in_window_signatures = len(in_window)
    result.boundary_verified_onchain_last = len(in_window) == 0

    fetch_errors: list[str] = []
    signatures_to_fetch = list(in_window)
    if (max_tx_fetches is not None
            and len(signatures_to_fetch) > max_tx_fetches):
        # Time-budget cap: unfetched in-window signatures make
        # the walk incomplete (partial, never EXACT).
        reasons.append(
            f"transaction fetch cap {max_tx_fetches} reached: "
            f"{len(signatures_to_fetch) - max_tx_fetches} "
            "in-window signature(s) were not fetched"
        )
        signatures_to_fetch = signatures_to_fetch[:max_tx_fetches]
    for signature in signatures_to_fetch:
        try:
            tx = rpc.get_transaction(signature)
        except (SolanaRpcError, TransactionNotFoundError) as exc:
            fetch_errors.append(f"{signature[:12]}: {exc}")
            continue
        event = classify_vault_event(
            tx, pool, token_mint, sol_vault, token_vault
        )
        result.events.append(event.to_dict())
        if event.has_lp_event:
            result.lp_event_count += 1
        if event.kind == "unknown":
            result.unknown_count += 1
    if fetch_errors:
        reasons.extend(
            f"transaction fetch failed (walk incomplete): {e}"
            for e in fetch_errors
        )

    result.walk_reasons = reasons
    result.walk_complete = not reasons
    # An incomplete walk is not exhaustive: the classifier must see
    # it as partial (APPROXIMATE, never EXACT).
    result.intervening_check_partial = not result.walk_complete
    logger.info(
        "walk pool=%s rows=%d in_window=%d lp_events=%d unknown=%d complete=%s",
        pool[:8], result.rows_seen, result.in_window_signatures,
        result.lp_event_count, result.unknown_count, result.walk_complete,
    )
    return result
