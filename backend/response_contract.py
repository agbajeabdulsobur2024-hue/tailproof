"""Shared response contract (Phase E Tier 1, roadmap 1.3).

Every API/MCP response carries ``data`` + ``meta`` (design in
``tailproof-four-tracks/phase-e/telegram-api-mcp-planning.md``
§2.2)::

    {
      "data": {...},          # endpoint-specific payload
      "meta": {
        "as_of": "...",       # ISO timestamp of the observation
        "retrieved_at": "...",# ISO timestamp of the retrieval
        "coverage": "...",    # what was looked at and what was not
        "limitations": [...], # plain-language limits on the data
        "evidence": [...]     # [{"ref", "source", "url"?}]
      }
    }

Rules (from §2.2): every value carries its evidence
classification and observation timestamp where the payload
provides them; stale data is labelled stale, never presented as
current. This module owns the envelope shape only — each
endpoint fills the meta fields from its own data.
"""

from __future__ import annotations

from datetime import datetime, timezone

_META_KEYS = ("as_of", "retrieved_at", "coverage", "limitations", "evidence")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_meta(
    *,
    as_of: str | None = None,
    retrieved_at: str | None = None,
    coverage: str | None = None,
    limitations: list[str] | None = None,
    evidence: list[dict] | None = None,
) -> dict:
    """Build a meta block, defaulting timestamps to now (UTC).

    ``coverage`` defaults to ``None`` (unknown) rather than an
    invented claim; ``limitations`` and ``evidence`` default to
    empty lists.
    """
    now = _now_iso()
    return {
        "as_of": as_of or now,
        "retrieved_at": retrieved_at or now,
        "coverage": coverage,
        "limitations": list(limitations or []),
        "evidence": list(evidence or []),
    }


def envelope(data, meta: dict | None = None, **meta_kwargs) -> dict:
    """Wrap ``data`` in the shared ``{"data", "meta"}`` envelope.

    ``meta`` may be a full meta dict (missing keys are filled with
    defaults) or omitted, in which case ``meta_kwargs`` are passed
    to :func:`build_meta`. Extra keys in ``meta`` are preserved —
    endpoints may add fields (e.g. ``coingecko_budget``) without
    changing this module.
    """
    if meta is None:
        meta = build_meta(**meta_kwargs)
    else:
        merged = build_meta(**meta_kwargs)
        merged.update({k: v for k, v in meta.items() if v is not None})
        # Preserve explicitly-passed extra keys verbatim.
        for key, value in meta.items():
            if key not in _META_KEYS:
                merged[key] = value
        meta = merged
    return {"data": data, "meta": meta}
