"""Checkpoint-based resumption for paginated CoinGecko fetches.

After every page the caller persists ``cursor + window + counts`` to a
JSON state file. A later run with the same checkpoint path resumes
exactly from the saved cursor: pages already fetched are never
re-fetched, trades already seen are never double-counted, and the
volume sum continues from the saved subtotal.

The checkpoint holds counts and trade identifiers only — never keys
and never full response bodies.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class FetchCheckpoint:
    """State of one paginated ``trades/range`` fetch."""

    pool: str
    from_iso: str
    to_iso: str
    cursor: str | None = None
    pages_fetched: int = 0
    trades_seen: int = 0
    volume_usd: str = "0"  # Decimal serialised as string (exact)
    seen_tx_hashes: list[str] = field(default_factory=list)
    skipped_missing_volume: int = 0
    duplicates_seen: int = 0
    complete: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "FetchCheckpoint":
        return cls(
            pool=data["pool"],
            from_iso=data["from_iso"],
            to_iso=data["to_iso"],
            cursor=data.get("cursor"),
            pages_fetched=int(data.get("pages_fetched", 0)),
            trades_seen=int(data.get("trades_seen", 0)),
            volume_usd=str(data.get("volume_usd", "0")),
            seen_tx_hashes=list(data.get("seen_tx_hashes", [])),
            skipped_missing_volume=int(data.get("skipped_missing_volume", 0)),
            duplicates_seen=int(data.get("duplicates_seen", 0)),
            complete=bool(data.get("complete", False)),
        )


def save_checkpoint(path: str | Path, checkpoint: FetchCheckpoint) -> None:
    """Atomically write a checkpoint (write-temp-then-replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(checkpoint.to_dict(), indent=2))
    tmp.replace(path)


def load_checkpoint(path: str | Path) -> FetchCheckpoint | None:
    """Load a checkpoint, or ``None`` when no usable file exists."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        return FetchCheckpoint.from_dict(json.loads(path.read_text()))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
