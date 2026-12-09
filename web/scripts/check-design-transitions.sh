#!/bin/sh
# Forbid NEW `transition-colors` / `transition-all` in web/app/** and
# web/components/** (DESIGN.md, Enforcement).
#
# The vague transition utilities are banned for new code: exact
# transition properties are required (emil motion rules, DESIGN.md).
# A grandfathered baseline of 14 `transition-colors` sites exists on
# origin/main (90ede9c), every one of them hover colour feedback on
# an interactive element (nav link, tab, clickable row, button,
# checkbox), which rule 3 explicitly allows. `transition-all` has a
# zero baseline.
#
# This check FAILS if:
#   - any baseline file contains MORE occurrences than its baseline
#     count (a new occurrence in a file that already has some), or
#   - the pattern appears in ANY file outside the baseline list
#     (a new occurrence in a new place), or
#   - any `transition-all` appears anywhere in the two trees.
# Removing a baseline occurrence is always allowed; adding one is
# never allowed without a founder decision that updates the baseline
# in DESIGN.md and here together.
#
# Usage: sh scripts/check-design-transitions.sh  (run from anywhere;
#        wired into `npm run lint` in web/package.json, hence into the
#        frontend-validation CI job).
set -eu

# Anchor at web/ regardless of the caller's working directory.
cd "$(dirname "$0")/.."

fail=0

# --- transition-colors: per-file baseline ("<count> <path>", web-relative) ---
baseline="2 components/AppNav.tsx
2 components/HistoryList.tsx
1 components/RecentInvestigations.tsx
2 components/ReportView.tsx
2 components/SpineRail.tsx
2 components/UnderstandVerify.tsx
1 components/ui/button.tsx
3 components/ui/telemetry.tsx"

# Count fixed-string occurrences in one file (0 when absent/missing).
count_in() {
  grep -o -F "$1" "$2" 2>/dev/null | wc -l | tr -d ' '
}

# Per-file baseline counts (heredoc redirect: loop runs in this shell,
# so fail=1 set inside it survives).
while IFS= read -r line; do
  [ -z "$line" ] && continue
  allowed=${line%% *}
  file=${line#* }
  actual=$(count_in "transition-colors" "$file")
  if [ "$actual" -gt "$allowed" ]; then
    echo "FAIL: $file has $actual 'transition-colors' occurrence(s) (baseline $allowed) — new usage is forbidden (DESIGN.md)." >&2
    fail=1
  fi
done <<EOF
$baseline
EOF

# Any occurrence in a file OUTSIDE the baseline list is a new violation.
baseline_files=$(printf '%s\n' "$baseline" | awk 'NF {print $2}' | tr '\n' ' ')
found_files=$(grep -rl -F "transition-colors" app components 2>/dev/null || true)
for f in $found_files; do
  case " $baseline_files " in
    *" $f "*) ;;
    *)
      echo "FAIL: $f contains 'transition-colors' but is not in the grandfathered baseline — new usage is forbidden (DESIGN.md)." >&2
      fail=1
      ;;
  esac
done

# transition-all: zero baseline, anywhere in the two trees.
all_hits=$(grep -rn -F "transition-all" app components 2>/dev/null || true)
if [ -n "$all_hits" ]; then
  echo "FAIL: 'transition-all' is forbidden in web/app/** and web/components/** (baseline zero, DESIGN.md):" >&2
  echo "$all_hits" >&2
  fail=1
fi

if [ "$fail" -ne 0 ]; then
  echo "check-design-transitions: FAILED — see above." >&2
  exit 1
fi

total=$(grep -r -o -F "transition-colors" app components 2>/dev/null | wc -l | tr -d ' ')
echo "check-design-transitions: OK — $total grandfathered 'transition-colors' occurrence(s), 0 'transition-all'."
exit 0
