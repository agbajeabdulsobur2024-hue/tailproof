"""Pytest path setup for the Phase E Tier 1 unit tests: repo root
(``backend/``) plus ``src/`` (the engine) must both be importable.
Mirrors ``tests/backend/conftest.py``.
"""

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
