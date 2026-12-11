"""R6 — conclusion updating on new evidence (11 Dec 2026).

When an investigation completes for a mint that already has a
completed investigation, the stored conclusion is re-evaluated
deterministically from the latest accepted evidence (the new
report) instead of remaining authoritative merely because it was
generated earlier. The deterministic derivation itself lives in
``tailproof.report`` (:func:`apply_conclusion_revision`) and
reuses the existing R1 builder — no parallel conclusion engine,
no methodology change, no verdict gate.

This module is the store-facing half, shared by every entry
point that completes an investigation through the shared starter
(``backend/investigation_starter.py``): direct
(``POST /api/investigate``), agent-runtime tasks (assistant
follow-ups, task continue), monitoring follow-up investigations,
and the standalone MCP server. Each of those already produces a
fresh investigation record for the same mint; R6 hooks the
completion of that record:

- the new record's report carries the current conclusion
  (derived from its own evidence), ``conclusion_revision``
  provenance (when, from which prior investigation, via which
  source, what changed — or an explicit no-change record), and
  ``conclusion_history`` with every superseded conclusion
  preserved and inspectable;
- the prior record is annotated ``conclusion_superseded_by`` so
  its conclusion no longer presents as authoritative, while its
  stored conclusion and report are otherwise untouched — history
  is preserved, never silently overwritten.

Best-effort throughout, mirroring the other completion-hook
work: a failure is logged and the completed record stands. No
new investigation runs and no provider call is made here — the
revision reads stored records only.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from tailproof.report import apply_conclusion_revision

logger = logging.getLogger("tailproof.backend")

__all__ = ["revise_stored_conclusion"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _prior_completed_investigation(
    store, mint: str, *, exclude_id: str | None, created_at: str | None,
) -> dict | None:
    """Latest completed investigation for ``mint`` before the new
    one, or None.

    Mirrors the prior-record lookups in ``backend/main.py``
    (creator / census / owner-scan): ``list_investigations`` is
    newest-first, so the first completed match for the mint —
    excluding the record that just completed, and not created
    after it — is the prior authoritative record. Best-effort: a
    store failure is the same as no prior record. Never raises.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "conclusion_revision_prior_list_failed",
            "mint": mint,
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        if record.get("investigation_id") == exclude_id:
            continue
        if record.get("status") != "completed":
            continue
        if not isinstance(record.get("report"), dict):
            continue
        prior_created = record.get("created_at")
        if (
            created_at and prior_created
            and str(prior_created) > str(created_at)
        ):
            # Created after the record that just completed (a
            # concurrent newer investigation): not its prior.
            continue
        return record
    return None


def revise_stored_conclusion(store, record: dict, source: str) -> dict | None:
    """Revise the stored conclusion for ``record``'s mint (R6).

    Called from the investigation completion hook after a run
    completes successfully. Finds the prior completed
    investigation for the same mint; when one exists, replaces
    ``record["report"]`` with the revised report (current
    conclusion + revision provenance + preserved history) and
    annotates the prior record as superseded. The caller
    persists ``record`` (the existing completion save); the
    prior record is saved here. Returns the revision provenance
    dict, or None when there is no prior record to revise
    against, or when ``record`` did not complete. Never raises
    — a failure leaves both records as they were and is logged.
    """
    # Only a completed run brings accepted evidence. A
    # could_not_run (or any non-completed) record may still carry
    # a report from its incomplete run; it must not revise the
    # stored conclusion, supersede the prior record, or append
    # history — the current conclusion reflects the latest
    # accepted evidence.
    if not isinstance(record, dict) or record.get("status") != "completed":
        return None
    try:
        report = record.get("report") if isinstance(record, dict) else None
        if not isinstance(report, dict):
            return None
        prior = _prior_completed_investigation(
            store,
            record.get("mint"),
            exclude_id=record.get("investigation_id"),
            created_at=record.get("created_at"),
        )
        if prior is None:
            return None
        revised_at = _now_iso()
        revised_report = apply_conclusion_revision(
            report,
            prior["report"],
            revised_at=revised_at,
            prior_investigation_id=prior.get("investigation_id"),
            source_investigation_id=record.get("investigation_id"),
            source=source,
        )
        record["report"] = revised_report
        revision = revised_report["conclusion_revision"]
        # The prior conclusion must not remain authoritative
        # merely because it was generated earlier: annotate the
        # prior record (its stored conclusion itself is preserved
        # verbatim, and also carried in the new record's
        # conclusion_history when it changed).
        try:
            prior_report = dict(prior["report"])
            prior_report["conclusion_superseded_by"] = {
                "investigation_id": record.get("investigation_id"),
                "revised_at": revised_at,
                "source": source,
                "changed": revision["changed"],
                "current_assessment": revision["current_assessment"],
                "changes": revision["changes"],
            }
            store.save_investigation({**prior, "report": prior_report})
        except Exception as exc:  # noqa: BLE001 - annotation is advisory
            logger.warning(json.dumps({
                "event": "conclusion_superseded_annotate_failed",
                "investigation_id": prior.get("investigation_id"),
                "error": str(exc) or exc.__class__.__name__,
            }))
        logger.info(json.dumps({
            "event": "conclusion_revised",
            "investigation_id": record.get("investigation_id"),
            "prior_investigation_id": prior.get("investigation_id"),
            "source": source,
            "changed": revision["changed"],
            "previous_assessment": revision["previous_assessment"],
            "current_assessment": revision["current_assessment"],
        }))
        return revision
    except Exception as exc:  # noqa: BLE001 - never fail the run
        logger.warning(json.dumps({
            "event": "conclusion_revision_failed",
            "investigation_id": (
                record.get("investigation_id")
                if isinstance(record, dict) else None
            ),
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
