"""Per-request accounting for the CoinGecko client (WS7 GAP 52).

Every CoinGecko request — live or fixture-driven — produces exactly
one accounting record. The aggregate counters (``total_calls``,
``calls_by_endpoint``, ``calls_by_status``) are preserved exactly
as before: they count LIVE HTTP attempts only. The per-request
ledger adds what the aggregates could not say:

- ``timestamp`` — when the attempt was made (UTC, ISO, seconds).
- ``endpoint`` — the operation: the request path with the query
  string stripped (cursors never appear in the label). Where the
  operation is address-scoped (e.g. a pool or token path) the
  address is part of the label — it is a public on-chain
  identifier, never a key. Labels hold counts only, never keys
  and never response bodies.
- ``task_id`` / ``investigation_id`` / ``mint`` — attribution
  where the caller knows it (``None`` where no task/investigation
  exists, e.g. a standalone ``/key`` usage read).
- ``outcome`` — ``success`` | ``failure`` | ``cached`` |
  ``breaker_refused``.
- ``status`` — the HTTP status, or ``None`` for a transport
  failure (timeout, network error, unparseable response).
- ``error_kind`` — ``rate_limit`` (429), ``server_error`` (5xx),
  ``client_error`` (other 4xx), ``transport_error``, ``timeout``,
  ``breaker_refused``; ``None`` on success / cached.
- ``attempt`` — the attempt number within the logical request
  (1 = first try). A retried request is recorded PER ATTEMPT:
  attempts are never merged into one record and never
  double-counted as a single request.
- ``cost_calls`` — live CoinGecko calls consumed: 1 per live
  attempt, 0 for ``cached`` and ``breaker_refused`` records. A
  cached response served without a live call is accounted as
  ``cached`` with zero live cost, explicitly labelled — never
  presented as a live call.
- ``total_calls_after`` — the aggregate live total immediately
  after this record, so the ledger reconciles against the
  aggregate (see :meth:`RequestAccounting.reconcile`).
- ``source`` — ``live`` | ``cache`` | ``breaker``.

Persistence: the aggregate JSON state file (unchanged path,
``TAILPROOF_ACCOUNTING_PATH``) plus a sibling append-only JSONL
ledger (``<stem>.requests.jsonl`` — e.g. ``accounting.json`` →
``accounting.requests.jsonl``). Each record is one JSON object per
line; the file holds counts and labels only — never keys, never
response bodies. The ledger is append-only and crash-safe (one
line per record, flushed on write); the aggregate state file is
still rewritten atomically (tmp + replace) on every record, as
before. On restart the totals, the monotonic sequence and the
recent records are reloaded from disk — the usage position is
never lost and no record is ever replayed into the totals (the
ledger is a record, the state file is authoritative for totals).

Retention: the ledger is bounded (default 10,000 records) so a
long-running process cannot grow it without limit on a
constrained host. When the bound is passed by more than the
trim slack (1,000), the oldest lines are dropped and the drop
is itself accounted (``trimmed_records`` /
``trimmed_live_calls`` in the state file) so reconciliation
stays exact: ``ledger live cost + trimmed live cost ==
total_calls``. Trimming drops old per-request detail only —
the aggregate usage position is never reduced by a trim.

Thread-safety: counters, sequence assignment and the ledger
append happen under one lock; the state-file rewrite happens
outside it, as before.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

MONTHLY_ALLOWANCE = 500_000
RATE_LIMIT_PER_MINUTE = 500

# Per-request outcome vocabulary (spec §6.2 / §17 ID 52).
OUTCOME_SUCCESS = "success"
OUTCOME_FAILURE = "failure"
OUTCOME_CACHED = "cached"
OUTCOME_BREAKER_REFUSED = "breaker_refused"
OUTCOMES = (
    OUTCOME_SUCCESS,
    OUTCOME_FAILURE,
    OUTCOME_CACHED,
    OUTCOME_BREAKER_REFUSED,
)

# Failure classification (spec §6.2: failure classification).
ERROR_RATE_LIMIT = "rate_limit"
ERROR_SERVER = "server_error"
ERROR_CLIENT = "client_error"
ERROR_TRANSPORT = "transport_error"
ERROR_TIMEOUT = "timeout"
ERROR_BREAKER_REFUSED = "breaker_refused"

# Ledger retention: keep at most this many per-request records on
# disk; trim (with slack, so the rewrite is rare) once past it.
# 10,000 records ≈ 3–4 MB of JSONL ≈ 600 investigations at the
# measured 16 calls each — far beyond any single deployment's
# working set, small enough for the VPS.
DEFAULT_MAX_LEDGER_RECORDS = 10_000
_LEDGER_TRIM_SLACK = 1_000
# In-memory tail kept for recent_requests()/requests_for(): the
# current run's records plus recent history.
_MAX_MEMORY_RECORDS = 200


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def classify_status(status: int | None) -> tuple[str, str | None]:
    """Map an HTTP status to (outcome, error_kind).

    ``None`` (no HTTP response — transport failure) is a failure
    with kind ``transport_error``; the client refines timeouts via
    :func:`classify_transport_error` when it knows more.
    """
    if status is None:
        return OUTCOME_FAILURE, ERROR_TRANSPORT
    if status == 200:
        return OUTCOME_SUCCESS, None
    if status == 429:
        return OUTCOME_FAILURE, ERROR_RATE_LIMIT
    if status >= 500:
        return OUTCOME_FAILURE, ERROR_SERVER
    return OUTCOME_FAILURE, ERROR_CLIENT


def classify_transport_error(err: BaseException) -> str:
    """Classify a transport-level exception.

    Timeouts are their own kind (a timeout is not a generic
    network failure: it says the provider did not answer in time,
    which matters for backoff and for the run's failure record).
    """
    if isinstance(err, TimeoutError):
        return ERROR_TIMEOUT
    message = str(err).lower()
    if "timeout" in message or "timed out" in message:
        return ERROR_TIMEOUT
    return ERROR_TRANSPORT


class RequestAccounting:
    """Thread-safe counter + per-request ledger, with JSON persistence."""

    def __init__(
        self,
        state_path: str | Path | None = None,
        *,
        max_ledger_records: int = DEFAULT_MAX_LEDGER_RECORDS,
    ):
        self.state_path = Path(state_path) if state_path else None
        self.ledger_path = (
            self.state_path.with_suffix(".requests.jsonl")
            if self.state_path
            else None
        )
        self.max_ledger_records = max_ledger_records
        self._lock = threading.Lock()
        self.total_calls = 0
        self.calls_by_endpoint: dict[str, int] = {}
        self.calls_by_status: dict[str, int] = {}
        # Per-request ledger state.
        self._request_seq = 0
        self.requests_total = 0
        self.requests_by_outcome: dict[str, int] = {}
        self.trimmed_records = 0
        self.trimmed_live_calls = 0
        self._records: list[dict] = []  # in-memory tail, oldest first
        self._ledger_lines = 0
        if self.state_path and self.state_path.exists():
            self._load()
        elif self.ledger_path and self.ledger_path.exists():
            # State file missing (e.g. deleted) but the ledger
            # survived: do not reuse sequence numbers. Totals still
            # start from zero (the pre-existing corrupt-state rule),
            # but the sequence floor comes from the ledger so a new
            # record can never collide with a surviving one.
            self._load_ledger_tail()

    # -- persistence ---------------------------------------------------
    def _load(self) -> None:
        try:
            data = json.loads(self.state_path.read_text())
        except (json.JSONDecodeError, OSError):
            return  # corrupt/missing state: start from zero, do not crash
        self.total_calls = int(data.get("total_calls", 0))
        self.calls_by_endpoint = dict(data.get("calls_by_endpoint", {}))
        self.calls_by_status = dict(data.get("calls_by_status", {}))
        self._request_seq = int(data.get("request_seq", 0))
        self.requests_total = int(data.get("requests_total", 0))
        self.requests_by_outcome = dict(data.get("requests_by_outcome", {}))
        self.trimmed_records = int(data.get("trimmed_records", 0))
        self.trimmed_live_calls = int(data.get("trimmed_live_calls", 0))
        self._load_ledger_tail()

    def _load_ledger_tail(self) -> None:
        """Load the ledger tail into memory; count lines; floor the seq.

        Never raises: a missing or corrupt ledger line is skipped,
        and a wholly unreadable ledger is the same as no ledger.
        """
        if self.ledger_path is None:
            return
        try:
            lines = self.ledger_path.read_text().splitlines()
        except OSError:
            return
        self._ledger_lines = len(lines)
        records: list[dict] = []
        max_seq = 0
        for line in lines:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict) or "seq" not in record:
                continue
            try:
                seq = int(record["seq"])
            except (TypeError, ValueError):
                continue
            max_seq = max(max_seq, seq)
            records.append(record)
        # The sequence never goes backwards, even when the state
        # file was lost: a new record must never reuse an id that
        # already exists in the surviving ledger.
        self._request_seq = max(self._request_seq, max_seq)
        self._records = records[-_MAX_MEMORY_RECORDS:]

    def _append_ledger(self, record: dict) -> None:
        """Append one record line to the ledger file (best-effort).

        Never raises: a failed append is logged and the in-memory
        record + aggregates still stand — the ledger must not fail
        a request. Trimming runs here when the bound is passed.
        """
        if self.ledger_path is None:
            return
        try:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger_path.open("a") as handle:
                handle.write(json.dumps(record) + "\n")
                handle.flush()
            self._ledger_lines += 1
            self._trim_ledger_if_needed()
        except OSError as exc:
            logger.warning(
                "coingecko accounting ledger append failed (%s); "
                "record %s kept in memory only",
                exc, record.get("id"),
            )

    def _trim_ledger_if_needed(self) -> None:
        """Drop the oldest ledger lines once past max + slack.

        The drop is accounted (``trimmed_records`` /
        ``trimmed_live_calls``) so :meth:`reconcile` stays exact.
        Best-effort and never raising; the state file is rewritten
        by the caller's ``_save`` afterwards.
        """
        if self.ledger_path is None:
            return
        if self._ledger_lines <= self.max_ledger_records + _LEDGER_TRIM_SLACK:
            return
        try:
            lines = self.ledger_path.read_text().splitlines()
        except OSError:
            return
        keep = lines[-self.max_ledger_records:]
        dropped = lines[: len(lines) - len(keep)]
        dropped_live = 0
        for line in dropped:
            try:
                dropped_live += int(json.loads(line).get("cost_calls", 0) or 0)
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
        try:
            tmp = self.ledger_path.with_suffix(".requests.jsonl.tmp")
            tmp.write_text("\n".join(keep) + ("\n" if keep else ""))
            tmp.replace(self.ledger_path)
        except OSError as exc:
            logger.warning("coingecko accounting ledger trim failed: %s", exc)
            return
        self.trimmed_records += len(dropped)
        self.trimmed_live_calls += dropped_live
        self._ledger_lines = len(keep)

    def _save(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.summary(), indent=2))
        tmp.replace(self.state_path)

    # -- recording -------------------------------------------------------
    def record(self, endpoint: str, status: int | None) -> int:
        """Record one HTTP attempt; return the new total.

        Legacy aggregate entry point (kept for the client and
        existing callers): delegates to :meth:`record_request`
        with attempt 1 and the caller's context unset. The
        aggregate behaviour is unchanged — a live attempt counts
        1 toward ``total_calls``.
        """
        self.record_request(endpoint, status=status, attempt=1)
        return self.total_calls

    def record_request(
        self,
        endpoint: str,
        *,
        method: str = "GET",
        status: int | None = None,
        outcome: str | None = None,
        error_kind: str | None = None,
        attempt: int = 1,
        task_id: str | None = None,
        investigation_id: str | None = None,
        mint: str | None = None,
        cost_calls: int | None = None,
        source: str = "live",
    ) -> dict:
        """Record exactly one CoinGecko request; return the record.

        Every call creates one record — a retried request creates
        one record PER ATTEMPT (pass ``attempt`` 1, 2, ...), a
        cached response creates one ``cached`` record with zero
        live cost, and a breaker refusal creates one
        ``breaker_refused`` record with zero live cost. Records
        are never merged and never double-counted.

        ``outcome`` defaults from ``status`` via
        :func:`classify_status` (``None`` status → transport
        failure). ``cost_calls`` defaults to 1 for a live attempt
        and 0 otherwise. ``source`` is ``live`` | ``cache`` |
        ``breaker``.
        """
        if outcome is None:
            outcome, derived_kind = classify_status(status)
            if error_kind is None:
                error_kind = derived_kind
        if outcome not in OUTCOMES:
            raise ValueError(f"unknown accounting outcome: {outcome!r}")
        if source not in ("live", "cache", "breaker"):
            raise ValueError(f"unknown accounting source: {source!r}")
        if cost_calls is None:
            cost_calls = 1 if source == "live" else 0
        if cost_calls < 0:
            raise ValueError("cost_calls must be >= 0")
        live = source == "live"
        with self._lock:
            self._request_seq += 1
            if live:
                self.total_calls += cost_calls
                self.calls_by_endpoint[endpoint] = (
                    self.calls_by_endpoint.get(endpoint, 0) + 1
                )
                key = str(status) if status is not None else "no_response"
                self.calls_by_status[key] = self.calls_by_status.get(key, 0) + 1
            self.requests_total += 1
            self.requests_by_outcome[outcome] = (
                self.requests_by_outcome.get(outcome, 0) + 1
            )
            record = {
                "seq": self._request_seq,
                "id": f"req-{self._request_seq}",
                "timestamp": _now_iso(),
                "endpoint": endpoint,
                "method": method,
                "task_id": task_id,
                "investigation_id": investigation_id,
                "mint": mint,
                "outcome": outcome,
                "status": status,
                "error_kind": error_kind,
                "attempt": attempt,
                "cost_calls": cost_calls,
                "total_calls_after": self.total_calls,
                "source": source,
            }
            self._records.append(record)
            if len(self._records) > _MAX_MEMORY_RECORDS:
                del self._records[: len(self._records) - _MAX_MEMORY_RECORDS]
            # Ledger append + trim under the same lock: two threads
            # must not trim the same lines twice (the drop would be
            # counted twice and reconciliation would break).
            self._append_ledger(record)
        self._save()
        return dict(record)

    # -- reads -------------------------------------------------------------
    @property
    def request_seq(self) -> int:
        """Last issued record sequence number (monotonic across restarts)."""
        with self._lock:
            return self._request_seq

    def all_records(self) -> list[dict]:
        """Copy of the in-memory records (oldest first).

        For a fresh client this is exactly that client's requests
        (a fresh client is built per investigation run, so it is
        the run's per-request ledger). Long-lived instances keep
        only the tail (see ``_MAX_MEMORY_RECORDS``); the durable
        ledger file holds the full retained history.
        """
        with self._lock:
            return [dict(r) for r in self._records]

    def recent_requests(self, limit: int = 10) -> list[dict]:
        """Newest ``limit`` records, newest first."""
        with self._lock:
            return [dict(r) for r in self._records[-limit:]][::-1]

    def requests_for(
        self,
        *,
        investigation_id: str | None = None,
        task_id: str | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        """Records attributed to one investigation and/or task.

        At least one of ``investigation_id`` / ``task_id`` must be
        given. Searches the in-memory tail only.
        """
        if investigation_id is None and task_id is None:
            raise ValueError(
                "requests_for needs investigation_id and/or task_id"
            )
        with self._lock:
            matched = [
                dict(r)
                for r in self._records
                if (investigation_id is None or r.get("investigation_id") == investigation_id)
                and (task_id is None or r.get("task_id") == task_id)
            ]
        if limit is not None:
            matched = matched[-limit:]
        return matched

    def reconcile(self) -> dict:
        """Check the ledger against the aggregate totals.

        Invariant: ``ledger live cost + trimmed live cost ==
        total_calls`` and ``ledger records + trimmed records ==
        requests_total``. ``consistent`` is False when either
        fails — e.g. after a crash between the ledger append and
        the state save, or a lost/corrupt state file. The numbers
        are reported, never smoothed over.
        """
        with self._lock:
            records = list(self._records)
            ledger_lines = self._ledger_lines
            total_calls = self.total_calls
            requests_total = self.requests_total
            trimmed_records = self.trimmed_records
            trimmed_live = self.trimmed_live_calls
        # The in-memory tail is a subset of the ledger file when
        # the ledger is longer than the tail; reconcile from the
        # file, not the tail.
        ledger_live = 0
        ledger_records = 0
        if self.ledger_path is not None and self.ledger_path.exists():
            try:
                for line in self.ledger_path.read_text().splitlines():
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(entry, dict):
                        continue
                    ledger_records += 1
                    ledger_live += int(entry.get("cost_calls", 0) or 0)
            except OSError:
                ledger_records = ledger_lines
        else:
            ledger_live = sum(
                int(r.get("cost_calls", 0) or 0) for r in records
            )
            ledger_records = len(records)
        consistent = (
            ledger_live + trimmed_live == total_calls
            and ledger_records + trimmed_records == requests_total
        )
        return {
            "consistent": consistent,
            "total_calls": total_calls,
            "ledger_records": ledger_records,
            "ledger_live_calls": ledger_live,
            "trimmed_records": trimmed_records,
            "trimmed_live_calls": trimmed_live,
            "requests_total": requests_total,
        }

    def summary(self) -> dict:
        """Snapshot: totals plus usage vs the monthly allowance."""
        return {
            "total_calls": self.total_calls,
            "monthly_allowance": MONTHLY_ALLOWANCE,
            "remaining_allowance": max(0, MONTHLY_ALLOWANCE - self.total_calls),
            "usage_pct": round(100 * self.total_calls / MONTHLY_ALLOWANCE, 4),
            "calls_by_endpoint": dict(self.calls_by_endpoint),
            "calls_by_status": dict(self.calls_by_status),
            # Per-request ledger (WS7 GAP 52).
            "request_seq": self._request_seq,
            "requests_total": self.requests_total,
            "requests_by_outcome": dict(self.requests_by_outcome),
            "trimmed_records": self.trimmed_records,
            "trimmed_live_calls": self.trimmed_live_calls,
        }
