"""Regression: importing Track D's ``seed_job`` must not shadow the repo.

``seed_job`` (``~/workspace/tailproof-terminal-plan/seed_job.py``)
inserts the stale ``tailproof-product-ux`` worktree — and its ``src/``
— at ``sys.path[0]`` on import. That ``src/`` holds a stale
``tailproof`` package (commit b625ccb) with no
``tailproof.ai.interpreter``, so any later ``import tailproof...`` in
the same process (e.g. ``backend.main`` importing
``backend.assistant``) resolves to the stale package and raises
``ModuleNotFoundError: No module named 'tailproof.ai.interpreter'``.

This only showed when the live tests ran as a small subset: in the
full suite ``tailproof`` is already imported (and cached in
``sys.modules``) before ``seed_job`` is first imported, so the
shadowing never bites. These tests need no database — they exercise
the import isolation only — so they are NOT live-gated.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SEED_JOB = Path.home() / "workspace" / "tailproof-terminal-plan" / "seed_job.py"
_REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(
    not _SEED_JOB.is_file(),
    reason="tailproof-terminal-plan/seed_job.py absent (external seed source)",
)


def _first_tailproof_package_on_path() -> Path | None:
    """First ``tailproof`` package ``sys.path`` would resolve to."""
    for entry in sys.path:
        if not entry:
            continue
        pkg = Path(entry) / "tailproof"
        if (pkg / "__init__.py").is_file() or pkg.is_dir():
            return pkg
    return None


def test_seed_job_record_leaves_sys_path_clean():
    """The isolated seed import must not leave stale paths behind."""
    from tests._seed_job_isolated import seed_job_record

    record = seed_job_record()
    assert record["investigation_id"] == "aa440eb7c9ec487884b20011717af3f9"
    assert record["status"] == "completed"

    # Only the product-ux paths are pollution: the terminal-plan entry
    # is benign (it holds no ``tailproof`` package) and is legitimately
    # added by the live test modules at collection time, so the helper
    # correctly leaves it in place.
    assert not any("tailproof-product-ux" in p for p in sys.path), (
        "seed_job import left the stale tailproof-product-ux path on "
        f"sys.path: {[p for p in sys.path if 'tailproof-product-ux' in p]}"
    )


def test_tailproof_package_resolves_to_repo_src_after_seed_import():
    """After the seed import, ``tailproof`` must resolve to the repo's src/."""
    from tests._seed_job_isolated import seed_job_record

    seed_job_record()

    pkg = _first_tailproof_package_on_path()
    assert pkg is not None, "no tailproof package found on sys.path"
    assert pkg.resolve().is_relative_to((_REPO_ROOT / "src").resolve()), (
        f"tailproof resolves to {pkg}, not the repo's src/tailproof — "
        "the stale tailproof-product-ux/src is shadowing it"
    )
    assert (pkg / "ai" / "interpreter.py").is_file(), (
        "resolved tailproof package has no ai/interpreter.py"
    )


def test_live_tests_do_not_import_seed_job_directly():
    """Guard: live tests must load the seed via the isolated helper.

    A direct ``from seed_job import ...`` in a live test file inserts
    the stale tailproof-product-ux/src at sys.path[0] and breaks any
    later ``import tailproof...`` when the live tests run as a small
    subset. This test fails on any code that reintroduces the direct
    import (including the pre-fix code) and passes once all sites use
    ``tests._seed_job_isolated.seed_job_record``. The check matches
    real import statements only (not mentions in comments/docstrings).
    """
    import re

    direct_import = re.compile(r"^\s*(?:from seed_job import|import seed_job)\b", re.M)
    for rel in (
        "tests/backend/test_store_live.py",
        "tests/integration/test_ws1_live_postgres.py",
    ):
        text = (_REPO_ROOT / rel).read_text()
        assert not direct_import.search(text), (
            f"{rel} imports seed_job directly — use "
            "tests._seed_job_isolated.seed_job_record instead"
        )
