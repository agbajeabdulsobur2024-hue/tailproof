"""Judge verification CLI (insights-programme lane 7).

Two entry points, both $0, no keys, no sign-in:

- ``python scripts/judge.py fixture [--json]``
  Replay the frozen demo JOB investigation
  (``7d9b7560e66d43beaeb0bc0062ca3cdb``) and print its
  classifications table. Reads only the committed fixture file
  (``evidence/judge/job-fixture-7d9b7560.json``) — zero network
  calls, so it runs with the providers disabled or the network
  unavailable. ``--json`` prints the frozen record instead.

- ``python scripts/judge.py live [--base-url URL]``
  Run a live JOB investigation against the app at ``--base-url``
  (default: the deployed app) through the same web-to-agent path
  the judge page uses — POST /api/assistant with ``async_turn``,
  poll the turn until the linked agent task reports an
  investigation id — then print the elapsed time and the
  classifications table from the completed report. Target: 60–90
  seconds end to end. One live run costs one investigation's
  provider calls (68 CoinGecko calls on the 10 Dec 2026
  regeneration run; a warm run with checkpoints present costs
  fewer); that is the cost of the live judge path itself, not an extra.

No score, no safe/scam verdict, ever. The table is a projection
of the stored record (see ``backend.judge.classifications_table``).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_REPO_ROOT / "src"))

from backend.judge import (  # noqa: E402
    JOB_INVESTIGATION_ID,
    JOB_MINT,
    classifications_table,
    fixture_provenance,
    load_fixture_record,
)

DEFAULT_BASE_URL = (
    "https://accomplished-optimism-production-d09a7522.up.railway.app"
)
POLL_INTERVAL_S = 2.5
LIVE_TIMEOUT_S = 600


def _print_table(record: dict) -> None:
    rows = classifications_table(record)
    report = record["report"]
    print(f"investigation: {record['investigation_id']}")
    print(f"mint: {record['mint']}")
    print(f"token: {report['identity']['name']} / {report['identity']['symbol']}")
    print(f"generated: {report['generated_at_utc']}")
    print(f"verdict: {record['verdict']}")
    print()
    print("classifications:")
    for i, row in enumerate(rows, 1):
        print(f"  {i}. [{row['level']}] {row['subject']}")
        print(f"     {row['figure']} — {row['detail']}")
    print()
    print("no score. no safe/scam verdict. no risk conclusion is drawn.")


def cmd_fixture(args: argparse.Namespace) -> int:
    record = load_fixture_record()
    if args.json:
        print(json.dumps(record, indent=2, sort_keys=True))
        return 0
    provenance = fixture_provenance()
    print("fixture replay — frozen demo JOB record (zero network calls)")
    print(f"fixture sha256: {provenance['fixture_sha256']}")
    print(f"source: {provenance['source_url']}")
    print(f"fetched: {provenance['fetched_at_utc']}")
    print()
    _print_table(record)
    return 0


def _http_json(
    url: str, method: str = "GET", payload: dict | None = None
) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:500]
        raise SystemExit(f"HTTP {exc.code} on {method} {url}: {body}") from exc


def cmd_live(args: argparse.Namespace) -> int:
    base = args.base_url.rstrip("/")
    started = time.monotonic()
    turn = _http_json(
        f"{base}/api/assistant",
        method="POST",
        payload={
            "message": f"Investigate {JOB_MINT}",
            "mint": JOB_MINT,
            "async_turn": True,
        },
    )
    turn_id = turn["turn_id"]
    print(f"live run started — turn {turn_id}")
    print(f"mint: {JOB_MINT} (JOB)")
    print("polling the agent task (same path as the /judge page)…")
    investigation_id: str | None = None
    last_stage = ""
    while time.monotonic() - started < LIVE_TIMEOUT_S:
        view = _http_json(f"{base}/api/assistant/turns/{turn_id}")
        stage = (view.get("progress") or {}).get("state_label") or view.get(
            "state"
        )
        if stage and stage != last_stage:
            print(f"  [{time.monotonic() - started:6.1f}s] {stage}")
            last_stage = stage
        linked = view.get("linked_task") or {}
        if linked.get("investigation_id"):
            investigation_id = linked["investigation_id"]
            break
        if view.get("state") in ("failed", "cancelled"):
            raise SystemExit(
                f"turn {view.get('state')}: {view.get('error')}"
            )
        time.sleep(POLL_INTERVAL_S)
    if not investigation_id:
        raise SystemExit(
            f"no investigation id after {LIVE_TIMEOUT_S}s — "
            "the live run did not complete"
        )
    # Handover is not completion: the linked task only started the
    # investigation. Poll the record (the report page's contract)
    # until it reaches completed/failed, then report the full
    # end-to-end time.
    print("  investigation started — waiting for the report to land…")
    while time.monotonic() - started < LIVE_TIMEOUT_S:
        record = _http_json(
            f"{base}/api/investigations/{investigation_id}"
        )
        if record.get("status") in ("completed", "failed"):
            break
        time.sleep(POLL_INTERVAL_S)
    else:
        raise SystemExit(
            f"investigation {investigation_id} did not complete "
            f"within {LIVE_TIMEOUT_S}s"
        )
    if record.get("status") != "completed":
        raise SystemExit(
            f"investigation {investigation_id} ended "
            f"{record.get('status')}: {record.get('error')}"
        )
    if not record.get("report"):
        raise SystemExit(
            f"investigation {investigation_id} completed with no report"
        )
    elapsed = time.monotonic() - started
    print()
    print(f"live run complete in {elapsed:.1f}s (target 60–90s)")
    print(f"investigation: {investigation_id}")
    if investigation_id != JOB_INVESTIGATION_ID:
        print(
            "note: a fresh live run has a new investigation id — "
            "the frozen replay keeps 7d9b7560…ca3cdb."
        )
    print()
    _print_table(record)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_fixture = sub.add_parser(
        "fixture", help="replay the frozen JOB record (zero network)"
    )
    p_fixture.add_argument(
        "--json", action="store_true", help="print the frozen record"
    )
    p_fixture.set_defaults(func=cmd_fixture)
    p_live = sub.add_parser(
        "live", help="run a live JOB investigation and time it"
    )
    p_live.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="app base URL (default: the deployed app)",
    )
    p_live.set_defaults(func=cmd_live)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
