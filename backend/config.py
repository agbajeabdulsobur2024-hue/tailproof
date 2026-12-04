"""Backend configuration — environment variables only, no secrets in code.

Env vars (see ``backend/README.md`` for the full list):
``FRONTEND_ORIGIN``, ``PORT``, ``DATABASE_URL``, ``SOLANA_RPC_URL``,
``TAILPROOF_ACCOUNTING_PATH``, ``TAILPROOF_EVIDENCE_DIR``,
``LLM_PROVIDER`` / ``LLM_API_KEY`` (read by Track E's provider code,
not here), ``COINGECKO_API_KEY`` (read by the engine's config),
``TAILPROOF_ENV`` (``development`` default, ``production``),
``TAILPROOF_HEALTH_LIVE_USAGE`` (``1`` re-enables a live CoinGecko
``/key`` read from ``/health``; default off — see below).
``TELEGRAM_BOT_TOKEN`` (read by the Telegram worker, not here —
only its configured-boolean is recorded, same pattern as
``llm_provider_configured``; the value is never logged or printed).

Production guard (D-30): when ``TAILPROOF_ENV=production``,
``DATABASE_URL`` is mandatory and the store is verified against
live PostgreSQL at startup — the application must fail startup
rather than silently fall back to MemoryStore. Development and
tests keep deliberate MemoryStore use.

``/health`` no-live-cost mode (E2, 3 Dec 2026): by default
``/health`` never triggers a live CoinGecko ``/key`` call — it
reports usage only from the existing usage cache, or
``unavailable`` when no fresh cached value exists. Set
``TAILPROOF_HEALTH_LIVE_USAGE=1`` to re-enable the live read
when the founder explicitly wants it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]

_ENVIRONMENTS = ("development", "production")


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
    # Provider name from LLM_PROVIDER ("" when unset). Kept
    # separate from the boolean so startup logging can name the
    # configured provider without ever touching a key value.
    llm_provider: str = ""
    # Default keeps every existing construction valid; production is
    # opt-in via TAILPROOF_ENV so local dev and tests stay on
    # deliberate MemoryStore unless they ask for the guard.
    environment: str = "development"
    # /health no-live-cost mode (E2): False (default) means /health
    # never triggers a live CoinGecko /key call — usage comes from
    # the existing cache or reports unavailable. True re-enables
    # the live read (TAILPROOF_HEALTH_LIVE_USAGE=1).
    health_live_usage: bool = False
    # Telegram bot token presence only (boolean, same pattern as
    # llm_provider_configured). The token value itself is never
    # stored on this config, never logged, never printed.
    telegram_bot_token_configured: bool = False

    @property
    def require_postgres(self) -> bool:
        """True only in production: DATABASE_URL is mandatory there."""
        return self.environment == "production"


def load_backend_config() -> BackendConfig:
    """Build configuration from the environment."""
    accounting = os.environ.get("TAILPROOF_ACCOUNTING_PATH")
    evidence = os.environ.get("TAILPROOF_EVIDENCE_DIR")
    environment = os.environ.get("TAILPROOF_ENV", "development")
    if environment not in _ENVIRONMENTS:
        raise ValueError(
            f"invalid TAILPROOF_ENV {environment!r}: expected one of "
            f"{', '.join(_ENVIRONMENTS)}"
        )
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
        # Provider-specific keys count too: the live Railway config
        # sets GEMINI_API_KEY only. Resolution order lives in
        # tailproof.ai.providers.get_provider_chain; this flag is
        # the startup-logging signal (name + boolean, never a key).
        # A bare LLM_API_KEY with no LLM_PROVIDER and no
        # provider-specific key configures nothing (it selects no
        # provider), matching get_provider_chain.
        llm_provider_configured=bool(
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GROQ_API_KEY")
            or os.environ.get("OPENROUTER_API_KEY")
            or (
                os.environ.get("LLM_PROVIDER")
                and os.environ.get("LLM_API_KEY")
            )
        ),
        llm_provider=os.environ.get("LLM_PROVIDER", "").strip().lower(),
        environment=environment,
        health_live_usage=os.environ.get("TAILPROOF_HEALTH_LIVE_USAGE") == "1",
        telegram_bot_token_configured="TELEGRAM_BOT_TOKEN" in os.environ,
    )
