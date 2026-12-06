"""Isolated import of Track D's ``seed_job`` (test helper, not a test).

``seed_job`` (``~/workspace/tailproof-terminal-plan/seed_job.py``)
inserts the stale ``tailproof-product-ux`` worktree — and its ``src/``
— at ``sys.path[0]`` on import. That ``src/`` holds a stale
``tailproof`` package (commit b625ccb) with no
``tailproof.ai.interpreter``, so any later ``import tailproof...`` in
the same process resolves to the stale package and raises
``ModuleNotFoundError``. This only shows when the live tests run as a
small subset: in the full suite ``tailproof`` is already imported (and
cached in ``sys.modules``) before ``seed_job`` is first imported, so
the shadowing never bites.

``build_job_record`` only reads absolute-path JSON/MD evidence files,
so it does not need the inserted paths. This helper snapshots
``sys.path``, imports ``seed_job``, and restores ``sys.path`` exactly,
so the pollution never leaks into the importing test process.
"""

from __future__ import annotations

import sys
from pathlib import Path

_TERMINAL_PLAN = str(Path.home() / "workspace" / "tailproof-terminal-plan")


def seed_job_record() -> dict:
    """The documented JOB investigation record, via an isolated import.

    Returns exactly what ``seed_job.build_job_record()`` returns, with
    ``sys.path`` left exactly as it was before the call.
    """
    saved_path = list(sys.path)
    try:
        if _TERMINAL_PLAN not in sys.path:
            sys.path.insert(0, _TERMINAL_PLAN)
        from seed_job import build_job_record
    finally:
        sys.path[:] = saved_path
    return build_job_record()
