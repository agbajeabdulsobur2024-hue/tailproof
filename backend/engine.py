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
import os
import threading
import time

from tailproof.config.client import load_config
from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.solana_rpc.client import SolanaRpcClient
from tailproof.service import check_mint

from .config import BackendConfig

__all__ = [
    "CoinGeckoFrozenError",
    "get_coingecko_usage_live",
    "live_coingecko_allowed",
    "run_investigation",
]

logger = logging.getLogger("tailproof.backend")

# CoinGecko freeze (BEI-2026-12-04-01; founder directive 4 Dec 2026).
# Live CoinGecko calls are refused by default. A run may proceed
# only when TAILPROOF_ALLOW_LIVE_COINGECKO=1 is explicitly set —
# lifting the freeze is a founder-authorised deployment change, not
# a code default. The guard sits here, before any client is built,
# so every engine entry point (API, assistant tool, CLI caller of
# run_investigation) is covered by the same check; the check raises
# before load_config/build_client, so a frozen attempt spends zero
# calls and touches no provider.
_ALLOW_LIVE_COINGECKO_ENV = "TAILPROOF_ALLOW_LIVE_COINGECKO"

#: Plain-language kind carried when a run is refused while frozen.
#: The API maps this exact exception to a plain-language record
#: error (see backend/main.py _plain_investigation_error); the
#: raw string never reaches the user.
COINGECKO_FROZEN_MESSAGE = (
    "Live investigations are paused while CoinGecko access is "
    "frozen. Past investigations and their reports are still "
    "available."
)


class CoinGeckoFrozenError(RuntimeError):
    """Raised when a live investigation is attempted while frozen."""


def live_coingecko_allowed() -> bool:
    """True only when live CoinGecko calls are explicitly allowed."""
    return os.environ.get(_ALLOW_LIVE_COINGECKO_ENV) == "1"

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

    Returns the investigation record fields (status ``completed``
    or ``could_not_run``, verdict, report Markdown + JSON, evidence
    entries, CoinGecko calls this run). Raises ``ValueError`` for
    caller-input errors (unknown or unmeasurable requested pool),
    ``CoinGeckoFrozenError`` when live CoinGecko access is frozen,
    and propagates engine failures — the caller marks the
    investigation ``failed``. The mint is validated by the API
    layer before this is called.
    """
    # Freeze guard (BEI-2026-12-04-01): before any client is built.
    if not live_coingecko_allowed():
        raise CoinGeckoFrozenError(COINGECKO_FROZEN_MESSAGE)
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
        # Propagate the engine's own status (BEI-2026-12-04-01):
        # pool-discovery failure returns "could_not_run" from
        # check_mint; hardcoding "completed" here used to report
        # a check that could not run as completed. The record
        # still carries the report (the engine writes one even
        # when it could not run), so callers can show it.
        "status": outcome.status,
        "exit_code": outcome.exit_code,
        "pool": getattr(selected, "address", None) or pool,
        "verdict": report.verdict,
        "verdict_reason": report.verdict_reason,
        "report_markdown": report.markdown,
        "report": report.data,
        "evidence_entries": list(outcome.evidence_entries),
        # Report file refs (BEI-2026-12-04-01): store_report's
        # md+json entries used to stop at the evidence-dir ledger
        # and never reach the stored record, so the record's
        # evidence pointed at files with no reverse lookup. The
        # record now carries them (filename, sha256, timestamp).
        "report_entries": (
            list(outcome.report_entries)
            if outcome.report_entries is not None
            else []
        ),
        "coingecko_calls_this_run": calls_this_run,
        "error": None,
    }
