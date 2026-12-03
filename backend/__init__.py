"""Tailproof FastAPI backend (Track C, P0 web build).

Wraps the shared intelligence engine (``tailproof.service.check_mint``)
— it never reimplements the investigation pipeline. The engine stays
stdlib-only; this app is a separate FastAPI application with its own
``requirements.txt``.

Importing this package makes the repo's ``src/`` importable so the
app can run from the repo root (``uvicorn backend.main:app``) without
the caller setting PYTHONPATH.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

__all__ = ["__version__"]

__version__ = "0.1.0"
