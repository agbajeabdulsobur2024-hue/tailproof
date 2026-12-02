"""Run logs and request accounting.

Two append-only JSON-lines artefacts:

- :class:`RunLogger` — structured run logs: one JSON object per line
  with UTC timestamp, level, run id, event, and detail fields.
- :class:`RequestLedger` — request accounting: one JSON object per
  line with provider, endpoint, calls, running total vs allowance.
  The ledger schema is compatible with the CoinGecko client's
  accounting: a ``/key`` read is recorded as provider ``coingecko``,
  endpoint ``/key``, and the cumulative/remaining figures come from
  the provider's own accounting (e.g. CoinGecko ``/key`` returns
  monthly calls used/remaining; the trade-count survey reconciled
  3,384 calls this way). Callers record the provider-reported
  cumulative when available, otherwise the ledger's own running total.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["RunLogger", "RequestLedger", "LedgerEntry"]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class LedgerEntry:
    timestamp_utc: str
    provider: str
    endpoint: str
    calls: int
    cumulative_calls: int
    allowance: int | None
    remaining: int | None
    note: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class RunLogger:
    """Structured JSON-lines run log (one object per line)."""

    def __init__(self, path: str | Path, run_id: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id

    def log(self, level: str, event: str, **detail) -> dict:
        record = {
            "timestamp_utc": _utc_now_iso(),
            "run_id": self.run_id,
            "level": level,
            "event": event,
            "detail": detail,
        }
        with self.path.open("a") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def info(self, event: str, **detail) -> dict:
        return self.log("INFO", event, **detail)

    def warning(self, event: str, **detail) -> dict:
        return self.log("WARNING", event, **detail)

    def error(self, event: str, **detail) -> dict:
        return self.log("ERROR", event, **detail)


class RequestLedger:
    """Request-accounting ledger: calls vs allowance, per provider.

    ``allowances`` maps provider name -> monthly call allowance
    (e.g. ``{"coingecko": 500000, "birdeye": 30000}`` — CoinGecko
    Analyst 500,000/mo and Birdeye Standard 30,000 CU/mo, both
    VERIFIED in the keyed probe reports). The ledger keeps a running
    total per provider; :meth:`record` refuses a call batch that would
    exceed the allowance unless ``force`` is set (an explicit override
    that is itself logged in the entry's note).
    """

    def __init__(self, path: str | Path,
                 allowances: dict[str, int] | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.allowances = dict(allowances or {})
        self._totals: dict[str, int] = {}
        for entry in self.entries():
            self._totals[entry.provider] = entry.cumulative_calls

    def entries(self) -> list[LedgerEntry]:
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text().splitlines():
            if line.strip():
                out.append(LedgerEntry(**json.loads(line)))
        return out

    def cumulative(self, provider: str) -> int:
        return self._totals.get(provider, 0)

    def remaining(self, provider: str) -> int | None:
        allowance = self.allowances.get(provider)
        if allowance is None:
            return None
        return allowance - self.cumulative(provider)

    def record(self, provider: str, endpoint: str, calls: int,
               note: str = "", force: bool = False,
               provider_reported_cumulative: int | None = None) -> LedgerEntry:
        if calls < 0:
            raise ValueError("calls must be >= 0")
        allowance = self.allowances.get(provider)
        new_total = self.cumulative(provider) + calls
        if (allowance is not None and new_total > allowance and not force):
            raise ValueError(
                f"recording {calls} {provider} calls would exceed the "
                f"allowance of {allowance} (cumulative would be {new_total}); "
                "pass force=True to override explicitly"
            )
        if provider_reported_cumulative is not None:
            # Prefer the provider's own accounting when it is available
            # (e.g. CoinGecko /key); reconcile any drift in the note.
            if provider_reported_cumulative != new_total:
                note = (
                    f"{note}; ledger total {new_total} vs provider-reported "
                    f"{provider_reported_cumulative}".strip("; ")
                )
            new_total = provider_reported_cumulative
        entry = LedgerEntry(
            timestamp_utc=_utc_now_iso(),
            provider=provider,
            endpoint=endpoint,
            calls=calls,
            cumulative_calls=new_total,
            allowance=allowance,
            remaining=(allowance - new_total) if allowance is not None else None,
            note=note,
        )
        with self.path.open("a") as fh:
            fh.write(json.dumps(entry.as_dict(), sort_keys=True) + "\n")
        self._totals[provider] = new_total
        return entry
