"""Deterministic fallback: the AI layer with no LLM configured.

The backend passes the investigation report JSON
(``tailproof.report.build_report`` ``.data``) as a system message.
This provider summarises exactly what that report establishes —
the checks actually run, the verdict, and the evidence references —
in plain language. It invents nothing: a field absent from the
report is reported as UNKNOWN / not recorded, never filled in,
and it never converts UNKNOWN into a confident answer. The
calling layer labels the result as a quote of the stored report,
not generated AI.
"""

from __future__ import annotations

import json

from .protocol import AssistantReply, ToolCall

__all__ = ["DeterministicFallback", "extract_report"]

_NO_REPORT = (
    "No investigation summary was supplied with this request, so I "
    "cannot answer from evidence. Run an investigation for a token "
    "mint first, and I will summarise what that report establishes. "
    "I will not guess at market facts."
)


def _as_json_object(content: object) -> dict | None:
    """Return ``content`` as a dict when it is (or embeds) a JSON object."""
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        return None
    text = content.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        return parsed
    # JSON embedded in surrounding prose: take the outermost braces.
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
        except (json.JSONDecodeError, ValueError):
            return None
        if isinstance(parsed, dict):
            return parsed
    return None


def extract_report(messages: list[dict]) -> dict | None:
    """Find the investigation report JSON in the messages, if any.

    The backend passes the report as a system message; we accept it
    in any message whose content parses (or embeds) a JSON object
    carrying a report field (``verdict``, ``liquidity_observations``
    or ``mint``). Returns None when no such message exists.
    """
    for message in messages:
        if not isinstance(message, dict):
            continue
        obj = _as_json_object(message.get("content"))
        if obj is None:
            continue
        if any(key in obj for key in ("verdict", "liquidity_observations", "mint")):
            return obj
    return None


def _value(mapping: dict, *keys: str, default: str = "UNKNOWN") -> str:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return str(value)
    return default


class DeterministicFallback:
    """Protocol implementation with no LLM: summarise the report."""

    name = "deterministic-fallback"

    def complete(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> AssistantReply:
        report = extract_report(messages)
        if report is None:
            return AssistantReply(text=_NO_REPORT, provider=self.name)
        lines = [
            "This summary quotes the investigation report directly. "
            "It states only what the report establishes.",
            "",
        ]
        verdict = _value(report, "verdict")
        lines.append(f"Verdict: {verdict}")
        reason = report.get("verdict_reason")
        if reason:
            lines.append(str(reason))
        lines.append("")

        identity = report.get("identity") or {}
        if isinstance(identity, dict) and identity:
            lines.append(
                "Token identity: mint "
                f"`{_value(identity, 'mint', default='UNKNOWN')}`"
                f", name/symbol "
                f"{_value(identity, 'name')}/{_value(identity, 'symbol')} "
                f"(a matching name/symbol is not proof of identity), "
                f"identity confidence "
                f"{_value(identity, 'confidence')}."
            )
            lines.append("")

        pools = identity.get("pools") if isinstance(identity, dict) else None
        if isinstance(pools, list) and pools:
            lines.append(f"Pools discovered: {len(pools)}.")
            for pool in pools:
                if isinstance(pool, dict):
                    lines.append(
                        f"- `{_value(pool, 'address')}` — "
                        f"{_value(pool, 'program', default='program UNKNOWN')} "
                        f"— {_value(pool, 'name', default='unnamed')}."
                    )
                else:
                    lines.append(f"- {pool}")
            lines.append("")

        market = report.get("market") or []
        if isinstance(market, list) and market:
            for summary in market:
                if not isinstance(summary, dict):
                    continue
                if summary.get("error"):
                    lines.append(
                        f"Market activity for pool "
                        f"`{_value(summary, 'pool')}`: "
                        f"ERROR — {summary['error']}"
                    )
                else:
                    completeness = summary.get("volume_complete")
                    if completeness is False:
                        completeness_note = (
                            " (PARTIAL — page-capped fetch, a lower "
                            "bound, not the total)"
                        )
                    elif completeness is True:
                        completeness_note = " (complete)"
                    else:
                        completeness_note = ""
                    lines.append(
                        f"Market activity for pool "
                        f"`{_value(summary, 'pool')}`: "
                        f"{_value(summary, 'trade_count')} trades, "
                        f"window volume "
                        f"{_value(summary, 'volume_usd')} USD"
                        f"{completeness_note}, "
                        f"current price "
                        f"{_value(summary, 'current_price_usd')} USD."
                    )
            lines.append("")

        observations = report.get("liquidity_observations") or []
        if isinstance(observations, list) and observations:
            lines.append("Liquidity observations:")
            for obs in observations:
                if not isinstance(obs, dict):
                    continue
                if obs.get("error"):
                    lines.append(
                        f"- Pool `{_value(obs, 'pool')}`: measurement "
                        f"FAILED — {obs['error']}. No liquidity figure "
                        "is reported for this pool."
                    )
                    continue
                lines.append(
                    f"- Pool `{_value(obs, 'pool')}`: boundary "
                    f"liquidity "
                    f"{_value(obs, 'boundary_liquidity_usd')} USD "
                    f"(boundary transaction "
                    f"`{_value(obs, 'boundary_tx_hash')}`), "
                    f"classification "
                    f"{_value(obs, 'classification', default='UNCLASSIFIED')}."
                )
                if obs.get("limitation"):
                    lines.append(f"  Limitation: {obs['limitation']}")
            lines.append("")
        elif "liquidity_observations" in report:
            # Key present but empty: the check recorded no
            # observations. Key ABSENT means the caller passed a
            # section-filtered report (e.g. evidence only) — say
            # nothing about liquidity rather than implying a
            # measurement was attempted and found nothing.
            lines.append("Liquidity observations: none recorded in the report.")
            lines.append("")

        entries = report.get("evidence_entries") or []
        if isinstance(entries, list) and entries:
            lines.append("Evidence:")
            for entry in entries[:10]:
                if isinstance(entry, dict):
                    lines.append(
                        f"- {_value(entry, 'filename')} "
                        f"sha256 {_value(entry, 'sha256')}"
                    )
                else:
                    lines.append(f"- {entry}")
            if len(entries) > 10:
                lines.append(f"- …and {len(entries) - 10} more entries.")
            lines.append("")

        # On-chain references (mint, boundary transaction, pool) that
        # the backend attaches for evidence-only answers: the files
        # above are the stored evidence; these are the chain objects
        # they describe. Only rendered when the key is present — the
        # general path already cites the boundary transaction in the
        # liquidity observations, so it never carries this key.
        refs = report.get("evidence_refs") or []
        if isinstance(refs, list) and refs:
            lines.append("On-chain references:")
            for ref in refs[:10]:
                lines.append(f"- {ref}")
            if len(refs) > 10:
                lines.append(f"- …and {len(refs) - 10} more references.")
            lines.append("")

        errors = report.get("errors") or []
        if isinstance(errors, list) and errors:
            lines.append("What could not be established:")
            for error in errors:
                lines.append(f"- {error}")
            lines.append("")

        lines.append(
            "This summary adds no risk conclusion beyond the verdict "
            "above, no numeric score, and no Signal A outcome (no "
            "signal is validated). Anything the report leaves UNKNOWN "
            "stays UNKNOWN here."
        )
        return AssistantReply(
            text="\n".join(lines),
            tool_calls=[],
            usage={},
            provider=self.name,
        )
