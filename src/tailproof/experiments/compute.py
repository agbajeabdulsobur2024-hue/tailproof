"""Deterministic computation helpers.

Reproducibility primitives shared by the runner and any future
experiment code:

- canonical JSON serialisation (sorted keys, fixed separators) so the
  same object always hashes the same way;
- sha256 helpers for bytes, objects, and files;
- seeded randomness — every stochastic step takes an explicit seed
  (the manifest's cluster-bootstrap seed is 20261202; the trade-count
  survey's random draw used the same seed);
- small deterministic statistics (median / IQR) used for lead-time
  reporting (manifest §4: lead time reported as median and IQR).
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

__all__ = [
    "DEFAULT_BOOTSTRAP_SEED",
    "canonical_json",
    "sha256_bytes",
    "sha256_object",
    "sha256_file",
    "seeded_random",
    "median",
    "interquartile_range",
    "median_iqr",
]

DEFAULT_BOOTSTRAP_SEED = 20261202


def canonical_json(obj) -> bytes:
    """Deterministic JSON encoding: sorted keys, compact separators."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_object(obj) -> str:
    return sha256_bytes(canonical_json(obj))


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seeded_random(seed: int) -> random.Random:
    """A ``random.Random`` pinned to an explicit seed.

    Callers must pass the seed from the manifest (or a recorded run
    record), never ``random`` module globals or wall-clock seeds.
    """
    if not isinstance(seed, int):
        raise ValueError(f"seed must be an integer, got {seed!r}")
    return random.Random(seed)


def median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _percentile(ordered: list[float], pct: float) -> float:
    if not ordered:
        raise ValueError("percentile of empty list")
    if len(ordered) == 1:
        return float(ordered[0])
    rank = pct * (len(ordered) - 1)
    low = int(rank)
    frac = rank - low
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] * (1 - frac) + ordered[high] * frac


def interquartile_range(values: list[float]) -> tuple[float, float] | None:
    """(Q1, Q3) via linear interpolation; None for empty input."""
    if not values:
        return None
    ordered = sorted(values)
    return (_percentile(ordered, 0.25), _percentile(ordered, 0.75))


def median_iqr(values: list[float]) -> dict:
    """Lead-time summary: median and IQR (manifest §4)."""
    iqr = interquartile_range(values)
    return {
        "n": len(values),
        "median": median(values),
        "q1": iqr[0] if iqr else None,
        "q3": iqr[1] if iqr else None,
    }
