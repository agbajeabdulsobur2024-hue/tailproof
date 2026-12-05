"""WS7 gap 46 — Telegram worker degraded-mode fix (Defect 1).

The Telegram worker pre-refused budget-blocked investigations
before ``POST /api/investigate`` was ever called, so the degraded
investigation (Solana evidence only, zero CoinGecko calls) was
unreachable from Telegram in exactly the budget-refusal case ID 46
names first. The fix: a global-budget refusal proceeds to the API
when the backend advertises degraded investigations on /health;
the API's starter then runs the degraded runner and the worker
delivers the degraded report (with its coverage note) like any
completed record.

Fakes only (fake Bot API transport, fake backend client,
MemoryStore); zero live CoinGecko calls. The two pre-existing
routing tests that assert the legacy refusal
(``tests/unit/test_telegram_routing.py``) are NOT touched: their
fake backends carry no ``degraded_investigations`` flag, so the
legacy refusal still applies to them — the advertisement is what
distinguishes an API build that can degrade from one that cannot.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi
from backend.telegram.budget import (
    TELEGRAM_INVESTIGATIONS_PER_HOUR,
    backend_supports_degraded,
    check_chat_rate,
    gate_investigation_kind,
)
from backend.telegram.formatter import format_investigation_summary
from backend.telegram.worker import TelegramWorker

MINT = "So11111111111111111111111111111111111111112"
ORIGIN = "https://tailproof.example"


def _degraded_record(*, status="completed", coverage_status="unavailable"):
    """A degraded completed (or could_not_run) record, as the API returns it."""
    return {
        "investigation_id": "inv1",
        "status": status,
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": (
            "Degraded investigation: CoinGecko coverage is "
            f"{coverage_status} (budget_blocked), so no market data "
            "or liquidity measurement is available. Solana evidence "
            "established 1 pool(s) and the on-chain mint facts; "
            "those findings stand on their own evidence, but no "
            "risk conclusion is drawn."
        ),
        "report_markdown": (
            "# Tailproof investigation\n\n"
            "CoinGecko coverage: "
            f"{coverage_status} (budget_blocked). Solana pools "
            "discovered via independent Solana RPC, not measured.\n\n"
            "Re-run this investigation when CoinGecko is available: "
            "a later run re-attempts CoinGecko normally."
        ),
        "report": {
            "degraded_mode": True,
            "coingecko_coverage": {
                "status": coverage_status,
                "kind": "budget_blocked",
            },
        },
        "degraded_mode": True,
        "coingecko_block_reason": "CoinGecko usage unknown",
        "coingecko_calls_this_run": 0,
        "evidence_entries": [],
    }


class FakeTransport:
    """Fake Bot API transport: records calls, returns canned results."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.sent: list[str] = []

    def __call__(self, method, params):
        self.calls.append((method, params))
        if method == "sendMessage":
            self.sent.append(params["text"])
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 1, "username": "tailproof_test_bot"}
        if method == "answerCallbackQuery":
            return True
        if method == "getUpdates":
            return []
        raise AssertionError(f"unexpected Bot API method {method}")


class FakeBackend:
    """Fake Tailproof backend client (same method surface)."""

    def __init__(self, health_payload, *, record=None):
        self._health_payload = health_payload
        self._record = record
        self.investigate_calls: list[str] = []
        self.investigations: dict[str, dict] = {}
        self._next = 0

    def health(self):
        return self._health_payload

    def investigate(self, mint):
        self.investigate_calls.append(mint)
        self._next += 1
        investigation_id = f"inv{self._next}"
        record = dict(self._record or _degraded_record())
        record.update({"investigation_id": investigation_id, "mint": mint})
        self.investigations[investigation_id] = record
        return investigation_id

    def get_investigation(self, investigation_id):
        return self.investigations.get(investigation_id)

    def wait_for_investigation(self, investigation_id, **kwargs):
        return self.investigations.get(investigation_id)

    def assistant(self, session_id, message, **kwargs):
        return {"reply": f"Answer about {message}", "session_id": session_id}

    def compare_supported(self):
        return False

    def create_comparison(self, a, b):
        raise AssertionError("compare must not be called when unavailable")


def _worker(transport, backend, store=None):
    return TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        backend,
        store or MemoryStore(),
        frontend_origin=ORIGIN,
        config=None,
        compare_available=False,
        bot_username="tailproof_test_bot",
    )


def _message(chat_id, text, chat_type="private"):
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        },
    }


def _unique_chat_id():
    return uuid.uuid4().int % 10**12


# -- adapter level: degraded support + refusal kind -------------------------

def test_backend_supports_degraded_reads_health_flag():
    assert backend_supports_degraded(
        FakeBackend({"status": "ok", "degraded_investigations": True})
    ) is True
    assert backend_supports_degraded(
        FakeBackend({"status": "ok", "degraded_investigations": False})
    ) is False
    # An older API build carries no flag: not supported.
    assert backend_supports_degraded(FakeBackend({"status": "ok"})) is False
    assert backend_supports_degraded(FakeBackend(None)) is False


def test_backend_supports_degraded_fails_closed_when_health_fails():
    class _Down:
        def health(self):
            raise RuntimeError("backend down")

    assert backend_supports_degraded(_Down()) is False


def test_gate_kind_names_budget_refusal_unknown_usage():
    backend = FakeBackend({"status": "ok"})  # no coingecko block
    allowed, refusal, kind = gate_investigation_kind(
        _unique_chat_id(), None, backend=backend
    )
    assert allowed is False
    assert kind == "budget"
    assert "budget is unavailable" in refusal


def test_gate_kind_names_budget_refusal_exhausted_usage():
    backend = FakeBackend(
        {"status": "ok", "coingecko": {"used": 480000, "limit": 500000}}
    )
    allowed, refusal, kind = gate_investigation_kind(
        _unique_chat_id(), None, backend=backend
    )
    assert allowed is False
    assert kind == "budget"
    assert "monthly allowance" in refusal


def test_gate_kind_names_rate_refusal():
    # Budget allows (known usage below 90%); exhaust the per-chat
    # rate so the gate refuses on rate. Unique chat id keeps the
    # shared in-memory rate state from leaking between tests.
    from backend import circuit_breaker

    backend = FakeBackend(
        {"status": "ok", "coingecko": {"used": 100, "limit": 500000}}
    )
    chat_id = _unique_chat_id()
    try:
        for _ in range(TELEGRAM_INVESTIGATIONS_PER_HOUR):
            assert check_chat_rate(chat_id)["allowed"] is True
        allowed, refusal, kind = gate_investigation_kind(
            chat_id, None, backend=backend
        )
        assert allowed is False
        assert kind == "rate"
        assert "3 per hour" in refusal
    finally:
        circuit_breaker.reset_rate_limits()


# -- worker level: budget refusal degrades when advertised ------------------

def test_worker_unknown_usage_degrades_when_advertised():
    transport = FakeTransport()
    backend = FakeBackend({"status": "ok", "degraded_investigations": True})
    worker = _worker(transport, backend)
    worker.handle_update(_message(_unique_chat_id(), f"/investigate {MINT}"))
    assert backend.investigate_calls == [MINT]
    # Up-front degraded notice, not the legacy refusal.
    assert "CoinGecko data is unavailable" in transport.sent[0]
    assert "Solana evidence only" in transport.sent[0]
    # The actual degraded report is delivered, with its coverage note.
    assert "Degraded investigation" in transport.sent[1]
    assert (
        "CoinGecko coverage is unavailable (budget_blocked)"
        in transport.sent[1]
    )
    assert f"{ORIGIN}/investigations/inv1" in transport.sent[1]
    assert "Re-run this investigation when CoinGecko is available" in (
        transport.sent[2]
    )


def test_worker_threshold_refusal_degrades_when_advertised():
    transport = FakeTransport()
    backend = FakeBackend(
        {
            "status": "ok",
            "coingecko": {"used": 480000, "limit": 500000},
            "degraded_investigations": True,
        },
        record=_degraded_record(coverage_status="blocked"),
    )
    worker = _worker(transport, backend)
    worker.handle_update(_message(_unique_chat_id(), f"/investigate {MINT}"))
    assert backend.investigate_calls == [MINT]
    assert "CoinGecko data is unavailable" in transport.sent[0]
    assert "Solana evidence only" in transport.sent[0]
    assert "Degraded investigation" in transport.sent[1]
    assert "CoinGecko coverage is blocked (budget_blocked)" in (
        transport.sent[1]
    )


@pytest.mark.parametrize(
    "health_payload, refusal_text",
    [
        ({"status": "ok"}, "budget is unavailable"),
        (
            {"status": "ok", "coingecko": {"used": 480000, "limit": 500000}},
            "monthly allowance",
        ),
    ],
)
def test_worker_budget_refusal_without_flag_keeps_legacy_refusal(
    health_payload, refusal_text
):
    # No degraded_investigations flag (older API build): the legacy
    # refusal stands and the backend is never called.
    transport = FakeTransport()
    backend = FakeBackend(health_payload)
    worker = _worker(transport, backend)
    worker.handle_update(_message(_unique_chat_id(), f"/investigate {MINT}"))
    assert refusal_text in transport.sent[0]
    assert backend.investigate_calls == []


def test_worker_degraded_path_still_enforces_chat_rate():
    # Budget refuses and the backend advertises degraded mode, but
    # the chat has exhausted its per-chat rate: the rate refusal
    # stands and the backend is never called. The budget-first gate
    # never reaches the rate check, so the degraded path enforces
    # it itself — a budget refusal must not bypass the rate limit.
    from backend import circuit_breaker

    transport = FakeTransport()
    backend = FakeBackend({"status": "ok", "degraded_investigations": True})
    worker = _worker(transport, backend)
    chat_id = _unique_chat_id()
    try:
        for _ in range(TELEGRAM_INVESTIGATIONS_PER_HOUR):
            assert check_chat_rate(chat_id)["allowed"] is True
        worker.handle_update(_message(chat_id, f"/investigate {MINT}"))
    finally:
        circuit_breaker.reset_rate_limits()
    assert "3 per hour" in transport.sent[0]
    assert backend.investigate_calls == []


def test_worker_rate_refusal_is_not_degradable():
    # Budget allows and the backend advertises degraded mode, but
    # the chat has exhausted its per-chat rate: a rate refusal is
    # never a degraded investigation.
    from backend import circuit_breaker

    transport = FakeTransport()
    backend = FakeBackend(
        {
            "status": "ok",
            "coingecko": {"used": 100, "limit": 500000},
            "degraded_investigations": True,
        }
    )
    worker = _worker(transport, backend)
    chat_id = _unique_chat_id()
    try:
        for _ in range(TELEGRAM_INVESTIGATIONS_PER_HOUR):
            assert check_chat_rate(chat_id)["allowed"] is True
        worker.handle_update(_message(chat_id, f"/investigate {MINT}"))
    finally:
        circuit_breaker.reset_rate_limits()
    assert "3 per hour" in transport.sent[0]
    assert backend.investigate_calls == []


# -- degraded could_not_run: the report is delivered, never "still running" -

def test_formatter_could_not_run_renders_report_not_running():
    record = _degraded_record(status="could_not_run")
    messages = format_investigation_summary(record, ORIGIN)
    assert "could not run" in messages[0].lower()
    assert "still running" not in messages[0]
    assert "Degraded investigation" in messages[0]
    assert f"{ORIGIN}/investigations/inv1" in messages[0]
    # The boundary is intact: a genuinely running record still
    # renders as still running.
    running = format_investigation_summary(
        _degraded_record(status="running"), ORIGIN
    )
    assert "still running" in running[0]


def test_worker_degraded_could_not_run_delivers_report():
    transport = FakeTransport()
    backend = FakeBackend(
        {"status": "ok", "degraded_investigations": True},
        record=_degraded_record(status="could_not_run"),
    )
    worker = _worker(transport, backend)
    worker.handle_update(_message(_unique_chat_id(), f"/investigate {MINT}"))
    assert backend.investigate_calls == [MINT]
    assert "CoinGecko data is unavailable" in transport.sent[0]
    assert "could not run" in transport.sent[1].lower()
    assert "still running" not in " ".join(transport.sent)
    assert "Degraded investigation" in transport.sent[1]


# -- /health advertises degraded support exactly when wired -----------------

def _health_config(tmp_path) -> BackendConfig:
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


def test_health_advertises_degraded_by_default(tmp_path):
    # Production wiring: no injected runner → the real degraded
    # runner is the default, so /health advertises it.
    app = create_app(config=_health_config(tmp_path), store=MemoryStore())
    body = TestClient(app).get("/health").json()
    assert body["degraded_investigations"] is True


def test_health_flag_false_with_injected_runner_and_no_degraded_runner(
    tmp_path,
):
    app = create_app(
        config=_health_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    body = TestClient(app).get("/health").json()
    assert body["degraded_investigations"] is False


def test_health_flag_true_with_explicit_degraded_runner(tmp_path):
    app = create_app(
        config=_health_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
        degraded_runner=lambda m, p, r: {},
    )
    body = TestClient(app).get("/health").json()
    assert body["degraded_investigations"] is True
