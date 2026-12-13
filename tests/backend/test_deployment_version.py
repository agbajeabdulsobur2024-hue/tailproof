"""WS7 gap 65 (spec §17 ID 65): deployment SHA + environment config on /health.

``/health`` must record the exact deployed commit and the
non-sensitive environment configuration so the running deployment
can be identified from outside without the Railway dashboard.
These tests prove:

- SHA precedence: Railway variable > TAILPROOF_DEPLOY_SHA
  override > build-time backend/VERSION file > local git HEAD >
  honest "unknown" — never a fabricated SHA.
- Malformed SHA values are ignored (never reported), as are
  empty values.
- /health carries the new ``deployment`` key alongside every
  pre-existing key (status, version, coingecko, store, database,
  queue, public_api, monitoring) — additive only.
- The deployment payload contains names and booleans only: no
  secret, key, token, password or connection string is ever
  reported, even when the process environment holds one.
- A backend started with a known SHA env reports exactly that
  SHA; with no SHA configured it reports "unknown" (or the local
  git SHA) honestly — never a wrong SHA.

Zero live CoinGecko calls: /health runs in its default
no-live-cost mode here, exactly as in test_health_usage.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend.config import BackendConfig
from backend.deployment import (
    UNKNOWN_SHA,
    build_deployment_info,
    resolve_deployment_sha,
)
from backend.main import create_app
from backend.store import MemoryStore

RAILWAY_SHA = "ee7a85e2a37da7e1874cc3245feff2a8acd23b8b"
OVERRIDE_SHA = "270aa71dff4a805f279189f2faf3af30eddc3cf5"
BUILT_SHA = "392f862aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
# ^ 40 hex chars; distinct from the two above by construction.
GIT_SHA = "1" * 40

EXPECTED_DEPLOYMENT_KEYS = {
    "version",
    "commit_sha",
    "commit_source",
    "commit_branch",
    "environment",
    "railway_environment",
    "railway_service",
    "railway_deployment_id",
    "public_api_enabled",
    "health_live_usage",
    "llm_provider",
    "coingecko_key_configured",
    "telegram_configured",
    "telegram_configured_scope",
}


def _config(tmp_path, **overrides) -> BackendConfig:
    kwargs = dict(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )
    kwargs.update(overrides)
    return BackendConfig(**kwargs)


def _client(tmp_path, **config_overrides) -> TestClient:
    app = create_app(
        config=_config(tmp_path, **config_overrides),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    return TestClient(app)


def _empty_root(tmp_path, name: str):
    """A directory with no .git and no backend/VERSION."""
    root = tmp_path / name
    root.mkdir()
    return root


# -- SHA resolution: precedence --------------------------------------------


def test_railway_sha_wins_over_everything(tmp_path):
    root = _empty_root(tmp_path, "railway")
    (root / "backend").mkdir()
    (root / "backend" / "VERSION").write_text(BUILT_SHA)
    result = resolve_deployment_sha(
        env={
            "RAILWAY_GIT_COMMIT_SHA": RAILWAY_SHA,
            "TAILPROOF_DEPLOY_SHA": OVERRIDE_SHA,
        },
        repo_root=root,
    )
    assert result == {"commit_sha": RAILWAY_SHA, "commit_source": "railway"}


def test_override_sha_beats_build_file_and_git(tmp_path):
    root = _empty_root(tmp_path, "override")
    (root / "backend").mkdir()
    (root / "backend" / "VERSION").write_text(BUILT_SHA)
    result = resolve_deployment_sha(
        env={"TAILPROOF_DEPLOY_SHA": OVERRIDE_SHA},
        repo_root=root,
    )
    assert result == {"commit_sha": OVERRIDE_SHA, "commit_source": "env"}


def test_build_file_beats_git_and_unknown(tmp_path):
    root = _empty_root(tmp_path, "build")
    (root / "backend").mkdir()
    (root / "backend" / "VERSION").write_text(BUILT_SHA + "\n")
    result = resolve_deployment_sha(env={}, repo_root=root)
    assert result == {"commit_sha": BUILT_SHA, "commit_source": "build"}


def test_unknown_when_no_source_has_a_sha(tmp_path):
    root = _empty_root(tmp_path, "unknown")
    result = resolve_deployment_sha(env={}, repo_root=root)
    assert result == {"commit_sha": UNKNOWN_SHA, "commit_source": "unknown"}


def test_malformed_sha_values_are_ignored_not_reported(tmp_path):
    root = _empty_root(tmp_path, "malformed")
    (root / "backend").mkdir()
    (root / "backend" / "VERSION").write_text(BUILT_SHA)
    for bad in (
        "not-a-sha",
        "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
        "abc",  # too short
        "e" * 41,  # too long
    ):
        result = resolve_deployment_sha(
            env={"RAILWAY_GIT_COMMIT_SHA": bad},
            repo_root=root,
        )
        # Falls through to the build file — the bad value is never
        # reported as the deployed SHA.
        assert result == {"commit_sha": BUILT_SHA, "commit_source": "build"}
    # Whitespace-only and empty values are ignored the same way.
    for empty in ("", "   "):
        result = resolve_deployment_sha(
            env={"RAILWAY_GIT_COMMIT_SHA": empty},
            repo_root=root,
        )
        assert result == {"commit_sha": BUILT_SHA, "commit_source": "build"}


def test_whitespace_padded_valid_sha_is_accepted(tmp_path):
    root = _empty_root(tmp_path, "padded")
    result = resolve_deployment_sha(
        env={"RAILWAY_GIT_COMMIT_SHA": f"  {RAILWAY_SHA}\n"},
        repo_root=root,
    )
    assert result == {"commit_sha": RAILWAY_SHA, "commit_source": "railway"}


def test_version_file_with_garbage_falls_through_to_unknown(tmp_path):
    root = _empty_root(tmp_path, "garbage")
    (root / "backend").mkdir()
    (root / "backend" / "VERSION").write_text("not a sha at all")
    result = resolve_deployment_sha(env={}, repo_root=root)
    assert result == {"commit_sha": UNKNOWN_SHA, "commit_source": "unknown"}


@pytest.mark.skipif(shutil.which("git") is None, reason="git binary needed")
def test_local_git_head_is_reported_honestly(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(
        ["git", "-C", str(root), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "config", "user.name", "Test"],
        check=True,
    )
    (root / "file.txt").write_text("hello\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "commit", "-qm", "test commit"], check=True
    )
    head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    result = resolve_deployment_sha(env={}, repo_root=root)
    assert result == {"commit_sha": head, "commit_source": "git"}


# -- full deployment payload ------------------------------------------------


def test_build_deployment_info_reports_railway_names_and_flags(tmp_path):
    config = _config(
        tmp_path,
        environment="production",
        public_api_enabled=True,
        health_live_usage=True,
        llm_provider="groq",
        llm_provider_configured=True,
        coingecko_key_configured=True,
        telegram_bot_token_configured=True,
    )
    info = build_deployment_info(
        config,
        version=__version__,
        env={
            "RAILWAY_GIT_COMMIT_SHA": RAILWAY_SHA,
            "RAILWAY_GIT_BRANCH": "main",
            "RAILWAY_ENVIRONMENT_NAME": "production",
            "RAILWAY_SERVICE_NAME": "tailproof",
            "RAILWAY_DEPLOYMENT_ID": "dep-123",
        },
        repo_root=_empty_root(tmp_path, "payload"),
    )
    assert info == {
        "version": "0.1.0",
        "commit_sha": RAILWAY_SHA,
        "commit_source": "railway",
        "commit_branch": "main",
        "environment": "production",
        "railway_environment": "production",
        "railway_service": "tailproof",
        "railway_deployment_id": "dep-123",
        "public_api_enabled": True,
        "health_live_usage": True,
        "llm_provider": "groq",
        "coingecko_key_configured": True,
        "telegram_configured": True,
        "telegram_configured_scope": (
            "telegram bot token present in this API service environment; "
            "the bot runs as a separate worker"
        ),
    }


def test_build_deployment_info_absent_railway_vars_are_null(tmp_path):
    info = build_deployment_info(
        _config(tmp_path),
        version=__version__,
        env={},
        repo_root=_empty_root(tmp_path, "absent"),
    )
    assert info["commit_sha"] == UNKNOWN_SHA
    assert info["commit_source"] == "unknown"
    assert info["commit_branch"] is None
    assert info["railway_environment"] is None
    assert info["railway_service"] is None
    assert info["railway_deployment_id"] is None
    assert info["llm_provider"] is None
    assert info["environment"] == "development"


def test_deployment_payload_never_carries_secrets(tmp_path, monkeypatch):
    # Even with every secret-shaped variable present in the
    # environment, the payload must contain none of them — only
    # the fixed key set, names and booleans.
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:s3cret@host/db")
    monkeypatch.setenv("COINGECKO_API_KEY", "cg-super-secret-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:ABC-secret-token")
    monkeypatch.setenv("TAILPROOF_API_KEYS", "tenant:s3cret-bearer")
    monkeypatch.setenv("LLM_API_KEY", "llm-super-secret")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", RAILWAY_SHA)
    info = build_deployment_info(
        _config(tmp_path),
        version=__version__,
        repo_root=_empty_root(tmp_path, "secrets"),
    )
    assert set(info) == EXPECTED_DEPLOYMENT_KEYS
    dumped = json.dumps(info)
    for leaked in (
        "s3cret",
        "cg-super-secret",
        "ABC-secret",
        "postgresql://",
        "tenant:",
        "llm-super-secret",
        "DATABASE_URL",
        "COINGECKO_API_KEY",
        "TELEGRAM_BOT_TOKEN",
        "TAILPROOF_API_KEYS",
    ):
        assert leaked not in dumped


# -- /health -----------------------------------------------------------------


def test_health_reports_known_railway_sha_exactly(tmp_path, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", RAILWAY_SHA)
    monkeypatch.setenv("RAILWAY_GIT_BRANCH", "main")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "tailproof")
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    # Pre-existing keys and behaviour are preserved (additive only).
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}
    assert "queue" in body
    assert "coingecko" in body
    assert "public_api" in body
    assert "monitoring" in body
    deployment = body["deployment"]
    assert set(deployment) == EXPECTED_DEPLOYMENT_KEYS
    assert deployment["commit_sha"] == RAILWAY_SHA
    assert deployment["commit_source"] == "railway"
    assert deployment["commit_branch"] == "main"
    assert deployment["railway_environment"] == "production"
    assert deployment["railway_service"] == "tailproof"


def test_health_with_no_sha_configured_reports_unknown_or_git(
    tmp_path, monkeypatch
):
    # No SHA anywhere in the environment. The checkout the tests
    # run from has a real git HEAD, so the honest answer is that
    # HEAD (source "git"); a checkout without .git must say
    # "unknown" instead — either way, never a wrong SHA.
    for var in (
        "RAILWAY_GIT_COMMIT_SHA",
        "TAILPROOF_DEPLOY_SHA",
    ):
        monkeypatch.delenv(var, raising=False)
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    deployment = resp.json()["deployment"]
    assert deployment["commit_source"] in ("git", "unknown")
    if deployment["commit_source"] == "unknown":
        assert deployment["commit_sha"] == UNKNOWN_SHA
    else:
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        head = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        assert deployment["commit_sha"] == head


def test_health_with_override_sha_reports_it_as_env_source(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA", raising=False)
    monkeypatch.setenv("TAILPROOF_DEPLOY_SHA", OVERRIDE_SHA)
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    deployment = resp.json()["deployment"]
    assert deployment["commit_sha"] == OVERRIDE_SHA
    assert deployment["commit_source"] == "env"


def test_health_deployment_reflects_config_flags(tmp_path):
    resp = _client(
        tmp_path,
        environment="production",
        public_api_enabled=True,
        health_live_usage=False,
        llm_provider="groq",
        llm_provider_configured=True,
        coingecko_key_configured=True,
    ).get("/health")
    assert resp.status_code == 200
    deployment = resp.json()["deployment"]
    assert deployment["environment"] == "production"
    assert deployment["public_api_enabled"] is True
    assert deployment["health_live_usage"] is False
    assert deployment["llm_provider"] == "groq"
    assert deployment["coingecko_key_configured"] is True
    assert deployment["telegram_configured"] is False


def test_health_unknown_sha_via_injected_deployment_info(tmp_path):
    # The injected path (used when no SHA source exists at all):
    # /health surfaces the injected payload verbatim and still
    # returns every pre-existing key.
    injected = {
        "version": "0.1.0",
        "commit_sha": UNKNOWN_SHA,
        "commit_source": "unknown",
        "commit_branch": None,
        "environment": "development",
        "railway_environment": None,
        "railway_service": None,
        "railway_deployment_id": None,
        "public_api_enabled": False,
        "health_live_usage": False,
        "llm_provider": None,
        "coingecko_key_configured": False,
        "telegram_configured": False,
    }
    app = create_app(
        config=_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
        deployment_info=injected,
    )
    resp = TestClient(app).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["deployment"] == injected
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["store"] == "memory"
    assert "queue" in body and "monitoring" in body
