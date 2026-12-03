"""Backend configuration — environment variables only, no secrets in code.

Env vars (see ``backend/README.md`` for the full list):
``FRONTEND_ORIGIN``, ``PORT``, ``DATABASE_URL``, ``SOLANA_RPC_URL``,
``TAILPROOF_ACCOUNTING_PATH``, ``TAILPROOF_EVIDENCE_DIR``,
``LLM_PROVIDER`` / ``LLM_API_KEY`` (read by Track E's provider code,
not here), ``COINGECKO_API_KEY`` (read by the engine's config).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class BackendConfig:
    """Resolved backend configuration (secret values never logged)."""

    frontend_origin: str
    port: int
    database_url: str | None
    solana_rpc_url: str
    accounting_path: Path | None
    evidence_dir: Path
    coingecko_key_configured: bool
    llm_provider_configured: bool


def load_backend_config() -> BackendConfig:
    """Build configuration from the environment."""
    accounting = os.environ.get("TAILPROOF_ACCOUNTING_PATH")
    evidence = os.environ.get("TAILPROOF_EVIDENCE_DIR")
    return BackendConfig(
        frontend_origin=os.environ.get(
            "FRONTEND_ORIGIN", "http://localhost:3000"
        ),
        port=int(os.environ.get("PORT", "8000")),
        database_url=os.environ.get("DATABASE_URL") or None,
        solana_rpc_url=os.environ.get(
            "SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"
        ),
        accounting_path=Path(accounting) if accounting else None,
        evidence_dir=(
            Path(evidence) if evidence else _REPO_ROOT / "evidence" / "checks"
        ),
        coingecko_key_configured="COINGECKO_API_KEY" in os.environ,
        llm_provider_configured=bool(
            os.environ.get("LLM_PROVIDER")
            and os.environ.get("LLM_API_KEY")
        ),
    )
