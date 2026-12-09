"""Raw-payload citations (insight 05).

The evidence ledger already exists: every investigation record
carries ``evidence_entries`` (filename, sha256, timestamp, label,
note) and the write-once :class:`EvidenceStore` holds the raw
payload files. What was missing was the *clickable* citation:
a citation that resolves a claim's evidence ref to the stored
payload, shows the endpoint URL, the UTC timestamp, a raw JSON
excerpt and the payload hash, and opens the raw payload.

This module is NEW — it does not rebuild the ledger and does not
change how evidence is stored. It adds:

- :func:`parse_evidence_ref` — ``"evidence <file> sha256 <hash>"``
  strings (the form findings and observations carry) to
  ``(filename, sha256)``.
- :func:`resolve_citations` — every evidence entry and every
  evidence ref in a record's report resolved to a citation. A
  ref with no stored payload is reported with status
  ``"missing"`` — never silently dropped.
- :func:`build_citation` — one citation's display model:
  endpoint URL (from the payload JSON's ``endpoint`` key, else
  from the entry note, else absent with the retrieval method
  named in ``source``), UTC timestamp, payload hash, raw JSON
  excerpt, size.
- :func:`read_payload` — traversal-guarded raw-payload read with
  sha256 verification against the ledger entry.
- :func:`build_evidence_router` — the FastAPI router serving
  ``GET /api/investigations/{id}/citations`` and
  ``GET /api/investigations/{id}/evidence/{filename}``.

WIRING (deferred — see IMPLEMENT_REPORT.md): ``backend/main.py``
is owned by the in-flight judge-path lane, so this lane does not
edit it. Wiring is two lines in the app factory::

    from backend.evidence_payload import build_evidence_router
    app.include_router(build_evidence_router(store, config.evidence_dir))

The router is tested standalone (mounted on a fresh FastAPI app
in ``tests/backend/test_evidence_payload.py``) so the deferred
wiring is the only untested step.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Response

__all__ = [
    "parse_evidence_ref",
    "collect_ref_strings",
    "resolve_citations",
    "build_citation",
    "read_payload",
    "build_evidence_router",
    "extract_endpoint_url",
    "excerpt_json",
]

_REF_RE = re.compile(
    r"evidence\s+(\S+)\s+sha256\s+([0-9a-fA-F]{64})"
)

_ENDPOINT_IN_NOTE_RE = re.compile(r"endpoint\s+(https?://\S+)", re.IGNORECASE)

_EXCERPT_CHARS = 600

_RPC_METHODS = (
    "getSignaturesForAddress",
    "getTransaction",
    "getProgramAccounts",
    "getAccountInfo",
    "getTokenLargestAccounts",
    "getTokenSupply",
)


def parse_evidence_ref(ref: str) -> tuple[str, str] | None:
    """``(filename, sha256)`` from an evidence-ref string, else None.

    The ref form is the one the report writes (report.py §8):
    ``"evidence <filename> sha256 <hash>"``. Other ref forms
    (``"boundary tx <hash>"``, ``"pool <address>"``) are not
    payload citations and return None.
    """
    if not isinstance(ref, str):
        return None
    match = _REF_RE.search(ref)
    if match is None:
        return None
    return match.group(1), match.group(2)


def collect_ref_strings(record: dict) -> list[str]:
    """Every evidence-ref string in a record's report, in order.

    Findings, liquidity observations, and the WS3 classification
    claims, when present. Duplicates are kept here — resolution
    dedupes by filename.
    """
    report = (record or {}).get("report") or {}
    refs: list[str] = []
    for finding in report.get("findings") or []:
        if isinstance(finding, dict):
            refs.extend(finding.get("evidence_refs") or [])
    for obs in report.get("liquidity_observations") or []:
        if isinstance(obs, dict):
            refs.extend(obs.get("evidence_refs") or [])
    classification = (record or {}).get("classification") or {}
    for claim in classification.get("claims") or []:
        if isinstance(claim, dict):
            refs.extend(claim.get("evidence_refs") or [])
    return [r for r in refs if isinstance(r, str)]


def extract_endpoint_url(payload_text: str, note: str | None) -> str | None:
    """The endpoint URL behind a payload, when one is recorded.

    CoinGecko artifacts store their endpoint in the payload JSON
    itself (``"endpoint"`` key); the identity artifact's note also
    carries it. Returns None when neither carries a URL — the
    citation then names the retrieval method in ``source``
    instead of inventing a URL.
    """
    try:
        payload = json.loads(payload_text)
    except (ValueError, TypeError):
        payload = None
    if isinstance(payload, dict):
        endpoint = payload.get("endpoint")
        if isinstance(endpoint, str) and endpoint.startswith("http"):
            return endpoint
    if note:
        match = _ENDPOINT_IN_NOTE_RE.search(note)
        if match:
            return match.group(1).rstrip(").,")
    return None


def payload_source(payload_text: str, entry: dict) -> str:
    """Human-readable retrieval method for a payload, no invention.

    The note names the method for on-chain artifacts
    (``getSignaturesForAddress``, ``getProgramAccounts`` …); the
    label is the fallback. Never claims a source the record does
    not state.
    """
    note = entry.get("note") or ""
    for method in _RPC_METHODS:
        if method in note or method in (payload_text or "")[:200]:
            return f"Solana RPC {method}"
    if (entry.get("label") or "").startswith("coingecko"):
        return "CoinGecko"
    return entry.get("label") or "stored evidence file"


def excerpt_json(payload_text: str, limit: int = _EXCERPT_CHARS) -> dict:
    """A raw JSON excerpt: the first ``limit`` chars, honestly cut.

    Returns ``{"text", "truncated", "total_chars"}``. The excerpt
    is a prefix of the stored bytes — never reformatted, never
    summarised — so what the reader sees is literally the start
    of the payload.
    """
    text = payload_text or ""
    if len(text) <= limit:
        return {"text": text, "truncated": False, "total_chars": len(text)}
    return {
        "text": text[:limit],
        "truncated": True,
        "total_chars": len(text),
    }


def build_citation(entry: dict, payload_bytes: bytes | None) -> dict:
    """One citation's display model from a ledger entry.

    ``payload_bytes`` is None when the file is absent on this host
    (entry in the record, file not on disk): the citation is still
    returned, with status ``"missing_file"`` and no excerpt — the
    gap is reported, never dropped. A sha256 mismatch between the
    file and the ledger entry is status ``"hash_mismatch"`` and
    the bytes are never presented as the ledgered payload.
    """
    filename = entry.get("filename") or "?"
    expected = (entry.get("sha256") or "").lower()
    citation: dict[str, Any] = {
        "filename": filename,
        "sha256": entry.get("sha256"),
        "timestamp_utc": entry.get("timestamp_utc"),
        "label": entry.get("label"),
        "note": entry.get("note"),
        "size_bytes": entry.get("size_bytes"),
        "endpoint_url": None,
        "source": entry.get("label") or "stored evidence file",
        "excerpt": None,
        "status": "resolved",
        "reason": None,
    }
    if payload_bytes is None:
        citation["status"] = "missing_file"
        citation["reason"] = (
            "The record lists this evidence file, but the file is "
            "not present in the evidence store on this host."
        )
        return citation
    actual = hashlib.sha256(payload_bytes).hexdigest()
    if expected and actual != expected:
        citation["status"] = "hash_mismatch"
        citation["reason"] = (
            "The stored file's sha256 does not match the ledger "
            "entry; the file is not presented as the ledgered payload."
        )
        return citation
    try:
        payload_text = payload_bytes.decode("utf-8")
    except UnicodeDecodeError:
        payload_text = payload_bytes.decode("utf-8", errors="replace")
    citation["endpoint_url"] = extract_endpoint_url(
        payload_text, entry.get("note")
    )
    citation["source"] = payload_source(payload_text, entry)
    citation["excerpt"] = excerpt_json(payload_text)
    citation["size_bytes"] = len(payload_bytes)
    return citation


def _safe_filename(filename: str) -> str:
    """A bare filename, or raise ValueError (traversal guard)."""
    if not isinstance(filename, str) or not filename:
        raise ValueError("empty evidence filename")
    if filename != Path(filename).name or "/" in filename or "\\" in filename:
        raise ValueError(f"evidence filename must be a bare name: {filename!r}")
    return filename


def read_payload(
    evidence_dir: str | Path, filename: str, expected_sha256: str | None = None
) -> bytes:
    """Raw payload bytes for a ledgered filename.

    Raises FileNotFoundError when the file is absent and ValueError
    on a sha256 mismatch (when ``expected_sha256`` is given) or on
    a non-bare filename. Never returns bytes whose hash disagrees
    with the ledger.
    """
    name = _safe_filename(filename)
    path = Path(evidence_dir) / name
    if not path.is_file():
        raise FileNotFoundError(f"no stored evidence file: {name}")
    data = path.read_bytes()
    if expected_sha256:
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256.lower():
            raise ValueError(
                f"sha256 mismatch for {name}: ledger {expected_sha256}, "
                f"file {actual}"
            )
    return data


def resolve_citations(record: dict, evidence_dir: str | Path) -> list[dict]:
    """Every citation for a record, resolved or reported missing.

    Sources, in order: the record's ``evidence_entries`` (one
    citation each), then every evidence ref in the report that
    names a file the entries do not list (status ``"missing"`` —
    a claim resting on a payload that was never stored). Deduped
    by filename. A claim whose ref has no payload is listed with
    its reason; it is never silently dropped.
    """
    entries = {
        e.get("filename"): e
        for e in (record or {}).get("evidence_entries") or []
        if isinstance(e, dict) and e.get("filename")
    }
    citations: list[dict] = []
    seen: set[str] = set()
    for filename, entry in entries.items():
        try:
            payload = read_payload(evidence_dir, filename)
        except (FileNotFoundError, ValueError, OSError):
            payload = None
        citations.append(build_citation(entry, payload))
        seen.add(filename)
    for ref in collect_ref_strings(record):
        parsed = parse_evidence_ref(ref)
        if parsed is None:
            continue
        filename, sha256 = parsed
        if filename in seen:
            continue
        seen.add(filename)
        citations.append(
            {
                "filename": filename,
                "sha256": sha256,
                "timestamp_utc": None,
                "label": None,
                "note": None,
                "size_bytes": None,
                "endpoint_url": None,
                "source": None,
                "excerpt": None,
                "status": "missing",
                "reason": (
                    "A claim in this report cites this payload "
                    f"({ref}), but no stored evidence file with "
                    "this name is in the record."
                ),
                "ref": ref,
            }
        )
    return citations


# ---------------------------------------------------------------------------
# Router (wiring deferred — see module docstring)
# ---------------------------------------------------------------------------

def build_evidence_router(store, evidence_dir: str | Path) -> APIRouter:
    """FastAPI router for raw-payload citations.

    ``store`` is the investigation store (``get_investigation``);
    ``evidence_dir`` is the write-once evidence root. Access
    mirrors ``GET /api/investigations/{id}`` — the same record,
    no wider surface.
    """
    router = APIRouter()

    def _record_or_404(investigation_id: str) -> dict:
        try:
            record = store.get_investigation(investigation_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise HTTPException(
                status_code=503,
                detail="The investigation store is unavailable right now.",
            ) from exc
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"unknown investigation: {investigation_id}",
            )
        return record

    @router.get("/api/investigations/{investigation_id}/citations")
    def get_citations(investigation_id: str) -> list[dict]:
        record = _record_or_404(investigation_id)
        return resolve_citations(record, evidence_dir)

    @router.get("/api/investigations/{investigation_id}/evidence/{filename}")
    def get_raw_payload(investigation_id: str, filename: str) -> Response:
        record = _record_or_404(investigation_id)
        entries = {
            e.get("filename"): e
            for e in (record.get("evidence_entries") or [])
            if isinstance(e, dict) and e.get("filename")
        }
        try:
            name = _safe_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        entry = entries.get(name)
        if entry is None:
            # Only files this investigation's record lists are
            # served under its id — another investigation's file
            # is not reachable by guessing its name here.
            raise HTTPException(
                status_code=404,
                detail=f"no stored evidence file for this investigation: {name}",
            )
        try:
            data = read_payload(
                evidence_dir,
                name,
                expected_sha256=entry.get("sha256"),
            )
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404, detail=f"no stored evidence file: {name}"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        headers = {}
        if entry is not None:
            if entry.get("sha256"):
                headers["X-Tailproof-Sha256"] = str(entry["sha256"])
            if entry.get("timestamp_utc"):
                headers["X-Tailproof-Stored-At"] = str(entry["timestamp_utc"])
        return Response(
            content=data,
            media_type="application/json",
            headers=headers,
        )

    return router
