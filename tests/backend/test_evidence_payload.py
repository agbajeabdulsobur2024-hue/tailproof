"""Raw-payload citation tests (insight 05).

Covers: every citation resolves to a stored payload (endpoint
URL, UTC timestamp, raw JSON excerpt, payload hash); a citation
with no payload is reported as missing, never silently dropped;
a ledgered file absent from disk is reported as missing_file; a
tampered file is reported as a hash mismatch and never served;
path traversal is refused; and the router serves the citations
list and the raw payload over HTTP.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.evidence_payload import (
    build_citation,
    build_evidence_router,
    collect_ref_strings,
    extract_endpoint_url,
    parse_evidence_ref,
    read_payload,
    resolve_citations,
)
from backend.store import MemoryStore, new_investigation
from tailproof.experiments.evidence import EvidenceStore

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"

IDENTITY_PAYLOAD = {
    "endpoint": "https://api.coingecko.com/api/v3/coins/solana",
    "mint": JOB_MINT,
    "network": "solana",
    "observed_at_utc": "2026-12-03T07:51:42Z",
    "pages_fetched": 2,
    "pools": [{"address": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"}],
}

WALK_PAYLOAD = {
    "signatures": [
        {"signature": "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"}
    ]
}


@pytest.fixture()
def evidence(tmp_path):
    """An evidence dir with two stored payloads, plus a record."""
    store = EvidenceStore(tmp_path / "evidence")
    identity = store.store(
        json.dumps(IDENTITY_PAYLOAD, indent=2, sort_keys=True).encode(),
        label="coingecko-token-pools-9Pq7aLAb",
        suffix=".json",
        note=(
            "CoinGecko token→pools response for mint "
            f"{JOB_MINT} (endpoint "
            "https://api.coingecko.com/api/v3/coins/solana, 2 page(s))"
        ),
        timestamp="20261203T075142Z",
    )
    walk = store.store(
        json.dumps(WALK_PAYLOAD, indent=2, sort_keys=True).encode(),
        label="walk-page-HAUVBmNt-DdMN1AS2-p1",
        suffix=".json",
        note=(
            "getSignaturesForAddress page 1 for vault "
            "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
        ),
        timestamp="20261203T075144Z",
    )
    record = new_investigation(JOB_MINT, None)
    record["status"] = "completed"
    record["evidence_entries"] = [identity.as_dict(), walk.as_dict()]
    record["report"] = {
        "mint": JOB_MINT,
        "findings": [
            {
                "label": "F1",
                "subject": "identity",
                "text": "Identity resolved.",
                "evidence_refs": [
                    f"evidence {identity.filename} sha256 {identity.sha256}",
                    # A claim resting on a payload that was never stored.
                    "evidence 20261203T075200Z_never-stored.json sha256 "
                    + "b" * 64,
                ],
                "limitation": None,
            }
        ],
        "liquidity_observations": [
            {
                "pool": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
                "boundary_liquidity_usd": "131859.82",
                "evidence_refs": [
                    f"evidence {walk.filename} sha256 {walk.sha256}",
                    "boundary tx 52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
                ],
            }
        ],
    }
    return {
        "dir": tmp_path / "evidence",
        "store": store,
        "identity": identity,
        "walk": walk,
        "record": record,
    }


# -- ref parsing ---------------------------------------------------------------

def test_parse_evidence_ref():
    parsed = parse_evidence_ref(
        "evidence 20261203T075142Z_x.json sha256 " + "a" * 64
    )
    assert parsed == ("20261203T075142Z_x.json", "a" * 64)
    assert parse_evidence_ref("boundary tx " + "5" * 88) is None
    assert parse_evidence_ref("pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8") is None
    assert parse_evidence_ref("") is None


def test_collect_ref_strings(evidence):
    refs = collect_ref_strings(evidence["record"])
    assert any("never-stored" in r for r in refs)
    assert any("boundary tx" in r for r in refs)


def test_extract_endpoint_url_from_payload_and_note():
    assert (
        extract_endpoint_url(
            json.dumps(IDENTITY_PAYLOAD),
            "CoinGecko token→pools response (endpoint https://example.com/x, 2 page(s))",
        )
        == "https://api.coingecko.com/api/v3/coins/solana"
    )
    assert (
        extract_endpoint_url(
            json.dumps({"no": "endpoint"}),
            "something (endpoint https://example.com/y)",
        )
        == "https://example.com/y"
    )
    assert extract_endpoint_url("{}", "no url here") is None


# -- resolution ------------------------------------------------------------------

def test_every_citation_resolves_to_a_stored_payload(evidence):
    citations = resolve_citations(evidence["record"], evidence["dir"])
    by_filename = {c["filename"]: c for c in citations}
    identity = by_filename[evidence["identity"].filename]
    assert identity["status"] == "resolved"
    assert identity["endpoint_url"] == (
        "https://api.coingecko.com/api/v3/coins/solana"
    )
    assert identity["timestamp_utc"] == evidence["identity"].timestamp_utc
    assert identity["sha256"] == evidence["identity"].sha256
    assert identity["excerpt"]["text"].startswith("{")
    assert "api.coingecko.com" in identity["excerpt"]["text"]
    walk = by_filename[evidence["walk"].filename]
    assert walk["status"] == "resolved"
    assert walk["endpoint_url"] is None  # on-chain artifact: no URL
    assert walk["source"] == "Solana RPC getSignaturesForAddress"
    assert "52uZBtUy" in walk["excerpt"]["text"]


def test_citation_with_no_payload_is_reported_missing(evidence):
    citations = resolve_citations(evidence["record"], evidence["dir"])
    missing = [c for c in citations if c["status"] == "missing"]
    assert len(missing) == 1
    assert missing[0]["filename"] == "20261203T075200Z_never-stored.json"
    assert "no stored evidence file" in missing[0]["reason"]
    # The missing citation is IN the list — never silently dropped.
    assert len(citations) == 3


def test_ledgered_file_absent_from_disk_is_missing_file(evidence, tmp_path):
    record = dict(evidence["record"])
    record["evidence_entries"] = list(evidence["record"]["evidence_entries"])
    # Point the record at an empty evidence dir: entries exist,
    # files do not.
    citations = resolve_citations(record, tmp_path / "empty-evidence")
    entry_citations = [
        c
        for c in citations
        if c["filename"] in {evidence["identity"].filename, evidence["walk"].filename}
    ]
    assert len(entry_citations) == 2
    assert all(c["status"] == "missing_file" for c in entry_citations)
    assert all(c["excerpt"] is None for c in entry_citations)
    assert all("not present" in (c["reason"] or "") for c in entry_citations)


def test_tampered_file_is_hash_mismatch_not_served(evidence):
    path = evidence["dir"] / evidence["walk"].filename
    path.write_bytes(b'{"tampered": true}')
    citations = resolve_citations(evidence["record"], evidence["dir"])
    walk = next(
        c for c in citations if c["filename"] == evidence["walk"].filename
    )
    assert walk["status"] == "hash_mismatch"
    assert walk["excerpt"] is None
    with pytest.raises(ValueError, match="sha256 mismatch"):
        read_payload(
            evidence["dir"],
            evidence["walk"].filename,
            expected_sha256=evidence["walk"].sha256,
        )


def test_read_payload_refuses_traversal(evidence):
    for bad in ("../secret.json", "sub/file.json", "/etc/passwd", ""):
        with pytest.raises((ValueError, FileNotFoundError)):
            read_payload(evidence["dir"], bad)


def test_read_payload_round_trips(evidence):
    data = read_payload(
        evidence["dir"],
        evidence["identity"].filename,
        expected_sha256=evidence["identity"].sha256,
    )
    assert json.loads(data)["endpoint"] == (
        "https://api.coingecko.com/api/v3/coins/solana"
    )


# -- router ---------------------------------------------------------------------

@pytest.fixture()
def router_client(evidence):
    store = MemoryStore()
    store.save_investigation(evidence["record"])
    app = FastAPI()
    app.include_router(
        build_evidence_router(store, evidence["dir"])
    )
    return TestClient(app), evidence["record"]["investigation_id"]


def test_router_citations_endpoint(router_client):
    client, inv = router_client
    resp = client.get(f"/api/investigations/{inv}/citations")
    assert resp.status_code == 200
    citations = resp.json()
    assert len(citations) == 3
    assert {c["status"] for c in citations} == {"resolved", "missing"}
    resolved = [c for c in citations if c["status"] == "resolved"]
    assert all(c["excerpt"] is not None for c in resolved)


def test_router_raw_payload_endpoint(router_client, evidence):
    client, inv = router_client
    filename = evidence["identity"].filename
    resp = client.get(f"/api/investigations/{inv}/evidence/{filename}")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["X-Tailproof-Sha256"] == evidence["identity"].sha256
    assert resp.headers["X-Tailproof-Stored-At"] == evidence["identity"].timestamp_utc
    assert json.loads(resp.content)["endpoint"] == (
        "https://api.coingecko.com/api/v3/coins/solana"
    )
    # The served bytes hash to the ledgered sha256.
    assert (
        hashlib.sha256(resp.content).hexdigest()
        == evidence["identity"].sha256
    )


def test_router_unknown_investigation_and_file(router_client):
    client, inv = router_client
    assert client.get("/api/investigations/" + "0" * 32 + "/citations").status_code == 404
    assert (
        client.get(f"/api/investigations/{inv}/evidence/nope.json").status_code
        == 404
    )
    assert (
        client.get(f"/api/investigations/{inv}/evidence/..%2Fsecret.json").status_code
        in (400, 404)
    )


def test_router_refuses_file_not_in_this_record(router_client, evidence):
    # The walk file exists on disk for this record, but a file from
    # another investigation must not be servable under this id.
    client, inv = router_client
    other = evidence["store"].store(
        b'{"other": true}',
        label="other-investigation-file",
        suffix=".json",
        timestamp="20261203T080000Z",
    )
    resp = client.get(f"/api/investigations/{inv}/evidence/{other.filename}")
    assert resp.status_code == 404
