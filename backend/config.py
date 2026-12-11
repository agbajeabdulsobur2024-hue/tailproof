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
``TAILPROOF_API_KEYS`` (WS6, decision 6: ``tenant_id:secret``
pairs, comma separated — the public API/MCP bearer keys; values
are never logged or printed) and ``TAILPROOF_PUBLIC_API_ENABLED``
(``1`` enables the authenticated public API/MCP surface; default
off — the surface stays denied until the founder approves the
authentication provider AND enables it).
``TAILPROOF_OIDC_ISSUER`` / ``TAILPROOF_OIDC_CLIENT_ID`` /
``TAILPROOF_OIDC_CLIENT_SECRET`` / ``TAILPROOF_OIDC_REDIRECT_URI``
(G55-B: standard OIDC login — Auth0 selected, FD-2026-12-05-01;
all optional; login is denied while any is unset) and
``TAILPROOF_LINK_SECRET`` (G55-B: HMAC secret for Telegram link
codes; linking is disabled while unset — deny by default).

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
from dataclasses import dataclass, field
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
    # WS6 public API/MCP authentication (decision 6). ``api_keys``
    # maps tenant_id -> bearer secret, parsed from
    # TAILPROOF_API_KEYS; the secrets are held in memory only and
    # never logged or printed (see backend/auth.py). The public
    # surface is disabled unless ``public_api_enabled`` is set —
    # a configured key alone never exposes anything.
    api_keys: dict = field(default_factory=dict, repr=False)
    public_api_enabled: bool = False
    # G55-B unified identity (FD-2026-12-05-01: Auth0 selected,
    # standard OIDC foundation). All optional: web login and
    # Telegram linking are denied while their configuration is
    # absent — an unconfigured provider never opens anything.
    # Secrets are held in memory only, never logged or printed.
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = field(default="", repr=False)
    oidc_redirect_uri: str = ""
    telegram_link_secret: str = field(default="", repr=False)

    @property
    def oidc_configured(self) -> bool:
        """True when every OIDC login setting is present.

        The client secret is required, not just issuer +
        client id + redirect URI: the secret is what the token
        exchange needs, so a deployment without it cannot log
        anyone in — and must report login as unconfigured (503
        at /api/auth/login) instead of failing later at the
        callback. Session-based public-API access additionally
        requires this to be true (see backend/auth.py), so
        removing the secret disables web access too.
        """
        return bool(
            self.oidc_issuer
            and self.oidc_client_id
            and self.oidc_client_secret
            and self.oidc_redirect_uri
        )

    @property
    def telegram_linking_configured(self) -> bool:
        """True when Telegram link codes can be issued/verified."""
        return bool(self.telegram_link_secret)

    @property
    def checkpoint_dir(self) -> Path:
        """Checkpoint working-state directory for investigations.

        ``checkpoints/`` next to the evidence store. Durability
        follows the evidence layout: in production
        ``TAILPROOF_EVIDENCE_DIR=/app/evidence/checks`` on the
        Railway volume mounted at ``/app/evidence``, so this is
        ``/app/evidence/checkpoints`` — on the same volume, and
        checkpoint files survive a redeploy. With an evidence
        dir on ephemeral container storage they do not; the
        durable resume path then is the completed/incomplete
        records stored in Postgres (see backend/main.py prior-
        record lookups), which survive regardless.
        """
        return self.evidence_dir.parent / "checkpoints"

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
    # Provider fields derive from the actual provider chain, not
    # from env presence alone — the startup log must name the
    # provider that will serve, and whether one is configured.
    # (GEMINI_API_KEY alone no longer counts: Gemini is
    # hard-excluded — removed from the provider code 6 Dec 2026 —
    # so the live Railway configuration — GEMINI_API_KEY only —
    # has no live LLM and the log says so.)
    from tailproof.ai.providers import get_provider_chain

    _chain = get_provider_chain()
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
        # Present-but-blank counts as not configured: a blanked or
        # renamed-away variable must report degraded, never
        # "configured" while every call fails (11 Dec 2026).
        coingecko_key_configured=bool(
            (os.environ.get("COINGECKO_API_KEY") or "").strip()
        ),
        llm_provider_configured=bool(_chain),
        llm_provider=_chain[0].name if _chain else "",
        environment=environment,
        health_live_usage=os.environ.get("TAILPROOF_HEALTH_LIVE_USAGE") == "1",
        telegram_bot_token_configured="TELEGRAM_BOT_TOKEN" in os.environ,
        api_keys=_parse_api_keys(),
        public_api_enabled=os.environ.get(
            "TAILPROOF_PUBLIC_API_ENABLED"
        ) == "1",
        oidc_issuer=os.environ.get("TAILPROOF_OIDC_ISSUER", ""),
        oidc_client_id=os.environ.get("TAILPROOF_OIDC_CLIENT_ID", ""),
        oidc_client_secret=os.environ.get(
            "TAILPROOF_OIDC_CLIENT_SECRET", ""
        ),
        oidc_redirect_uri=os.environ.get(
            "TAILPROOF_OIDC_REDIRECT_URI", ""
        ),
        telegram_link_secret=os.environ.get(
            "TAILPROOF_LINK_SECRET", ""
        ),
    )


def _parse_api_keys() -> dict:
    """Parse TAILPROOF_API_KEYS (WS6, decision 6).

    A malformed value fails config load loudly: a deployment
    that misconfigures its keys must not silently run with no
    usable authentication. Imported lazily to keep this module's
    import free of the auth module's other dependencies.
    """
    from backend.auth import parse_api_keys

    return parse_api_keys(os.environ.get("TAILPROOF_API_KEYS"))
