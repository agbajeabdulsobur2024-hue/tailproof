"""run_investigation forwards the engine's stage lines to the server log.

The engine emits no stage logging of its own; the backend
previously passed no ``progress`` callback, so a stalled run was
undiagnosable from logs alone (P0, 3 Dec 2026). These tests prove
the wiring with a stubbed engine — they do not run the live
pipeline (see test_live_engine.py, gated behind
TAILPROOF_LIVE_TEST=1).
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import backend.engine as engine_mod
from test_api import _test_config

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def _stub_engine(monkeypatch, progress_lines):
    def _fake_check_mint(
        mint, *, coingecko, rpc, store, pool, progress,
        market_checkpoint_dir=None, geckoterminal=None,
        jupiter=None,
        jupiter_tokens=None,
        creator_checkpoint_dir=None, prior_creator_record=None,
        prior_census_record=None,
                         prior_owner_scan_record=None,
                         prior_trace_record=None,
                         prior_pool_creations_record=None,
                         prior_originality_record=None,
    ):
        assert callable(progress), "progress callback must be passed"
        assert market_checkpoint_dir is not None, (
            "C1 checkpoint dir must be passed through"
        )
        assert creator_checkpoint_dir is not None, (
            "creator checkpoint dir must be passed through"
        )
        # Route 3: the engine passes a real GeckoTerminal client on
        # the non-blocked path (zero CoinGecko cost cross-check).
        assert geckoterminal is not None
        # Insight 04: the engine passes a real Jupiter client on
        # the non-blocked path (keyless exit-quote simulation).
        assert jupiter is not None
        for line in progress_lines:
            progress(line)
        return SimpleNamespace(
            report=SimpleNamespace(
                verdict="Checks run.",
                verdict_reason="reason",
                markdown="# report",
                data={"mint": mint},
            ),
            selected_pool=SimpleNamespace(address="PoolAddr111111111111"),
            evidence_entries=[],
            # run_investigation propagates the engine's own status
            # (BEI-2026-12-04-01): the stub must carry it, plus the
            # report file refs, like a real CheckOutcome.
            status="completed",
            exit_code=0,
            report_entries=[],
        )

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)
    monkeypatch.setattr(
        engine_mod,
        "load_config",
        lambda: SimpleNamespace(solana_rpc_url="https://example.invalid"),
    )
    monkeypatch.setattr(
        engine_mod,
        "build_client",
        lambda **kw: SimpleNamespace(
            usage_summary=lambda: {"total_calls": 0}
        ),
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: SimpleNamespace()
    )
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", lambda d: SimpleNamespace()
    )


def test_run_investigation_logs_engine_progress(
    tmp_path, monkeypatch, caplog
):
    """Each engine stage line reaches the server log with the mint."""
    caplog.set_level(logging.INFO, logger="tailproof.backend")
    _stub_engine(monkeypatch, [
        "Resolving identity and discovering pools for test",
        "Selected pool PoolAddr111111111111",
    ])
    result = engine_mod.run_investigation(
        JOB_MINT, None, _test_config(tmp_path)
    )
    assert result["status"] == "completed"
    assert "investigation_progress" in caplog.text
    assert "Resolving identity" in caplog.text
    assert "Selected pool" in caplog.text
    assert JOB_MINT in caplog.text
