"""Deployment identity for /health (WS7 gap 65, spec §17 ID 65).

``/health`` used to report only the static ``version: "0.1.0"``,
so the exact deployed commit could not be confirmed from outside
the Railway dashboard (WS2 deployment verification §7, WS7
baseline §H ID 65). This module resolves the deployed commit and
the non-sensitive operational configuration that identifies a
deployment, and nothing else — no secrets, keys, tokens,
passwords, connection strings, or anything that could leak a
credential ever passes through here.

Commit-SHA precedence (first valid value wins; a value that is
not a hex SHA is ignored, never reported):

1. ``RAILWAY_GIT_COMMIT_SHA`` — Railway injects this into every
   GitHub-triggered build and deployment (Railway docs,
   ``docs.railway.com/variables/reference``: "The git SHA of the
   commit that triggered the deployment"). This is the primary
   source on Railway; nothing has to be configured in the
   dashboard for it to exist.
2. ``TAILPROOF_DEPLOY_SHA`` — explicit manual override for a
   deploy that did not come from a GitHub trigger (e.g. a manual
   image push). Set it to the exact deployed commit.
3. Build-time file ``backend/VERSION`` — written by
   ``backend/Dockerfile`` from ``ARG RAILWAY_GIT_COMMIT_SHA``
   when the build had one. Covers the case where the variable is
   present at build time but absent at runtime. The file is
   build-generated, never committed (see ``.gitignore``).
4. Local git — ``git rev-parse HEAD`` in the repo checkout.
   Local dev only: the Docker build context excludes ``.git``
   (``.dockerignore``), so this source never fires in the image.
5. ``"unknown"`` — reported honestly when no source has a SHA.
   Never a fabricated SHA, never the static version alone.

The resolution runs once at app startup (``create_app``) and is
stored on the app: a deployment's identity cannot change without
a restart/redeploy, and ``/health`` must stay cheap (no git
subprocess per probe).

Environment configuration reported alongside the SHA is limited
to values that identify the deployment or change its behaviour:
the app environment (``TAILPROOF_ENV``), the Railway environment /
service / deployment id and the deployed branch when Railway
provides them, the public-API and health-live-usage flags, the
LLM provider *name* only, and booleans stating whether a
CoinGecko key / Telegram token is configured. Values are never
included — only names and booleans.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

UNKNOWN_SHA = "unknown"

# A deployed commit is a full 40-hex SHA; accept 7–40 hex chars so
# a short SHA still identifies the commit, and normalise case.
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")

_RAILWAY_SHA_ENV = "RAILWAY_GIT_COMMIT_SHA"
_OVERRIDE_SHA_ENV = "TAILPROOF_DEPLOY_SHA"
_VERSION_FILENAME = "VERSION"


def _clean_sha(value: object) -> str | None:
    """Return the value as a lowercase hex SHA, or None if it is not one."""
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower()
    if not candidate or not _SHA_RE.match(candidate):
        return None
    return candidate


def _read_version_file(path: Path) -> str | None:
    """Read the build-time SHA file, or None if it is missing/unreadable."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return _clean_sha(text)


def _local_git_sha(repo_root: Path) -> str | None:
    """Best-effort local ``git rev-parse HEAD``; None when unavailable.

    Never raises: no ``.git``, no ``git`` binary, a timeout, or a
    non-zero exit all mean "no local SHA", not an error.
    """
    if not (repo_root / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return _clean_sha(result.stdout)


def resolve_deployment_sha(
    *,
    env: object = None,
    repo_root: Path | str | None = None,
) -> dict:
    """Resolve the deployed commit SHA and which source provided it.

    ``env`` is a mapping (defaults to ``os.environ``) and
    ``repo_root`` the checkout root (defaults to this repo's root);
    both are injectable so tests can exercise every source without
    touching the process environment or the real checkout.
    Returns ``{"commit_sha": <sha|"unknown">, "commit_source":
    "railway"|"build"|"env"|"git"|"unknown"}``.
    """
    mapping = os.environ if env is None else env
    root = (
        Path(__file__).resolve().parents[1]
        if repo_root is None
        else Path(repo_root)
    )
    railway_sha = _clean_sha(mapping.get(_RAILWAY_SHA_ENV))
    if railway_sha is not None:
        return {"commit_sha": railway_sha, "commit_source": "railway"}
    override_sha = _clean_sha(mapping.get(_OVERRIDE_SHA_ENV))
    if override_sha is not None:
        return {"commit_sha": override_sha, "commit_source": "env"}
    built_sha = _read_version_file(root / "backend" / _VERSION_FILENAME)
    if built_sha is not None:
        return {"commit_sha": built_sha, "commit_source": "build"}
    local_sha = _local_git_sha(root)
    if local_sha is not None:
        return {"commit_sha": local_sha, "commit_source": "git"}
    return {"commit_sha": UNKNOWN_SHA, "commit_source": "unknown"}


def build_deployment_info(
    config,
    *,
    version: str,
    env: object = None,
    repo_root: Path | str | None = None,
) -> dict:
    """Full ``deployment`` payload for /health.

    ``config`` is a ``BackendConfig`` (only non-sensitive fields
    are read: ``environment``, ``public_api_enabled``,
    ``health_live_usage``, ``llm_provider``,
    ``coingecko_key_configured``, ``telegram_bot_token_configured``).
    Railway names come from the environment when present and are
    ``None`` otherwise — Railway provides them automatically, so
    their absence means "not running on Railway", not an error.
    """
    mapping = os.environ if env is None else env
    sha = resolve_deployment_sha(env=mapping, repo_root=repo_root)

    def _optional(name: str) -> str | None:
        value = mapping.get(name)
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value or None

    # Railway's documented name is RAILWAY_ENVIRONMENT_NAME; older
    # guides name RAILWAY_ENVIRONMENT — accept the documented one
    # first and the legacy one only as a fallback.
    railway_environment = _optional("RAILWAY_ENVIRONMENT_NAME") or _optional(
        "RAILWAY_ENVIRONMENT"
    )
    return {
        "version": version,
        "commit_sha": sha["commit_sha"],
        "commit_source": sha["commit_source"],
        "commit_branch": _optional("RAILWAY_GIT_BRANCH"),
        "environment": config.environment,
        "railway_environment": railway_environment,
        "railway_service": _optional("RAILWAY_SERVICE_NAME"),
        "railway_deployment_id": _optional("RAILWAY_DEPLOYMENT_ID"),
        "public_api_enabled": bool(config.public_api_enabled),
        "health_live_usage": bool(config.health_live_usage),
        "llm_provider": config.llm_provider or None,
        "coingecko_key_configured": bool(config.coingecko_key_configured),
        "telegram_configured": bool(config.telegram_bot_token_configured),
        "telegram_configured_scope": (
            "telegram bot token present in this API service environment; "
            "the bot runs as a separate worker"
        ),
    }
