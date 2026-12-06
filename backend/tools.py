"""Tool registry for the AI assistant.

Plain Python callables with JSON schemas, executed server-side only.
Tool results are structured engine outputs — the LLM never receives
raw provider envelopes and never invents facts. A tool that cannot
establish something says so (``{"error": ...}``); missing data is
never presented as zero and no tool fabricates a finding.

Tools (names adapted from blueprint §6 to the repository):

- ``investigate_token(mint)`` — start an engine investigation for a
  mint. Investigations take ~24 s+ live, so this starts the run in
  the background and returns the investigation id + status
  immediately; it never blocks and never returns fake instant
  results. Callers poll the investigation record for the report.
- ``await_investigation(investigation_id)`` (WS2, §6.4) — check
  whether a background investigation finished and, when it has,
  return a summary of its report. The agent runtime's await loop
  is the poll loop, bounded by the task's tool-call budget.
- ``get_market_overview(investigation_id)`` — market + identity
  sections of a stored report.
- ``get_liquidity_observations(investigation_id)`` — the stored
  liquidity observations (Route C measurements + classifications).
- ``get_evidence(investigation_id, ref)`` — evidence entries and
  observation evidence refs matching ``ref`` (substring, case
  insensitive); ``{"found": false}`` when nothing matches.
- ``compare_tokens(investigation_a_id, investigation_b_id)`` —
  deterministic field-level comparison of two COMPLETED
  investigation reports (Phase E Tier 1, compare-design §5).
  Validates both ids, loads the stored reports, returns the
  field-comparison rows + difference summary + warnings. It does
  NOT run new investigations, does NOT persist a comparison
  record (``POST /api/comparisons`` does that), and does NOT
  invent a verdict, ranking, or score.
- ``get_risk_findings(investigation_id)`` (Stage 2) — the
  investigation's verdict + verdict reason + counts, with the
  explicit statement that NO risk conclusion is drawn. Tailproof
  measures evidence; it does not score risk, and no validated
  risk model exists in this build.
- ``analyse_volume_liquidity_relationship(investigation_id)``
  (Stage 2) — the stored report's market figures and liquidity
  observations side by side, with the explicit statement that no
  validated relationship between volume and liquidity is
  assessed. Deterministic presentation of stored data only; it
  measures nothing new and validates no signal.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class Tool:
    """One registered tool: JSON schema + server-side callable.

    WS2 §6.2 metadata (all defaulted, so existing constructions
    keep working): stable version, cost category, provider /
    source dependency, timeout, retry policy, read-only flag,
    evidence types it may produce, and whether it starts
    asynchronous work. The policy validator and executor read
    this metadata; the model never sets it.
    """

    name: str
    description: str
    parameters: dict
    function: object = field(repr=False)
    version: str = "1"
    cost_category: str = "local"
    provider: str = "tailproof"
    timeout_s: int = 60
    retryable: bool = False
    read_only: bool = True
    evidence_types: tuple = ()
    async_op: bool = False

    def schema(self) -> dict:
        """LLM tool schema (OpenAI-style function definition)."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def __call__(self, arguments: dict) -> dict:
        return self.function(**arguments)


def validate_investigation_id(store, investigation_id):
    """Validate an id a retrieval tool was given.

    Step-B mistargeted retrieval (master closure B6, run 3
    §3C): the LLM called ``get_market_overview`` with a TASK
    id where an INVESTIGATION id was required — both are hex
    UUIDs, and the model had seen the task id in the
    acknowledgement reply. Returns ``(record, None)`` for a
    real investigation, or ``(None, error)`` otherwise. A
    known task id is a distinct error from an unknown id: it
    says so plainly and, when the task's stored result carries
    the investigation it produced, names it as
    ``resolved_investigation_id`` so the caller can retry
    with the right id. The error dict is the tool's result —
    never raise here, so a mistargeted call fails safely.
    """
    if not investigation_id:
        return None, {
            "error": (
                "no investigation id was supplied; retrieval "
                "tools need an investigation id, never a task id"
            ),
        }
    record = store.get_investigation(investigation_id)
    if record is not None:
        return record, None
    task = None
    try:
        task = store.get_task(investigation_id)
    except Exception:  # noqa: BLE001 - store without tasks
        task = None
    if task is not None:
        error = {
            "error": (
                f"{investigation_id} is a task id, not an "
                "investigation id; retrieval tools need an "
                "investigation id, never a task id"
            ),
            "task_id": investigation_id,
        }
        result = task.get("result") or {}
        resolved = result.get("investigation_id")
        if isinstance(resolved, str) and resolved:
            if store.get_investigation(resolved) is not None:
                error["resolved_investigation_id"] = resolved
        return None, error
    return None, {"error": f"unknown investigation: {investigation_id}"}


def _require_report(store, investigation_id: str) -> tuple[dict | None, dict | None]:
    """Fetch a stored investigation and its report JSON, or an error."""
    record, error = validate_investigation_id(store, investigation_id)
    if error is not None:
        return None, error
    if record.get("status") == "running":
        return None, {
            "error": (
                f"investigation {investigation_id} is still running; "
                "its report is not available yet"
            ),
            "status": "running",
        }
    if record.get("status") == "failed":
        return None, {
            "error": (
                f"investigation {investigation_id} failed: "
                f"{record.get('error') or 'unknown error'}"
            ),
            "status": "failed",
        }
    report = record.get("report")
    if not isinstance(report, dict):
        return None, {
            "error": (
                f"investigation {investigation_id} has no stored report"
            ),
        }
    return report, None


def build_tools(store, start_investigation) -> dict[str, Tool]:
    """Build the registry bound to a store and an investigation starter.

    ``start_investigation(mint, pool=None)`` starts a background
    engine run and returns its investigation record (status
    ``running``). It is injected so tests can substitute a fast
    fake runner; production passes the app's real starter.
    """

    def investigate_token(mint: str) -> dict:
        from tailproof.service import validate_mint_address

        try:
            mint = validate_mint_address(mint)
        except ValueError as exc:
            return {"error": f"invalid mint address: {exc}"}
        record = start_investigation(mint, None)
        return {
            "investigation_id": record["investigation_id"],
            "status": record["status"],
            "mint": record["mint"],
            "note": (
                "Investigation started in the background; the report "
                "is not available yet. Poll the investigation record "
                "for the completed report."
            ),
        }

    def get_market_overview(investigation_id: str) -> dict:
        report, error = _require_report(store, investigation_id)
        if error is not None:
            return error
        identity = report.get("identity") or {}
        # Compact pool records (Groq 413, 6 Dec 2026): the full
        # pool records carried 13 fields each (fdv, reserve,
        # program, timestamps, base/quote addresses) — 21,646
        # chars for the 39 pools of the ABR investigation — and
        # no consumer in src/, backend/ or tests reads any of
        # them. Every consumer reads address (evidence refs,
        # pool-set comparison, inventory lines), name/dex
        # (inventory lines), measurable_candidate and
        # not_measured_reason (inventory lines). Those five fields
        # are all that is returned; the stored record still holds
        # the full pools.
        return {
            "mint": report.get("mint"),
            "verdict": report.get("verdict"),
            "verdict_reason": report.get("verdict_reason"),
            "attribution": report.get("attribution"),
            "identity": {
                "name": identity.get("name"),
                "symbol": identity.get("symbol"),
                "decimals": identity.get("decimals"),
                "confidence": identity.get("confidence"),
                "pools_discovered": len(identity.get("pools") or []),
                "pools": [
                    {
                        "address": pool.get("address"),
                        "name": pool.get("name"),
                        "dex": pool.get("dex"),
                        "measurable_candidate": pool.get(
                            "measurable_candidate"
                        ),
                        "not_measured_reason": pool.get(
                            "not_measured_reason"
                        ),
                    }
                    for pool in (identity.get("pools") or [])
                    if isinstance(pool, dict)
                ],
            },
            "market": report.get("market") or [],
        }

    def get_liquidity_observations(investigation_id: str) -> dict:
        report, error = _require_report(store, investigation_id)
        if error is not None:
            return error
        observations = report.get("liquidity_observations") or []
        return {
            "mint": report.get("mint"),
            "verdict": report.get("verdict"),
            "attribution": report.get("attribution"),
            "liquidity_observations": observations,
        }

    def compare_tokens(
        investigation_a_id: str, investigation_b_id: str
    ) -> dict:
        """Deterministic comparison of two stored reports.

        Validates both ids (completed investigations only),
        computes the field-comparison rows + difference summary +
        warnings from the stored reports. No new investigation,
        no persisted record, no verdict, no ranking, no score.
        """
        from backend.comparison import (
            ComparisonError,
            compute_field_comparisons,
            load_completed_investigation,
        )

        for label, inv_id in (
            ("A", investigation_a_id),
            ("B", investigation_b_id),
        ):
            _record, error = validate_investigation_id(store, inv_id)
            if error is not None:
                return error
        try:
            record_a = load_completed_investigation(
                store, investigation_a_id, "A"
            )
            record_b = load_completed_investigation(
                store, investigation_b_id, "B"
            )
        except ComparisonError as exc:
            return {"error": str(exc)}
        computed = compute_field_comparisons(record_a, record_b)
        return {
            "investigation_a_id": investigation_a_id,
            "investigation_b_id": investigation_b_id,
            "mint_a": record_a.get("mint"),
            "mint_b": record_b.get("mint"),
            "basis": "stored-reports",
            "status": computed["status"],
            "field_comparisons": computed["field_comparisons"],
            "difference_summary": computed["difference_summary"],
            "comparability_warnings": computed["comparability_warnings"],
            "staleness": computed["staleness"],
        }

    def await_investigation(investigation_id: str) -> dict:
        """WS2 (§6.4) — await a background investigation.

        Read-only and store-backed: no live calls. Returns the
        investigation status; when completed, a summary of the
        report (verdict, pools, market/liquidity counts, evidence
        refs) so the agent can evaluate it. When still running
        the caller polls again — the runtime's await loop is the
        poll loop, bounded by the task's tool-call budget.
        """
        record, error = validate_investigation_id(
            store, investigation_id
        )
        if error is not None:
            return error
        status = record.get("status")
        if status == "running":
            return {
                "investigation_id": investigation_id,
                "status": "running",
                "note": (
                    "Investigation is still running; poll again "
                    "until it completes."
                ),
            }
        if status == "failed":
            return {
                "investigation_id": investigation_id,
                "status": "failed",
                "error": record.get("error") or "unknown error",
            }
        report = record.get("report") or {}
        identity = report.get("identity") or {}
        refs: list[str] = []
        for obs in report.get("liquidity_observations") or []:
            if isinstance(obs, dict):
                if obs.get("boundary_tx_hash"):
                    refs.append(str(obs["boundary_tx_hash"]))
                refs.extend(str(r) for r in obs.get("evidence_refs") or [])
        for entry in record.get("evidence_entries") or []:
            if isinstance(entry, dict) and entry.get("filename"):
                refs.append(str(entry["filename"]))
        return {
            "investigation_id": investigation_id,
            "status": "completed",
            "mint": report.get("mint") or record.get("mint"),
            "verdict": report.get("verdict"),
            "verdict_reason": report.get("verdict_reason"),
            "attribution": report.get("attribution"),
            "pools_discovered": len(identity.get("pools") or []),
            "market_sections": len(report.get("market") or []),
            "liquidity_observations": len(
                report.get("liquidity_observations") or []
            ),
            "evidence_refs": list(dict.fromkeys(refs)),
        }

    def get_evidence(investigation_id: str, ref: str) -> dict:
        record, error = validate_investigation_id(
            store, investigation_id
        )
        if error is not None:
            return error
        needle = (ref or "").lower()
        matches = []
        for entry in record.get("evidence_entries") or []:
            blob = json.dumps(entry, sort_keys=True).lower()
            if needle in blob:
                matches.append(entry)
        report = record.get("report") or {}
        for obs in report.get("liquidity_observations") or []:
            if not isinstance(obs, dict):
                continue
            for ref_text in obs.get("evidence_refs") or []:
                if needle in ref_text.lower() and ref_text not in [
                    m for m in matches if isinstance(m, str)
                ]:
                    matches.append(ref_text)
            # WS2: the tool's documented inputs are transaction
            # signatures, pool addresses and evidence filename
            # fragments. The boundary transaction hash and pool
            # address live on the observation itself, so a lookup
            # by either must match the observation — otherwise a
            # reference the agent legitimately discovered could
            # never be retrieved.
            for field in ("boundary_tx_hash", "pool"):
                value = obs.get(field)
                if (
                    isinstance(value, str) and value
                    and needle in value.lower()
                    and obs not in matches
                ):
                    matches.append(obs)
        if not matches:
            return {
                "found": False,
                "investigation_id": investigation_id,
                "ref": ref,
                "note": (
                    "No stored evidence matches this reference. That "
                    "means the evidence is not in this investigation's "
                    "record — not that the referenced thing does not exist."
                ),
            }
        return {
            "found": True,
            "investigation_id": investigation_id,
            "ref": ref,
            "matches": matches,
        }

    def get_risk_findings(investigation_id: str) -> dict:
        """Stage 2 — what the investigation establishes about risk.

        The answer is always "no risk conclusion is drawn": the
        tool returns the investigation's evidence verdict (which
        is NOT a safety judgement) plus the counts that verdict
        rests on, and states plainly that no validated risk model
        exists in this build. A question about whether a token is
        risky or safe is answered from this tool, never from a
        volume or liquidity figure on its own.
        """
        report, error = _require_report(store, investigation_id)
        if error is not None:
            return error
        identity = report.get("identity") or {}
        return {
            "mint": report.get("mint"),
            "verdict": report.get("verdict"),
            "verdict_reason": report.get("verdict_reason"),
            "attribution": report.get("attribution"),
            "pools_discovered": len(identity.get("pools") or []),
            "market_sections": len(report.get("market") or []),
            "liquidity_observations": len(
                report.get("liquidity_observations") or []
            ),
            "risk_conclusion": "none_drawn",
            "note": (
                "No risk conclusion is drawn. The verdict above "
                "is the investigation's evidence verdict, not a "
                "safety judgement: Tailproof measures evidence, "
                "it does not score risk, and no validated risk "
                "model exists in this build."
            ),
        }

    def analyse_volume_liquidity_relationship(
        investigation_id: str,
    ) -> dict:
        """Stage 2 — volume and liquidity, side by side.

        Deterministic presentation of the stored report only: the
        market figures and the liquidity observations from the
        same investigation, returned together. No validated
        relationship between them is assessed — no signal links
        volume to liquidity in this build, and neither figure on
        its own proves anything unusual, coordinated, or risky.
        """
        report, error = _require_report(store, investigation_id)
        if error is not None:
            return error
        return {
            "mint": report.get("mint"),
            "verdict": report.get("verdict"),
            "attribution": report.get("attribution"),
            "market": report.get("market") or [],
            "liquidity_observations": (
                report.get("liquidity_observations") or []
            ),
            "relationship": "not_assessed",
            "note": (
                "Volume and liquidity are reported side by side "
                "from the same stored report. No validated "
                "relationship between them is assessed: no signal "
                "links volume to liquidity in this build, and "
                "neither figure on its own proves anything "
                "unusual, coordinated, or risky."
            ),
        }

    tools = [
        Tool(
            name="investigate_token",
            description=(
                "Start an evidence-backed investigation of a Solana "
                "token mint. Returns the investigation id; the report "
                "is produced in the background."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "mint": {
                        "type": "string",
                        "description": "Solana token mint address (base58, 32-44 chars)",
                    },
                },
                "required": ["mint"],
                "additionalProperties": False,
            },
            function=investigate_token,
            cost_category="engine",
            provider="tailproof-engine",
            timeout_s=600,
            retryable=True,
            read_only=False,
            evidence_types=("investigation",),
            async_op=True,
        ),
        Tool(
            name="await_investigation",
            description=(
                "Check whether a background investigation finished "
                "and, when it has, return a summary of its report "
                "(verdict, pools, market/liquidity counts, evidence "
                "refs). Returns status running while it is in flight."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                },
                "required": ["investigation_id"],
                "additionalProperties": False,
            },
            function=await_investigation,
            cost_category="local",
            provider="store",
            evidence_types=("investigation",),
        ),
        Tool(
            name="get_market_overview",
            description=(
                "Market activity and token identity from a completed "
                "investigation's stored report."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                },
                "required": ["investigation_id"],
                "additionalProperties": False,
            },
            function=get_market_overview,
            cost_category="local",
            provider="store",
            evidence_types=("market", "identity"),
        ),
        Tool(
            name="get_liquidity_observations",
            description=(
                "Liquidity observations (Route C measurements and "
                "classifications) from a completed investigation's "
                "stored report."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                },
                "required": ["investigation_id"],
                "additionalProperties": False,
            },
            function=get_liquidity_observations,
            cost_category="local",
            provider="store",
            evidence_types=("liquidity",),
        ),
        Tool(
            name="compare_tokens",
            description=(
                "Compare two completed investigations' stored reports "
                "field by field, with comparability stated for each "
                "field. Returns field rows, a deterministic difference "
                "summary, and comparability warnings. Runs no new "
                "investigation and draws no verdict, ranking, or score."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_a_id": {"type": "string"},
                    "investigation_b_id": {"type": "string"},
                },
                "required": ["investigation_a_id", "investigation_b_id"],
                "additionalProperties": False,
            },
            function=compare_tokens,
            cost_category="local",
            provider="store",
            evidence_types=("comparison",),
        ),
        Tool(
            name="get_evidence",
            description=(
                "Find stored evidence entries in an investigation "
                "matching a reference (transaction signature, pool "
                "address, or evidence filename fragment)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                    "ref": {
                        "type": "string",
                        "description": "Reference fragment to search for",
                    },
                },
                "required": ["investigation_id", "ref"],
                "additionalProperties": False,
            },
            function=get_evidence,
            cost_category="local",
            provider="store",
            evidence_types=("evidence",),
        ),
        Tool(
            name="get_risk_findings",
            description=(
                "What a completed investigation establishes about "
                "risk: its evidence verdict and the counts the "
                "verdict rests on, with the explicit statement "
                "that no risk conclusion is drawn. Tailproof "
                "measures evidence; it does not score risk."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                },
                "required": ["investigation_id"],
                "additionalProperties": False,
            },
            function=get_risk_findings,
            cost_category="local",
            provider="store",
            evidence_types=("investigation",),
        ),
        Tool(
            name="analyse_volume_liquidity_relationship",
            description=(
                "The stored report's market figures and liquidity "
                "observations side by side, with the explicit "
                "statement that no validated relationship between "
                "volume and liquidity is assessed."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "investigation_id": {"type": "string"},
                },
                "required": ["investigation_id"],
                "additionalProperties": False,
            },
            function=analyse_volume_liquidity_relationship,
            cost_category="local",
            provider="store",
            evidence_types=("market", "liquidity"),
        ),
    ]
    return {tool.name: tool for tool in tools}
