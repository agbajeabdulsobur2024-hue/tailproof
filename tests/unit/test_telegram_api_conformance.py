"""Telegram ↔ backend API conformance tests.

These tests boot the REAL FastAPI app (TestClient, MemoryStore,
fake engine runner) and drive the REAL Telegram worker against it
with a fake Bot API transport. They prove the worker conforms to
the backend's actual contract — the 201 + envelope on
``POST /api/comparisons``, the assistant reply shape, the
investigation record shape — instead of assuming it.

Skipped on any tree without the Tier 1 comparison module
(``backend.comparison``): the Telegram branch alone cannot run
them, which is itself the honest statement — /compare conformance
is only verifiable once Tier 1 exists. The D7 transcript
assertions run only when the transcript route exists in the app.

No network, no token, no live CoinGecko/Gemini/Groq/Helius calls:
the engine runner is fake, the CoinGecko budget cache is seeded
in-memory, and the LLM is unconfigured (deterministic fallback).
"""

from __future__ import annotations

import time
import urllib.request

import pytest

pytest.importorskip("backend.comparison")

try:
    from test_comparison import MINT_A, MINT_B, _record
except ImportError:  # pragma: no cover - tree without Tier 1 fixtures
    pytest.skip(
        "test_comparison fixtures unavailable",
        allow_module_level=True,
    )

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi
from backend.telegram.worker import (
    BackendClient,
    BackendError,
    BudgetRefusedError,
    TelegramWorker,
)
from test_telegram_routing import FakeTransport

ORIGIN = "https://tailproof.example"


def _runner_fields(mint: str) -> dict:
    """Fake engine outcome: a full record shape for ``mint``.

    ``investigation_id`` / ``status`` / timestamps are stripped:
    the app assigns the real id and terminal state itself.
    """
    fields = _record("runner", mint)
    for key in ("investigation_id", "status", "created_at", "updated_at"):
        fields.pop(key, None)
    return fields


def _fake_runner(mint: str, pool: str | None) -> dict:
    return _runner_fields(mint)


def _config(tmp_path) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=False,
    )


def _seed_budget_cache() -> None:
    """Seed the in-memory CoinGecko usage cache so the Telegram
    budget gate allows investigations (no live /key call)."""
    from backend import engine

    engine._key_cache["value"] = {"used": 100, "limit": 500_000}
    engine._key_cache["at"] = time.monotonic()


@pytest.fixture()
def live(tmp_path):
    store = MemoryStore()
    app = create_app(
        config=_config(tmp_path), store=store, engine_runner=_fake_runner
    )
    client = TestClient(app)
    _seed_budget_cache()

    def request(method, path, payload):
        resp = client.request(method, path, json=payload)
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001 - non-JSON body
            body = {}
        return resp.status_code, body

    backend = BackendClient("http://testserver", request_fn=request)
    transport = FakeTransport()
    bot = BotApi("fake-token", request_fn=transport)
    worker = TelegramWorker(
        bot,
        backend,
        store,
        frontend_origin=ORIGIN,
        config=_config(tmp_path),
        compare_available=backend.compare_supported(),
        bot_username="tailproof_test_bot",
    )
    return worker, transport, backend, store, client, app


def _message(chat_id, text, chat_type="private"):
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        },
    }


def test_compare_supported_true_against_real_api(live):
    _, _, backend, _, _, _ = live
    assert backend.compare_supported() is True


def test_full_conversation_against_real_api(live):
    worker, transport, _, store, client, app = live
    chat = 4242

    # Investigate two tokens through the real backend.
    worker.handle_update(_message(chat, f"/investigate {MINT_A}"))
    worker.handle_update(_message(chat, f"/investigate {MINT_B}"))
    session = store.get_session(f"tg-{chat}")
    slot_a = session["comparison"]["slot_a"]
    slot_b = session["comparison"]["slot_b"]
    assert slot_a and slot_b and slot_a != slot_b
    assert session["current_investigation_id"] == slot_b

    # /compare builds a real comparison from the stored reports:
    # the reply carries the deterministic difference summary.
    transport.sent.clear()
    worker.handle_update(_message(chat, "/compare"))
    sent = "\n".join(transport.sent)
    assert "Comparison" in sent
    assert "difference" in sent.lower() or "liquidity" in sent.lower()

    # A follow-up goes through the real assistant endpoint and
    # comes back grounded in the stored investigation (the
    # deterministic fallback — no LLM is configured).
    transport.sent.clear()
    worker.handle_update(
        _message(chat, "What's happening with its liquidity?")
    )
    assert transport.sent, "assistant follow-up produced no reply"
    assert any(len(text.strip()) > 0 for text in transport.sent)

    # /evidence links the current investigation's real record.
    transport.sent.clear()
    worker.handle_update(_message(chat, "/evidence"))
    assert f"{ORIGIN}/investigations/{slot_b}" in "\n".join(transport.sent)

    # D7 transcript (only when the route exists in this tree):
    # the assistant turn above appended to the per-investigation
    # transcript, so context is retained server-side.
    has_transcript_route = any(
        getattr(r, "path", None)
        == "/api/investigations/{investigation_id}/transcript"
        for r in app.routes
    )
    if has_transcript_route:
        resp = client.get(f"/api/investigations/{slot_b}/transcript")
        assert resp.status_code == 200
        entries = resp.json()["entries"]
        assert len(entries) >= 2, entries


def test_backend_client_investigate_maps_budget_refusal_to_typed_error():
    """BRK-2026-12-04-01: a 503 whose detail starts with
    "CoinGecko usage" is the breaker's refusal, not a generic
    backend failure — the worker answers honestly from it."""

    def request(method, path, payload):
        assert (method, path) == ("POST", "/api/investigate")
        return 503, {
            "detail": "CoinGecko usage unknown: no fresh cached value exists."
        }

    client = BackendClient("http://testserver", request_fn=request)
    with pytest.raises(BudgetRefusedError, match="CoinGecko usage unknown"):
        client.investigate(MINT_A)


def test_backend_client_investigate_other_503_is_generic_error():
    def request(method, path, payload):
        return 503, {"detail": "store unavailable"}

    client = BackendClient("http://testserver", request_fn=request)
    with pytest.raises(BackendError, match="/api/investigate returned 503"):
        client.investigate(MINT_A)


def test_backend_client_investigate_returns_id_on_202():
    def request(method, path, payload):
        return 202, {"investigation_id": "abc123", "status": "running"}

    client = BackendClient("http://testserver", request_fn=request)
    assert client.investigate(MINT_A) == "abc123"


def test_backend_client_prepends_http_when_base_has_no_scheme(monkeypatch):
    """Regression: a bare Railway private domain must not kill the
    worker at startup. ``TAILPROOF_API_BASE_URL`` was once set to
    ``tailproof.railway.internal`` (no scheme); ``urllib`` rejected
    ``tailproof.railway.internal/health`` with ``ValueError: unknown
    url type`` and the worker died in its startup ``health()`` call.
    BackendClient now prepends ``http://``; an explicit ``https://``
    is left untouched."""
    seen: dict[str, str] = {}

    class _FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"ok": true}'

    def _capture(request, timeout=None):
        seen["url"] = request.full_url
        return _FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", _capture)

    schemeless = BackendClient("tailproof.railway.internal")
    assert schemeless.health() == {"ok": True}
    assert seen["url"] == "http://tailproof.railway.internal/health"

    secure = BackendClient("https://api.example.com/")
    assert secure.health() == {"ok": True}
    assert seen["url"] == "https://api.example.com/health"
