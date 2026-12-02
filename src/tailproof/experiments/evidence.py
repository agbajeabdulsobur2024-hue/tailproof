"""Immutable raw evidence: a write-once evidence store.

Conventions (from the research workspace): every raw output is a
timestamped file, written once, never overwritten; a sha256 is
recorded in a manifest at write time; verification re-hashes and
reports mismatches.

:class:`EvidenceStore` enforces this:

- :meth:`store` writes ``<UTC timestamp>_<label><suffix>`` and refuses
  to overwrite an existing file (raises :class:`FileExistsError`).
  The sha256, size, timestamp and label are appended to an
  append-only ledger (``evidence_manifest.jsonl``) in the store root.
- :meth:`verify` re-hashes every ledger entry and reports mismatches,
  missing files, and files present in the directory but absent from
  the ledger.
- Timestamps use UTC (``YYYYMMDDTHHMMSSZ``); a same-second collision
  on the same label is a refusal, not a silent rename — the caller
  retries with a distinct label.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["EvidenceStore", "EvidenceEntry", "EvidenceVerification"]

LEDGER_NAME = "evidence_manifest.jsonl"


@dataclass(frozen=True)
class EvidenceEntry:
    filename: str
    sha256: str
    size_bytes: int
    timestamp_utc: str  # ISO 8601 UTC
    label: str
    note: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class EvidenceVerification:
    ok: bool
    checked: int
    mismatches: list[dict]  # entries whose re-hash differs or file missing
    unledgered_files: list[str]  # files in dir not in the ledger

    def as_dict(self) -> dict:
        return asdict(self)


class EvidenceStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.root / LEDGER_NAME

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def _ledger_entries(self) -> list[EvidenceEntry]:
        if not self.ledger_path.is_file():
            return []
        entries = []
        for line in self.ledger_path.read_text().splitlines():
            if line.strip():
                entries.append(EvidenceEntry(**json.loads(line)))
        return entries

    def store(self, data: bytes, label: str, suffix: str = ".json",
              note: str = "", timestamp: str | None = None) -> EvidenceEntry:
        """Write data once. Refuses to overwrite an existing file.

        ``label`` should be short, lowercase, hyphenated, and identify
        the content (e.g. ``coingecko-trades-range-job``). ``timestamp``
        is for tests/replays; production callers leave it unset so the
        current UTC time is used.
        """
        if not label or any(c in label for c in "/\\"):
            raise ValueError(f"invalid evidence label: {label!r}")
        if suffix and not suffix.startswith("."):
            raise ValueError(f"suffix must start with '.': {suffix!r}")
        ts = timestamp or self._timestamp()
        filename = f"{ts}_{label}{suffix}"
        target = self.root / filename
        if target.exists():
            raise FileExistsError(
                f"evidence file already exists, refusing to overwrite: {target}"
            )
        target.write_bytes(data)
        entry = EvidenceEntry(
            filename=filename,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            timestamp_utc=datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
            label=label,
            note=note,
        )
        with self.ledger_path.open("a") as fh:
            fh.write(json.dumps(entry.as_dict(), sort_keys=True) + "\n")
        return entry

    def verify(self) -> EvidenceVerification:
        """Re-hash every ledger entry; report mismatches and strays."""
        entries = self._ledger_entries()
        mismatches: list[dict] = []
        ledgered = set()
        for entry in entries:
            ledgered.add(entry.filename)
            path = self.root / entry.filename
            if not path.is_file():
                mismatches.append({"filename": entry.filename,
                                   "problem": "missing file"})
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != entry.sha256:
                mismatches.append({
                    "filename": entry.filename,
                    "problem": "sha256 mismatch",
                    "expected": entry.sha256,
                    "actual": actual,
                })
            if path.stat().st_size != entry.size_bytes:
                mismatches.append({
                    "filename": entry.filename,
                    "problem": "size mismatch",
                    "expected": entry.size_bytes,
                    "actual": path.stat().st_size,
                })
        unledgered = sorted(
            p.name for p in self.root.iterdir()
            if p.is_file() and p.name != LEDGER_NAME and p.name not in ledgered
        )
        return EvidenceVerification(
            ok=not mismatches and not unledgered,
            checked=len(entries),
            mismatches=mismatches,
            unledgered_files=unledgered,
        )
