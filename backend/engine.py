"""Engine wiring: run the shared intelligence engine for the API.

The backend WRAPS :func:`tailproof.service.check_mint` — it never
reimplements the pipeline. One investigation run builds fresh
provider clients (CoinGecko via the registered helper or
``COINGECKO_API_KEY``, public Solana RPC), runs the engine against
a write-once :class:`EvidenceStore`, and returns the investigation
record fields. CoinGecko calls for the run are measured from the
client's own local accounting (before/after snapshot on the same
client instance, so retries are counted too).

``get_coingecko_usage_live`` reads the monthly total from CoinGecko
``/key`` (the server-side count, which covers every consumer of the
shared key — not just this process). It is cached for 60 seconds so
a health-check loop does not burn a call per probe; the cache is
deliberately short so the number stays live. When the lookup fails
the caller reports CoinGecko as unavailable — never a faked number.
"""

from __future__ import annotations

import json
import logging
import threading
import time

from tailproof.config.client import load_config
from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.solana_rpc.client import SolanaRpcClient
from tailproof.service import check_mint

from .config import BackendConfig

__all__ = ["get_coingecko_usage_live", "run_investigation"]

logger = logging.getLogger("tailproof.backend")

_COINGECKO_LIMIT = 500_000
_KEY_CACHE_TTL_S = 60.0
_key_cache_lock = threading.Lock()
_key_cache: dict = {"at": 0.0, "value": None}


def get_coingecko_usage_live(config: BackendConfig) -> dict | None:
    """Live CoinGecko monthly usage, or None when it cannot be read.

    Returns ``{"used": int, "limit": 500000}``. ``None`` means the
    client could not be built or ``/key`` failed — the caller must
    report CoinGecko as unavailable, never substitute a number.
    """
    now = time.monotonic()
    with _key_cache_lock:
        if (
            _key_cache["value"] is not None
            and now - _key_cache["at"] < _KEY_CACHE_TTL_S
        ):
            return dict(_key_cache["value"])
    try:
        cfg = load_config()
        client = build_client(accounting_path=config.accounting_path)
        info = client.key_info()
        used = info.get("current_total_monthly_calls")
        limit = info.get("monthly_call_credit") or _COINGECKO_LIMIT
        if not isinstance(used, int):
            return None
        value = {"used": used, "limit": int(limit)}
    except Exception:
        return None
    with _key_cache_lock:
        _key_cache["at"] = now
        _key_cache["value"] = dict(value)
    return value


def run_investigation(
    mint: str,
    pool: str | None,
    config: BackendConfig,
) -> dict:
    """Run one investigation through the shared engine.

    Returns the investigation record fields (status ``completed``,
    verdict, report Markdown + JSON, evidence entries, CoinGecko
    calls this run). Raises ``ValueError`` for caller-input errors
    (unknown or unmeasurable requested pool) and propagates engine
    failures — the caller marks the investigation ``failed``.
    The mint is validated by the API layer before this is called.
    """
    cfg = load_config()
    cg = build_client(accounting_path=config.accounting_path)
    rpc = SolanaRpcClient(cfg.solana_rpc_url)
    store = EvidenceStore(config.evidence_dir)
    before = cg.usage_summary()["total_calls"]
    def _progress(message: str) -> None:
        # Stage lines for the server log. The engine emits no stage
        # logging of its own, and the backend previously passed no
        # progress callback, so a stalled run was undiagnosable from
        # logs alone (P0, 3 Dec 2026: the hung investigation's last
        # reached stage is unknowable). Each line carries the mint
        # so a future stall can be traced to its last stage.
        logger.info(json.dumps({
            "event": "investigation_progress",
            "mint": mint,
            "stage": message,
        }))

    # Market checkpoint resume (Phase C, C1): checkpoints live in a
    # `checkpoints/` sibling of the evidence store, on the same
    # Railway volume, so windowed market fetches survive restarts
    # and complete across checks. They are mutable working state,
    # not write-once evidence — the EvidenceStore never manages
    # them.
    outcome = check_mint(
        mint, coingecko=cg, rpc=rpc, store=store, pool=pool,
        market_checkpoint_dir=config.evidence_dir.parent / "checkpoints",
        progress=_progress,
    )
    calls_this_run = cg.usage_summary()["total_calls"] - before
    report = outcome.report
    assert report is not None  # the engine always stores a report
    selected = outcome.selected_pool
    return {
        "status": "completed",
        "pool": getattr(selected, "address", None) or pool,
        "verdict": report.verdict,
        "verdict_reason": report.verdict_reason,
        "report_markdown": report.markdown,
        "report": report.data,
        "evidence_entries": list(outcome.evidence_entries),
        "coingecko_calls_this_run": calls_this_run,
        "error": None,
    }
