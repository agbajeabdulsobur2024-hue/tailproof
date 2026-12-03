# CoinGecko usage statement — fix workstream `fix/gemini-tool-schema`

**Date:** 3 Dec 2026
**Workstream:** Gemini defect fix (Defects 1–6), hung-investigation P0,
customer-facing information audit implementation.
**Branch:** `fix/gemini-tool-schema` (worktree
`~/workspace/tailproof-gemini-fix`, never main).

## Statement

**This workstream made zero live CoinGecko requests.** No live
investigation runs, no live endpoint probes, no live verification
calls, and no use of the CoinGecko connector or API key at any point
in this workstream — including while testing the Gemini fix, the hung
investigation, and the layout fixes.

## What was used instead

- **Gemini fix:** mocked `urlopen` capturing the request payload
  (no network); Gemini's documented schema subset verified by
  reading Google's public API reference pages only.
- **Hung investigation:** the fake engine runner (`_fake_runner`)
  and an in-memory store with scripted save failures; no engine run.
- **Layout (Defect 6):** a static local HTML reproduction of the
  investigation page rendered in a local headless browser from
  `file://` — no backend, no API calls.
- **Full test suites:** all offline. The one live-engine test is
  gated behind `TAILPROOF_LIVE_TEST=1`; that variable was never set
  in this workstream, and the test reports as skipped in every run
  (e.g. 729 passed, 1 skipped). All CoinGecko client tests use
  scripted fake transports.
- **No deployed-app calls:** this workstream never curled or opened
  the Railway app, never started the backend server against real
  services, and never read the deployed accounting file.

## Reconciliation relevance

The +74 unattributed successful CoinGecko requests since 11:13 UTC
(3 Dec 2026) reported by the reconciliation workstream are **not**
from this workstream. No keys were rotated, no counters were reset,
no accounting records were modified, and no production
infrastructure was touched.

## Compliance

From 3 Dec 2026 ~12:47 WAT, per the founder's priority order: no
live CoinGecko probes from this workstream. Offline tests, code
review, and planning only.
