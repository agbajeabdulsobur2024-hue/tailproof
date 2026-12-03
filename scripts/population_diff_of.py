#!/usr/bin/env python3
"""Diff Old Faithful `pumpswap-scan` plugin output against the Bitquery
expected set for a slot range.

Usage:
  population_diff_of.py <out_prefix> <start_slot> <end_slot>
    [--expected research/population/evidence/bitquery_create_pool_expected_20261001.json]
    [--blocks]   # also check .blocks.jsonl coverage for the requested range

Join key: (signature, pool). Slot, base_mint and quote_mint must agree.
Path is normalised for comparison only (plugin "2" == Bitquery "[]";
plugin "2.0" == Bitquery "[2]"); a mismatch in path alone is reported,
not counted as a missing record.

Exit 0 when: every expected successful record in range is matched,
no extra successful records, no decoding failures recorded by the
plugin. Otherwise exit 1 and print the discrepancy table.
"""
import json
import sys
from pathlib import Path

EXPECTED_DEFAULT = (
    Path(__file__).resolve().parent.parent
    / "research" / "population" / "evidence"
    / "bitquery_create_pool_expected_20261001.json"
)


def norm_path_plugin(p: str) -> str:
    return "[]" if "." not in p else f"[{p.split('.')[0]}]"


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    prefix, start, end = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    rest = [a for a in sys.argv[4:] if a != "--blocks"]
    expected_path = Path(rest[0]) if rest else EXPECTED_DEFAULT
    check_blocks = "--blocks" in sys.argv

    expected = [r for r in json.loads(expected_path.read_text())
                if r["success"] and start <= r["slot"] < end]
    exp_by_key = {(r["signature"], r["pool"]): r for r in expected}

    got = []
    cp = Path(f"{prefix}.create_pool.jsonl")
    if cp.exists():
        got = [json.loads(line) for line in cp.read_text().splitlines() if line.strip()]
    got = [r for r in got if start <= r["slot"] < end]
    got_by_key = {(r["signature"], r["pool"]): r for r in got}

    matched, missing, extra, path_mismatch, field_mismatch = [], [], [], [], []
    for key, e in exp_by_key.items():
        g = got_by_key.get(key)
        if g is None:
            missing.append(e)
        else:
            matched.append((e, g))
            if norm_path_plugin(g["path"]) != e["call_path"]:
                path_mismatch.append((e, g))
            if (g["slot"] != e["slot"] or g["base_mint"] != e["base_mint"]
                    or g["quote_mint"] != e["quote_mint"]):
                field_mismatch.append((e, g))
    for key, g in got_by_key.items():
        if key not in exp_by_key:
            extra.append(g)

    failed = [r for r in got if not r["success"]]
    dupes = len(got) - len(got_by_key)

    print(f"range: [{start}, {end})  expected successful: {len(expected)}  "
          f"plugin records in range: {len(got)}")
    print(f"matched: {len(matched)}  missing-from-OF: {len(missing)}  "
          f"extra-vs-Bitquery: {len(extra)}  failed-tx records: {len(failed)}  "
          f"duplicate keys: {dupes}")
    print(f"path mismatches (record matched, path differs): {len(path_mismatch)}  "
          f"field mismatches (slot/mints differ): {len(field_mismatch)}")
    for e in missing:
        print(f"  MISSING  slot={e['slot']} pool={e['pool']} sig={e['signature'][:16]}... path={e['call_path']}")
    for g in extra:
        print(f"  EXTRA    slot={g['slot']} pool={g['pool']} sig={g['signature'][:16]}... path={g['path']} success={g['success']}")
    for e, g in path_mismatch:
        print(f"  PATHDIFF slot={e['slot']} pool={e['pool']} expected={e['call_path']} got={g['path']}")
    for e, g in field_mismatch:
        print(f"  FIELDDIFF slot={e['slot']} pool={e['pool']} exp slot/mints={e['slot']}/{e['base_mint'][:8]}/{e['quote_mint'][:8]} got={g['slot']}/{g['base_mint'][:8]}/{g['quote_mint'][:8]}")
    for r in failed:
        print(f"  FAILED-TX slot={r['slot']} pool={r['pool']} sig={r['signature'][:16]}... path={r['path']}")

    if check_blocks:
        bp = Path(f"{prefix}.blocks.jsonl")
        seen = [json.loads(l) for l in bp.read_text().splitlines() if l.strip()] if bp.exists() else []
        slots = {r["slot"] for r in seen}
        skipped = sum(1 for r in seen if r["skipped"])
        print(f"coverage: requested={end - start} slots seen={len(seen)} "
              f"skipped={skipped} blocks={len(seen) - skipped} "
              f"missing_slots={sorted(set(range(start, end)) - slots)[:10]}")

    ok = not missing and not extra and not field_mismatch and not failed and dupes == 0
    print("VERDICT:", "CLEAN — plugin reproduces the expected set for this range"
          if ok else "DISCREPANCIES FOUND — see above")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
