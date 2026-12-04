"""Shared response contract (Phase E Tier 1, 1.3).

Covers: the ``{"data", "meta"}`` envelope shape, the meta
defaults (timestamps filled, coverage/limitations/evidence
present), explicit meta passthrough, and extra meta keys
(e.g. ``coingecko_budget``) preserved verbatim.
"""

from __future__ import annotations

from backend.response_contract import build_meta, envelope


def test_envelope_shape_with_defaults():
    wrapped = envelope({"hello": "world"})
    assert set(wrapped) == {"data", "meta"}
    assert wrapped["data"] == {"hello": "world"}
    meta = wrapped["meta"]
    assert set(meta) == {
        "as_of",
        "retrieved_at",
        "coverage",
        "limitations",
        "evidence",
    }
    assert meta["as_of"].endswith("Z")
    assert meta["retrieved_at"].endswith("Z")
    assert meta["coverage"] is None
    assert meta["limitations"] == []
    assert meta["evidence"] == []


def test_build_meta_keeps_explicit_values():
    meta = build_meta(
        as_of="2026-12-04T09:00:00Z",
        retrieved_at="2026-12-04T09:00:01Z",
        coverage="two stored reports",
        limitations=["partial window"],
        evidence=[{"ref": "abc", "source": "stored report"}],
    )
    assert meta["as_of"] == "2026-12-04T09:00:00Z"
    assert meta["retrieved_at"] == "2026-12-04T09:00:01Z"
    assert meta["coverage"] == "two stored reports"
    assert meta["limitations"] == ["partial window"]
    assert meta["evidence"] == [{"ref": "abc", "source": "stored report"}]


def test_envelope_preserves_explicit_meta_and_extra_keys():
    wrapped = envelope(
        [1, 2],
        {
            "as_of": "2026-12-04T09:00:00Z",
            "coverage": "stored reports",
            "coingecko_budget": {
                "allowed": True,
                "used": None,
                "limit": 500000,
                "reason": "unknown",
            },
        },
    )
    assert wrapped["data"] == [1, 2]
    assert wrapped["meta"]["as_of"] == "2026-12-04T09:00:00Z"
    assert wrapped["meta"]["coverage"] == "stored reports"
    assert wrapped["meta"]["coingecko_budget"]["allowed"] is True
    assert wrapped["meta"]["limitations"] == []
    assert wrapped["meta"]["evidence"] == []


def test_envelope_kwargs_fill_meta():
    wrapped = envelope(
        "x", coverage="c", limitations=["l1"],
    )
    assert wrapped["meta"]["coverage"] == "c"
    assert wrapped["meta"]["limitations"] == ["l1"]
