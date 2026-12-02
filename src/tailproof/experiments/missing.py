"""Explicit missing-data taxonomy.

Missing data is never zero, never imputed, and never silently dropped.
Every missing value is recorded per pool and per window with one of
these reasons, and the handling rule for that reason decides what
happens downstream (manifest §3: a pool whose V or L is missing at T
has its signal recorded as missing and is excluded from the
flagged/unflagged comparison, with the exclusion count reported).

Reasons (the six required by the task, plus two observed in practice):

- NOT_COLLECTED — the field was never requested (e.g. no probe ran).
- EMPTY_RESPONSE — the provider positively returned no data (an empty
  page/list). This is the only reason that can ever support a
  zero-trade outcome, and only when the provider's contract says an
  empty response means "no trades" (CoinGecko ``trades/range``).
- CENSORED_AT_CAP — collection stopped at a page/row cap (e.g. the
  trade-count survey's 250-page cap: "25,000+ trades"). The value is a
  lower bound, never a point estimate.
- UNINDEXED — the source does not index this pool/window (e.g. a pool
  absent from a provider's tables).
- FAILED_TRANSACTION — the on-chain record itself failed (e.g. a
  ``create_pool`` instruction with success=false in the Bitquery
  sample: 8 of 1,333 rows). There is no pool to measure.
- AMBIGUOUS_ZERO — a zero that cannot be told apart from missing
  (e.g. a USD post-amount of 0 on an unpriced side in the Bitquery
  sample: 97.8% of rows have at least one side at 0). Treating it as
  zero would fabricate a reserve.
- PROVIDER_GATED — the endpoint exists but the plan does not include
  it (VERIFIED: Birdeye liquidity/trade endpoints return 401 on the
  free tier; CoinGecko ``liquidity_events`` 401 on free tier).
- COVERAGE_GAP — the source's coverage window does not include the
  requested time (e.g. Bitquery sample covers 1 Oct 2026 only;
  Alchemy archive starts Jul 2025).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum

__all__ = [
    "MissingReason",
    "MissingRecord",
    "MissingRegistry",
    "MissingDataError",
    "HANDLING_RULES",
    "missing_value",
]


class MissingReason(str, Enum):
    NOT_COLLECTED = "NOT_COLLECTED"
    EMPTY_RESPONSE = "EMPTY_RESPONSE"
    CENSORED_AT_CAP = "CENSORED_AT_CAP"
    UNINDEXED = "UNINDEXED"
    FAILED_TRANSACTION = "FAILED_TRANSACTION"
    AMBIGUOUS_ZERO = "AMBIGUOUS_ZERO"
    PROVIDER_GATED = "PROVIDER_GATED"
    COVERAGE_GAP = "COVERAGE_GAP"


# Handling rule per reason. "exclude" means the pool/window is excluded
# from the flagged/unflagged comparison and counted in the exclusion
# report (manifest §3/§5). No reason ever maps to "treat as zero".
HANDLING_RULES: dict[MissingReason, dict] = {
    MissingReason.NOT_COLLECTED: {
        "action": "exclude",
        "note": "Field was never requested; collect it or keep excluded.",
    },
    MissingReason.EMPTY_RESPONSE: {
        "action": "exclude",
        "note": (
            "Provider positively returned no data. For trade lists this "
            "may support a zero-trade outcome ONLY when the provider "
            "contract says empty means 'no trades'; for a value field "
            "(volume, liquidity) it is still missing, never zero."
        ),
    },
    MissingReason.CENSORED_AT_CAP: {
        "action": "exclude_from_point_estimate",
        "note": (
            "Value is a lower bound only (e.g. 25,000+ trades). Usable "
            "for 'at least N' statements, never as a point estimate."
        ),
    },
    MissingReason.UNINDEXED: {
        "action": "exclude",
        "note": "Source does not index this pool/window; try another source.",
    },
    MissingReason.FAILED_TRANSACTION: {
        "action": "exclude",
        "note": "On-chain record failed; there is no pool state to measure.",
    },
    MissingReason.AMBIGUOUS_ZERO: {
        "action": "exclude_and_flag_for_review",
        "note": (
            "Zero is indistinguishable from missing (e.g. unpriced side "
            "in a USD field). Never treated as zero; flagged for review."
        ),
    },
    MissingReason.PROVIDER_GATED: {
        "action": "exclude",
        "note": (
            "Endpoint gated by plan (401). Do not retry as if it were a "
            "transient error; record the gate and the plan that owns it."
        ),
    },
    MissingReason.COVERAGE_GAP: {
        "action": "exclude",
        "note": "Requested time is outside the source's coverage window.",
    },
}


class MissingDataError(ValueError):
    """Raised when code tries to use a missing value as a real value."""


def missing_value(reason: MissingReason) -> None:
    """The only correct numeric stand-in for a missing value: None.

    Callers that need a number must handle the None explicitly; this
    function exists so the "missing is never zero" rule has one place
    to point at. ``reason`` is required so the call site names why.
    """
    if not isinstance(reason, MissingReason):
        raise MissingDataError(f"not a MissingReason: {reason!r}")
    return None


@dataclass(frozen=True)
class MissingRecord:
    """One missing value, recorded per pool and per window."""

    pool_address: str
    field: str  # e.g. "volume_24h_usd", "liquidity_at_T", "trades"
    window_start: str  # ISO 8601 UTC
    window_end: str  # ISO 8601 UTC
    reason: MissingReason
    detail: str = ""
    recorded_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    )

    def handling(self) -> dict:
        return HANDLING_RULES[self.reason]

    def as_dict(self) -> dict:
        data = asdict(self)
        data["reason"] = self.reason.value
        data["handling"] = self.handling()
        return data


class MissingRegistry:
    """Collects MissingRecords for a run; serialises to JSON lines."""

    def __init__(self) -> None:
        self._records: list[MissingRecord] = []

    def record(self, record: MissingRecord) -> MissingRecord:
        if not isinstance(record.reason, MissingReason):
            raise MissingDataError(f"not a MissingReason: {record.reason!r}")
        self._records.append(record)
        return record

    def record_missing(self, pool_address: str, field: str, window_start: str,
                       window_end: str, reason: MissingReason,
                       detail: str = "") -> MissingRecord:
        return self.record(MissingRecord(
            pool_address=pool_address, field=field,
            window_start=window_start, window_end=window_end,
            reason=reason, detail=detail,
        ))

    def __len__(self) -> int:
        return len(self._records)

    def summary(self) -> dict:
        """Counts per reason, plus the total exclusion count."""
        counts: dict[str, int] = {r.value: 0 for r in MissingReason}
        for rec in self._records:
            counts[rec.reason.value] += 1
        return {
            "total_missing": len(self._records),
            "by_reason": {k: v for k, v in counts.items() if v},
            "excluded_pools": len({r.pool_address for r in self._records}),
        }

    def to_jsonl(self) -> str:
        return "\n".join(
            json.dumps(r.as_dict(), sort_keys=True) for r in self._records
        ) + ("\n" if self._records else "")

    @classmethod
    def from_jsonl(cls, text: str) -> "MissingRegistry":
        registry = cls()
        for line in text.splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            data.pop("handling", None)
            data["reason"] = MissingReason(data["reason"])
            registry.record(MissingRecord(**data))
        return registry
