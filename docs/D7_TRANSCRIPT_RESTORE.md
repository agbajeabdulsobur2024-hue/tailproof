# D7 — Per-Investigation Transcript Restore

Date: 4 Dec 2026. Status: implemented on branch `fix/d7-transcript-restore`,
ready for review. Not merged, not deployed.

## Decision

The original session-canonical proposal is **rejected** (engineering,
product, and QA all agreed): a session's `current_investigation_id`
is a mutable pointer, so "latest session for investigation B" can
return a conversation mostly about token A — silent cross-token
misattribution. Other defects in that proposal: degraded restore
dropped the "Deterministic quote" label, retry corrupted restored
transcripts, tiebreaks were non-deterministic.

The selected approach is the **per-investigation append-only
transcript**: one transcript record per investigation, keyed by
investigation id, written once per turn, restored by the frontend
on mount.

## The 10 rules (as implemented)

1. **Storage.** Separate table `tailproof_transcripts`, one row per
   investigation: `id = investigation_id`, `data JSONB =
   {investigation_id, entries, created_at, updated_at}`. Never a
   field on the investigation record (whole-record terminal saves
   would clobber it; embedding bloats every investigation fetch).
   Store Protocol gains `get_transcript(investigation_id) ->
   dict | None` and `append_transcript(investigation_id, entries,
   *, supersede_last_assistant=False) -> dict`. Postgres append:
   `SELECT ... FOR UPDATE` + `UPDATE` in one connection/transaction
   (atomic). MemoryStore: lock-held append. The table is in
   `_SCHEMA` (`backend/store.py`).
2. **Entry shape.** User entry `{seq, role: "user", content, ts
   (server ms)}`; assistant entry `{seq, role: "assistant", content,
   ts, tool_calls, evidence_refs, provider, fallback,
   fallback_reason, superseded: false}`. `seq` is server-assigned,
   monotonic per investigation, assigned inside the atomic append,
   and keeps increasing across truncation. Never order by wall-clock
   `ts`.
3. **Write path.** Single append at the END of `handle_assistant`
   (`backend/assistant.py`), after the reply is computed: one
   (user, assistant) pair per turn — NOT user-at-start +
   assistant-at-end (that orphans a user entry on failure). Order:
   `save_session` FIRST, transcript append SECOND, best-effort: a
   transcript-append failure must NOT fail the turn (logged loudly,
   retried once, like `_save_terminal` in `backend/main.py`); a
   session-save failure still 503s with zero transcript entries.
   The two writes are non-atomic by design — no transaction spans
   the session + transcript tables; a crash between them leaves a
   saved session with no transcript entry for that turn, never a
   transcript entry with no session. Attribution: the pair goes to
   the FINAL `current_investigation_id` after the turn (post
   `investigate_token` rebind); fallback to the request's
   `investigation_id`; no investigation in context → skip silently,
   never crash.
4. **Cap.** 20 entries = 10 turns, matching `MAX_HISTORY_MESSAGES =
   20` (display and LLM context stay aligned). Truncate by pairs,
   never a single entry. The local transcript is uncapped, so a
   long conversation restores truncated to the last 10 turns.
   Boundary note: when a retry append pushes a full 10-turn record
   to 21 entries, the oldest *superseded* entry is dropped first,
   so the visible 10 turns stay intact; under the cap, superseded
   entries are always kept in the record.
5. **Retry rule.** Frontend sends `retry: true` on a retry turn
   (plumbed `send()` → `sendAssistantMessage` body →
   `AssistantRequest.retry: bool = False` → `handle_assistant`).
   Backend: when retry is true AND the last stored pair's user
   content equals the incoming message, mark that pair's assistant
   entry `superseded: true` and append ONLY the new assistant entry
   (no duplicate user entry). Otherwise (no match) append a normal
   pair. Superseded entries are kept in the record — except that at
   the 20-entry cap the oldest superseded entry may be dropped
   first — but EXCLUDED from the endpoint response. Session-messages duplicate behaviour
   on retry is pre-existing and unchanged (out of scope).
6. **LLM context seeding + rebind fix.** In `handle_assistant`
   after context resolution: (a) if the request's
   `investigation_id` differs from the session's
   `current_investigation_id` AND the old value is not None, clear
   `session["messages"]` (a None → new-id rebind mid-turn via
   `investigate_token` is NOT a clear); (b) if `session["messages"]`
   is empty and the session has a `current_investigation_id`, seed
   it from that investigation's transcript (last 20 entries,
   projected to `{role, content}` only — the projection prevents
   display-field leakage into the LLM). This makes a restored
   transcript actually usable for follow-ups and stops cross-token
   LLM pollution. Session history truncation is pair-aware (the
   plain `[-20:]` slice could strand an assistant entry at the
   front after seeding).
7. **Endpoint (one only).** `GET
   /api/investigations/{investigation_id}/transcript` →
   `{investigation_id, entries (superseded excluded, seq
   ascending), truncated: bool}`. 404 for unknown investigation
   (checked first); store failure via the existing `_store_503`
   path. One rewrite entry in `web/next.config.ts`. No list
   endpoint. `truncated` is true when the first returned entry has
   `seq > 1` (older turns were dropped by the cap).
8. **Frontend** (`web/components/AssistantPanel.tsx` +
   `web/lib/api.ts` + `web/lib/types.ts`): on mount, if the local
   transcript is empty, fetch the server transcript; emptiness is
   checked AGAIN at apply time (a message typed during a pending
   restore must not be clobbered); the autosend initial-question
   effect is gated until restore resolves (a new device's
   `AUTOSENT_KEY` is unset, so it would re-ask a question already
   in the restored transcript); restored entries are hydrated with
   advancing ids (`idRef`) and `fallbackReason` is set from restored
   fallback entries so the banner is correct; a quiet "Restored
   from server" note is shown (appending "showing the most recent
   10 turns" when truncated); a small start-fresh control clears
   the local transcript + stored session id + autosent flag; a
   non-empty local transcript is never overwritten — EXCEPTION: if
   the local entries are a prefix of the server entries by (role,
   content), the server log is adopted. The restored transcript is
   then saved to localStorage as usual.
9. **Pre-ship gap (honest label).** Turns before this ships have no
   server transcript; the endpoint returns `[]` for them. Stated
   here, not in the UI.
10. **Scope honesty.** Cross-device restore works only on Postgres
    (production). With MemoryStore, sessions and transcripts vanish
    on restart — same-process only.

## What is NOT verified locally (ready for review, not verified)

- Real-Postgres `JSONB` / `FOR UPDATE` behaviour: the Postgres
  path is tested against the fake connection in
  `tests/backend/test_store.py` (SQL shape, serialisation, row-lock
  select, insert-then-update). Live verification against real
  Postgres happens at Railway deploy (see `backend/README.md`).
  The first-insert race is verified only as a simulated
  interleaving on the fake connection (a concurrent first append
  committing between SELECT and INSERT); true
  concurrent-transaction serialisation on the row lock needs live
  Postgres.
- Cross-device restore: verified single-process only (fresh
  browser profile against a seeded local backend restores the
  server transcript; see Verification below). Two real devices
  against the deployed Postgres store is not verified here.
- Railway deploy + build-time rewrite: the rewrite entry is in
  `web/next.config.ts` and the production build passes locally;
  the deployed rewrite is not verified here.

## Verification (this branch, local)

- Full backend suite: see the implementation report (run with
  `~/workspace/tailproof/.venv/bin/python -m pytest`).
- New tests: `tests/backend/test_transcript.py` (27 tests: store
  concurrency/truncation/supersede for both stores, concurrent
  first appends, retry/new turn at the 20-entry cap dropping the
  oldest superseded entry first, Postgres first-insert race
  upsert, endpoint 404/`[]`/503 — including a get_transcript
  failure — /truncated flag, retry rule, append-failure-200,
  session-save-failure-503, tool-switch attribution,
  no-investigation no-write, seeding, rebind clear, None→new-id
  not-a-clear) plus the fake-cursor extension in
  `tests/backend/test_store.py`.
- Frontend: `tsc --noEmit`, `eslint`, and `next build` all pass.
- Render harness (`~/workspace/tailproof-terminal-plan/render.py`
  `--exercise-assistant-fallback`, fresh browser profile, seeded
  local backend + 2-turn server transcript): 24/24 checks pass,
  zero console/page errors, zero failed requests; the screenshot
  shows the seeded turns restored with the "Restored from server"
  note and the "Start fresh" control, and the exercised fallback
  turn appended to the server transcript (6 entries, seq 1–6).
