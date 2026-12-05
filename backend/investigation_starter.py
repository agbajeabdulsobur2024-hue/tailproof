"""WS6 — investigation starter factory (extracted from
``backend/main.py`` with no behaviour change).

The starter is the single choke point for every investigation
start: the ``POST /api/investigate`` endpoint, the assistant's
``investigate_token`` tool, the WS2 agent runtime, the WS5
observation collector, and the WS6 MCP server all share it, so
no entry point can bypass the CoinGecko budget breaker. It lives
in its own module so processes that need a starter (the MCP
server) do not have to import the API app module — importing
``backend.main`` constructs the FastAPI app at module load.

Behaviour (BRK-2026-12-04-01, reconciled BRK-2026-12-04-02,
extended WS7 gap 46):
the record is created first; the budget gate runs in the worker
thread immediately before the engine is invoked. Unknown usage
or usage at/above 90% of the monthly allowance refuses the
CoinGecko SPEND, not the investigation — when a
``degraded_runner`` is configured, the refusal runs the degraded
investigation instead (Solana evidence only, zero CoinGecko
calls; see :func:`backend.engine.run_investigation` with
``coingecko_blocked=True``) and the record carries that report.
When no degraded runner is configured (bare starter use), the
record reaches a terminal ``failed`` state carrying the
breaker's plain-language reason, with zero CoinGecko calls made
and the engine never invoked. A run that exceeds the bounded
execution timeout reaches a truthful terminal ``failed`` state.
A terminal record is always persisted — never silently left
``running``.
"""

from __future__ import annotations

import json
import logging
import threading
import time

from backend.circuit_breaker import (
    BudgetRefused,
    enforce_coingecko_budget,
)
from backend.engine import investigation_context
from tailproof.providers.coingecko.accounting import RequestAccounting

logger = logging.getLogger("tailproof.backend")

__all__ = ["INVESTIGATION_TIMEOUT_S", "make_investigation_starter"]

# Bounded execution (P0, 3 Dec 2026): the engine runner has no
# overall timeout of its own. Per-call transports are bounded
# (Solana RPC 30s, CoinGecko 30s/120s per attempt), but a
# pathological run can stack retries and pages far beyond the
# ~25s the page promises — and a stalled run previously left the
# record "running" forever. 600s is ~24x the promised duration
# and above any single request's worst-case retry chain, while
# still far short of "forever"; a run that needs longer is cut
# off with a truthful timeout error and the user can retry.
INVESTIGATION_TIMEOUT_S = 600.0


def _plain_investigation_error(exc: BaseException) -> str:
    """Map a runner exception to a plain-language failure kind.

    The full exception is logged by the caller; the stored record
    carries only the kind — never a raw exception string (audit
    §3: ``str(exc)`` used to reach the user through the failed
    state, the assistant's failed-investigation reply, and the
    Recent rows). The kinds are matched on the engine's own
    ValueError messages for caller-input errors; everything else
    is the generic kind.
    """
    message = str(exc) or ""
    if isinstance(exc, BudgetRefused):
        # Budget refusal (BRK-2026-12-04-02): the CoinGecko spend
        # was refused, not the investigation — the record exists
        # and carries the breaker's own plain-language reason
        # (written for users; it contains no internals), plus
        # what still works.
        return (
            f"{exc} Past investigations and their reports are "
            "still available."
        )
    if "not a discovered base-side pool" in message:
        return (
            "That pool wasn't found among this token's discovered "
            "pools, so it couldn't be measured."
        )
    if "is identified but not measured" in message:
        return (
            "That pool was identified but isn't measurable for "
            "this token."
        )
    return (
        "This investigation failed before a report could be produced."
    )


def _record_budget_refusal(config, investigation_id, mint) -> dict | None:
    """Best-effort per-request record for a breaker refusal (WS7 GAP 52).

    A refused investigation spends zero live CoinGecko calls; the
    refusal is still accounted — outcome ``breaker_refused``,
    cost 0, attributed to the investigation — so a refusal is
    never invisible and never counted as spend. Returns the record
    dict, or None when no accounting path is configured or the
    write fails. Never raises: accounting must not fail the
    refusal path.
    """
    accounting_path = getattr(config, "accounting_path", None)
    if accounting_path is None:
        return None
    try:
        return RequestAccounting(accounting_path).record_request(
            "investigation:start",
            method="POST",
            outcome="breaker_refused",
            error_kind="breaker_refused",
            source="breaker",
            investigation_id=investigation_id,
            mint=mint,
        )
    except Exception as exc:  # noqa: BLE001 - accounting never fails a refusal
        logger.warning(json.dumps({
            "event": "budget_refusal_record_failed",
            "investigation_id": investigation_id,
            "mint": mint,
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None


def make_investigation_starter(store, runner, config,
                               on_completed=None, degraded_runner=None):
    """Build the shared ``start_investigation(mint, pool)``.

    ``runner(mint, pool)`` runs one investigation through the
    engine and returns its record fields (status ``completed``
    plus verdict/report/evidence, or raises).
    ``degraded_runner(mint, pool, reason)`` runs one investigation
    with CoinGecko blocked (WS7 gap 46): it must make zero
    CoinGecko calls and return the same record fields shape as
    ``runner`` for a Solana-only run. It is invoked when the
    budget breaker refuses the CoinGecko spend, so the
    investigation proceeds on Solana evidence instead of failing
    with no report. When ``degraded_runner`` is None, a budget
    refusal keeps the legacy behaviour (terminal ``failed``
    record carrying the breaker's reason, engine never invoked).
    ``on_completed(record, source)`` is called best-effort after
    a run completes successfully, with the stored record and the
    entry-point source (``"direct"`` for POST /api/investigate,
    ``"agent_runtime"`` for agent tasks, ``"monitoring"`` for
    observation collection) — WS6 uses it to attach the WS3
    classification to the stored report and to record direct
    investigations in memory. A failing callback never fails
    the investigation.
    """

    def _save_terminal(record: dict) -> None:
        """Persist a terminal (completed/failed) record — never
        silently leave it "running".

        Live defect (3 Dec 2026): if the final save raised, the
        exception escaped the daemon thread uncaught and the record
        stayed "running" forever with nothing logged. Retried once,
        then logged loudly with the investigation id so the orphan
        is visible; the in-memory record still carries the terminal
        status.
        """
        try:
            store.save_investigation(record)
        except Exception:  # noqa: BLE001 - last-resort guard
            try:
                store.save_investigation(record)
            except Exception as exc:  # noqa: BLE001 - last-resort guard
                logger.error(json.dumps({
                    "event": "investigation_save_failed",
                    "investigation_id": record.get("investigation_id"),
                    "mint": record.get("mint"),
                    "status": record.get("status"),
                    "error": str(exc) or exc.__class__.__name__,
                }))

    def start_investigation(mint: str, pool: str | None = None,
                            *, source: str = "direct") -> dict:
        # CoinGecko budget breaker (BRK-2026-12-04-01, reconciled
        # BRK-2026-12-04-02, extended WS7 gap 46): the single choke
        # point for every investigation start — the /api/investigate
        # endpoint AND the assistant's investigate_token tool share
        # this starter, so no entry point can bypass the gate by
        # calling the starter directly. The gate runs in the
        # worker thread immediately before the engine is invoked
        # (see _work): unknown usage or usage at/above 90% of
        # the monthly allowance refuses the CoinGecko SPEND, not
        # the investigation — with a degraded runner configured
        # the record carries the degraded (Solana-only) report
        # instead of failing; without one it reaches a terminal
        # "failed" state with the breaker's plain-language
        # reason, and no CoinGecko call is made. Refusing before
        # the record existed made the whole product unusable
        # whenever usage was unknown (the production usage cache
        # starts empty); the REFUSE policy for CoinGecko spend is
        # unchanged.
        from backend.store import new_investigation

        record = new_investigation(mint, pool)
        store.save_investigation(record)
        investigation_id = record["investigation_id"]

        def _run() -> None:
            started = time.monotonic()
            # Bounded execution: run the engine in a child thread
            # and join with a deadline (see INVESTIGATION_TIMEOUT_S).
            # On timeout the record reaches a truthful terminal
            # state ("failed", timed out) and the user can retry.
            # The child is a daemon: if it ever returns, nobody
            # reads its result, so it cannot resurrect the record
            # or create an inconsistent state.
            outcome: dict = {}

            def _work() -> None:
                # Budget gate (BRK-2026-12-04-02): the engine is
                # never invoked while the breaker refuses — the
                # refusal is recorded as the run's error, so the
                # record reaches "failed" with the plain-language
                # reason instead of the endpoint 503ing with no
                # record. Zero CoinGecko calls are spent here:
                # the check reads the cache only.
                #
                # Degraded mode (WS7 gap 46): when a degraded
                # runner is configured, the refusal runs the
                # degraded investigation instead — Solana evidence
                # only, zero CoinGecko calls. The breaker refuses
                # the CoinGecko SPEND, not the investigation.
                try:
                    enforce_coingecko_budget(config)
                except BudgetRefused as exc:
                    # WS7 GAP 52: the refusal is accounted (zero
                    # live cost, outcome breaker_refused) and
                    # attached to the record, so the refusal is
                    # visible on the investigation itself, not just
                    # in the ledger. Recorded before the degraded
                    # branch: the spend was refused on every path.
                    refusal = _record_budget_refusal(
                        config, investigation_id, mint
                    )
                    if refusal is not None:
                        record["coingecko_request_records"] = [refusal]
                    if degraded_runner is None:
                        logger.warning(json.dumps({
                            "event": "investigation_refused_budget",
                            "investigation_id": investigation_id,
                            "mint": mint,
                            "reason": str(exc),
                        }))
                        outcome["error"] = exc
                        return
                    logger.warning(json.dumps({
                        "event": "investigation_degraded_budget",
                        "investigation_id": investigation_id,
                        "mint": mint,
                        "reason": str(exc),
                    }))
                    try:
                        outcome["fields"] = degraded_runner(
                            mint, pool, str(exc)
                        )
                    except BaseException as exc2:  # noqa: BLE001
                        # A degraded run that itself fails falls
                        # back to the refusal record — never a
                        # silent "running" and never an invented
                        # report.
                        outcome["error"] = exc2
                    else:
                        # WS7 GAP 52 + 46: keep the refusal visible
                        # on the degraded investigation. The degraded
                        # run made zero CoinGecko calls, so its own
                        # record list is empty — prepend the refusal
                        # (cost 0) instead of letting the empty list
                        # overwrite the record's copy at
                        # record.update(fields) time.
                        if refusal is not None:
                            outcome["fields"]["coingecko_request_records"] = [
                                refusal,
                                *outcome["fields"].get(
                                    "coingecko_request_records", []
                                ),
                            ]
                    return
                try:
                    # WS7 GAP 52: the runner's CoinGecko requests
                    # are attributed to this investigation.
                    with investigation_context(investigation_id):
                        outcome["fields"] = runner(mint, pool)
                except BaseException as exc:  # noqa: BLE001 - the
                    # worker must never die silently; the parent
                    # turns any failure into a terminal record.
                    outcome["error"] = exc

            worker = threading.Thread(
                target=_work,
                name=f"investigate-work-{investigation_id[:8]}",
                daemon=True,
            )
            worker.start()
            worker.join(timeout=INVESTIGATION_TIMEOUT_S)
            if worker.is_alive():
                record["status"] = "failed"
                record["error"] = (
                    f"Investigation timed out after "
                    f"{int(INVESTIGATION_TIMEOUT_S)}s without "
                    "returning; no report was produced — please retry."
                )
                record["duration_s"] = round(time.monotonic() - started, 1)
                _save_terminal(record)
                logger.warning(json.dumps({
                    "event": "investigation_timeout",
                    "investigation_id": investigation_id,
                    "mint": mint,
                    "timeout_s": INVESTIGATION_TIMEOUT_S,
                }))
                return
            if "error" in outcome:
                exc = outcome["error"]
                # The raw exception goes to the server log; the
                # stored record carries only the plain kind.
                raw = str(exc) or exc.__class__.__name__
                record["status"] = "failed"
                record["error"] = _plain_investigation_error(exc)
                record["duration_s"] = round(time.monotonic() - started, 1)
                _save_terminal(record)
                logger.info(json.dumps({
                    "event": "investigation_failed",
                    "investigation_id": investigation_id,
                    "mint": mint,
                    "error": raw,
                }))
                return
            fields = outcome["fields"]
            record.update(fields)
            record["status"] = fields.get("status", "completed")
            record["duration_s"] = round(time.monotonic() - started, 1)
            _save_terminal(record)
            if on_completed is not None:
                # WS6 completion hook (classification on the stored
                # report, memory for direct investigations). A
                # failing hook never fails the investigation.
                try:
                    on_completed(record, source)
                except Exception as exc:  # noqa: BLE001 - hook is advisory
                    logger.warning(json.dumps({
                        "event": "investigation_completed_hook_failed",
                        "investigation_id": investigation_id,
                        "source": source,
                        "error": str(exc) or exc.__class__.__name__,
                    }))

        thread = threading.Thread(
            target=_run, name=f"investigate-{investigation_id[:8]}",
            daemon=True,
        )
        thread.start()
        return dict(record)

    return start_investigation
