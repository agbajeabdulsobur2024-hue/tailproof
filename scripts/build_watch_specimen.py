"""Build the judge-page watch-rule specimen from recorded data.

Replay, not a live run: the rule "Alert me if the price moves
10% from the baseline" is applied by the real deterministic
detector (backend.monitoring.detect_events) to recorded JOB
observations already stored in this repo (evidence/checks/* and
the retired 3 Dec judge fixture). Every value, timestamp and
source file is copied from those records; nothing is invented.
Output: web/lib/watch-specimen.json.
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.monitoring import detect_events, extract_observation
from backend.watch_rules import check_log, parse_watch_rule, withheld_claim

SOURCES = [
    "evidence/checks/20261203T075043Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T075147Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T075256Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T075830Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T082100Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T082638Z_check-9Pq7aLAb.json",
    "evidence/checks/20261203T082911Z_check-9Pq7aLAb.json",
    "evidence/judge/job-fixture-aa440eb7-2026-12-03.json",
]

RULE_TEXT = (
    "Alert me if the price moves 10% from the baseline, "
    "check every hour for 7 days"
)


def main() -> None:
    preview = parse_watch_rule(RULE_TEXT, now="2026-12-03T07:50:43Z")
    subscription = {
        "subscription_id": "recorded-specimen",
        "owner": "recorded-specimen",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": None,
        "conditions": preview["conditions"],
        "baseline_observation_id": None,
    }
    observations = []
    for index, source in enumerate(SOURCES):
        record = json.loads((ROOT / source).read_text())
        report = record.get("report") or record
        observation = extract_observation(
            report,
            subscription_id="recorded-specimen",
            owner="recorded-specimen",
            investigation_id=record.get("investigation_id"),
            observed_at=report.get("generated_at_utc"),
        )
        observation["observation_id"] = f"recorded-{index}"
        observation["source_file"] = source
        observations.append(observation)
    baseline = observations[0]
    subscription["baseline_observation_id"] = baseline["observation_id"]
    events = []
    for observation in observations[1:]:
        found, _incomparable = detect_events(
            subscription, baseline, observation,
            detected_at=observation["observed_at"],
        )
        events.extend(found)
    log = check_log(subscription, observations, events)
    for entry, observation in zip(log, observations):
        entry["source_file"] = observation["source_file"]
    demo = json.loads((ROOT / "web/lib/job-fixture.json").read_text())
    specimen = {
        "kind": "recorded_replay",
        "label": (
            "Recorded replay — not a live subscription, and no "
            "alert went out. The rule below was applied by "
            "Tailproof's deterministic detector to JOB "
            "observations already stored on 3 December 2026, "
            "minutes apart — not hourly checks. The rule as "
            "written says check every hour; this replay applies "
            "the detector to those stored observations. Values "
            "and timestamps are copied from those records."
        ),
        "token": "DogWifJob (JOB)",
        "mint": subscription["mint"],
        "preview": preview,
        "check_log": log,
        "withheld": withheld_claim(demo.get("report")),
        "receipt": {
            "investigation_id": demo.get("investigation_id"),
            "generated_at_utc": (demo.get("report") or {}).get(
                "generated_at_utc"),
            "evidence_entries": (demo.get("report") or {}).get(
                "evidence_entries") or [],
        },
    }
    out = ROOT / "web/lib/watch-specimen.json"
    out.write_text(json.dumps(specimen, indent=2) + "\n")
    print(f"wrote {out} entries={len(log)} events={len(events)}")
    for entry in log:
        print(entry["checked_at"], entry["status"], entry["reason"])


if __name__ == "__main__":
    main()
