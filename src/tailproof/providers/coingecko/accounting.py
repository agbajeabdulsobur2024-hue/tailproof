"""Request accounting for the CoinGecko client.

Every HTTP attempt (including retries) is counted. Totals persist to a
JSON state file so usage survives process restarts and can be reported
against the 500,000 calls/month allowance. The file holds counts only —
never keys, never response bodies.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

MONTHLY_ALLOWANCE = 500_000
RATE_LIMIT_PER_MINUTE = 500


class RequestAccounting:
    """Thread-safe counter with optional JSON persistence."""

    def __init__(self, state_path: str | Path | None = None):
        self.state_path = Path(state_path) if state_path else None
        self._lock = threading.Lock()
        self.total_calls = 0
        self.calls_by_endpoint: dict[str, int] = {}
        self.calls_by_status: dict[str, int] = {}
        if self.state_path and self.state_path.exists():
            self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.state_path.read_text())
        except (json.JSONDecodeError, OSError):
            return  # corrupt/missing state: start from zero, do not crash
        self.total_calls = int(data.get("total_calls", 0))
        self.calls_by_endpoint = dict(data.get("calls_by_endpoint", {}))
        self.calls_by_status = dict(data.get("calls_by_status", {}))

    def record(self, endpoint: str, status: int | None) -> int:
        """Record one HTTP attempt; return the new total."""
        with self._lock:
            self.total_calls += 1
            self.calls_by_endpoint[endpoint] = (
                self.calls_by_endpoint.get(endpoint, 0) + 1
            )
            key = str(status) if status is not None else "no_response"
            self.calls_by_status[key] = self.calls_by_status.get(key, 0) + 1
            total = self.total_calls
        self._save()
        return total

    def _save(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.summary(), indent=2))
        tmp.replace(self.state_path)

    def summary(self) -> dict:
        """Snapshot: totals plus usage vs the monthly allowance."""
        return {
            "total_calls": self.total_calls,
            "monthly_allowance": MONTHLY_ALLOWANCE,
            "remaining_allowance": max(0, MONTHLY_ALLOWANCE - self.total_calls),
            "usage_pct": round(100 * self.total_calls / MONTHLY_ALLOWANCE, 4),
            "calls_by_endpoint": dict(self.calls_by_endpoint),
            "calls_by_status": dict(self.calls_by_status),
        }
