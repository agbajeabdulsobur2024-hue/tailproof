"""Pytest path setup for the backend tests: repo root (``backend/``)
plus ``src/`` (the engine) must both be importable.
"""

import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


@pytest.fixture(autouse=True)
def _clear_coingecko_usage_cache():
    """Each backend test starts with an empty CoinGecko usage cache.

    Breaker enforcement (BRK-2026-12-04-01) reads the engine's
    usage cache; a fixture that seeds a known usage must not leak
    it into the next test (test_health_usage.py asserts the
    unknown state). Clearing after every test keeps each test's
    precondition explicit.
    """
    yield
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0
        _key_cache["failure_at"] = None
