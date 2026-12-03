# Customer-Facing Information Audit — Tailproof

**Status:** READ-ONLY audit. No code changed, no implementation, no backend,
methodology, evidence-record, or API-contract change.
**Repo:** `~/workspace/tailproof`, main HEAD `022d21a`.
**Branch:** `info-audit/customer-facing` (this file only).
**Date:** 3 Dec 2026.
**Auditor's note:** every finding cites file and line at HEAD `022d21a`.
Screenshot mapping is by the *recorded contents* of the 3 Dec 2026
screenshot pass (frames i1, i2, i5, i7, i8, i9); the auditor has not seen
the image files, and the mapping says so wherever the recorded contents
do not individually describe the item.

## 0. The principle (drafted for founder approval for `docs/PRODUCT_PRINCIPLES.md`)

> **Tailproof's interface communicates what Tailproof knows, how well it
> knows it, and where its evidence ends — not how its backend is wired.**
> The customer sees the token's identity, pools, market activity, and
> liquidity, each with its evidence and its stated limits. They never see
> the machinery that produced it: no backend or API status, no service
> names, no database or infrastructure health, no implementation
> versions, no raw error traces or JSON, no debug output. When something
> is unavailable, incomplete, delayed, or degraded, the interface says
> so in plain language — what is missing, what it means for the finding,
> and what the user can do next. Uncertainty is never hidden to make an
> incomplete investigation look complete. Detailed diagnostics belong in
> server-side logs and internal monitoring, where operators can act on
> them, not in the customer interface. Technical-looking information is
> not removed for looking technical: token addresses, pool identifiers,
> transaction signatures, evidence references, and methodology
> disclosures are legitimate product information when presented
> appropriately — they are how the user checks the work.

## 1. Summary

| | Count |
|---|---|
| Internal-detail items found | **36** |
| Disposition: remove outright | 10 (2 of them partial — one clause inside a kept sentence) |
| Disposition: replace / reword in plain language | 26 |
| Items affirmed as legitimate product information (keep) | 19 (listed in §4) |

The single most common pattern is **raw backend strings rendered
verbatim**: the investigation error (`backend/main.py:202` stores
`str(exc)`), the market/liquidity error strings (`src/tailproof/market.py:167,201`,
`src/tailproof/identity/resolve.py:306`), and the API error parser
(`web/lib/api.ts:24`) that turns HTTP statuses and backend `detail`
fields into user-facing messages. Any fix must address the *source*
strings, not only the render sites — the same exception text reaches
the UI through four different components.

The second pattern is **operational metadata presented as product
content**: the backend health card, the monthly CoinGecko call budget,
and per-run CoinGecko call counts appear in three separate places
(sidebar, Recent rows, report footnote), although none of them is
evidence about the token.

The third pattern is **internal nomenclature in user-facing copy**:
the `D-19` decision ID (five sites), `provider-bounded`, `OHLCV`,
`reserve_in_usd`, `deterministic engine`, and the `backend`/`engine`
as actors in explanatory sentences.

Nothing in this inventory proposes hiding a genuine limitation. Every
replacement preserves the underlying disclosure (UNKNOWN, PARTIAL,
unavailable, stale) and, where the current text is the *only* carrier
of that disclosure, the replacement is written to carry it instead.

## 2. Inventory

Dispositions: **REMOVE** — delete from the customer-facing interface.
**REPLACE** — substitute the proposed customer-facing text; the
underlying fact or limitation must still be visible.

### A. Operational status and health

| ID | Location | What the user sees | Disposition / proposed replacement |
|---|---|---|---|
| A1 | `web/components/HealthStatus.tsx:31-32` | `Backend {status} · v{version}` — rendered as "Backend ok · v0.1.0" in the desktop sidebar. The founder-named case. | **REMOVE.** Delete the HealthCard from the sidebar. No replacement text: a healthy service needs no customer-facing announcement. |
| A2 | `web/components/HealthStatus.tsx:36-37` | `CoinGecko {used} / {limit} calls this month` (e.g. "CoinGecko 5,138 / 500,000 calls this month"). A monthly usage budget for Tailproof's own data-source account. | **REMOVE.** Not evidence about the token. No customer-facing replacement; the quota belongs in internal monitoring. |
| A3 | `web/components/HealthStatus.tsx:16` | `Backend status unknown — the API did not respond.` (HealthCard null state, when the health fetch fails.) | **REMOVE** with the card. If the service is unreachable, the user learns it where it affects them — the Recent unavailable state (A6) and the form error (B11) — in plain language. |
| A4 | `web/components/HealthStatus.tsx:57` | `Backend ok` / `Backend unreachable` (mobile top bar, `HealthDot`). | **REMOVE.** Same as A1, on mobile. The mobile top bar keeps the Tailproof mark only. |
| A5 | `web/components/AppShell.tsx:97,128` | `Checking backend…` (Suspense fallbacks while the health components load, desktop sidebar and mobile top bar). | **REMOVE** with the health components. A neutral skeleton is enough; nothing needs to say *what* is being checked. |
| A6 | `web/components/RecentInvestigations.tsx:46-48` | `Recent investigations are unavailable right now — the backend did not respond. Starting a new investigation will also fail until it is back; nothing here is cached or faked.` | **REPLACE.** Keep the unavailability, the consequence, and the "nothing cached or faked" honesty; drop the internal actor: "Recent investigations are unavailable right now — Tailproof couldn't load them. Starting a new investigation would fail too until the service is back; nothing here is cached or faked." |
| A7 | `web/components/InvestigationPage.tsx:93-97` | Load error: `The id may be unknown (investigations are lost when the backend restarts in local development), or the backend may be unreachable.` | **REPLACE.** "That investigation couldn't be loaded. The link may be wrong, or the investigation may no longer be available. Try again, or start a new investigation." The "lost on backend restart in local development" clause is a dev-environment detail and must go. |
| A8 | `web/app/not-found.tsx:10-11` | `If you followed an investigation link, the investigation may have been lost when the backend restarted.` | **REPLACE.** "If you followed an investigation link, that investigation may no longer be available." The restart/persistence model is internal. |

### B. Raw errors and traces rendered verbatim

Every item here has the same root cause: a backend exception or
provider error string is stored or forwarded unchanged and rendered
as user-facing text. The replacements below are written once per
render site; the durable fix is to stop the raw strings at the
source (`backend/main.py:202`, `src/tailproof/market.py:167,201`,
`src/tailproof/identity/resolve.py:306`, `web/lib/api.ts:24`) and
render a mapped, plain-language failure instead. The full technical
text stays in server-side logs.

| ID | Location | What the user sees | Disposition / proposed replacement |
|---|---|---|---|
| B1 | `web/components/InvestigationPage.tsx:147` | Failed investigation renders `{inv.error}` verbatim (`inv.error` is `str(exc)` from `backend/main.py:202`). | **REPLACE.** "This investigation failed, so no report was produced. The failure is recorded. Try again, or investigate a different mint." Keep the "recorded, not hidden" sentence already present. The exception text goes to server logs only. |
| B2 | `web/components/ReportView.tsx:207` | Liquidity observation: `Measurement failed: {obs.error}. No liquidity figure is reported for this pool.` | **REPLACE.** "We couldn't measure liquidity for this pool, so no figure is reported for it." The classification stays UNKNOWN (it already is — the finding row renders at level UNKNOWN). |
| B3 | `web/components/ReportView.tsx:661` | Same string as B2, second render site (Findings list): `The measurement failed ({obs.error}). No liquidity figure is reported for this pool.` | **REPLACE** with the B2 wording. Both sites must change together or the raw string survives in one of them. |
| B4 | `web/components/ReportView.tsx:807` | Market section: `Error: {m.error}` — verbatim provider text, e.g. `windowed volume lookup failed: …` (`src/tailproof/market.py:167`). | **REPLACE.** "Market data for this pool couldn't be retrieved, so no volume or trade count is shown for it." Trade count/volume stay absent (never zero) — the existing `Unknown — missing data is never zero` rendering already handles this. |
| B5 | `web/components/ReportView.tsx:1045` | Unknowns list: `Retrieval failure: {e}` — verbatim, e.g. `pool discovery failed: …` (`src/tailproof/identity/resolve.py:306`, via `src/tailproof/report.py:121-124`). | **REPLACE.** "Pool discovery failed for this check: the pool list may be incomplete, and no pool was measured from it." The limitation (possibly incomplete pool list) is preserved; the provider exception is not shown. |
| B6 | `backend/assistant.py:998-1001` | Provider-failure preamble, prepended to every fallback reply after a provider failure: `All configured LLM providers failed (gemini (400 INVALID_ARGUMENT …truncated error JSON…)); falling back to the stored report.` — raw provider error JSON dumped to the user (Defect 4). | **REPLACE.** "The AI assistant couldn't answer right now, so this reply quotes the investigation report directly." The quote provenance is preserved (and already restated by the label in B7); provider names and the raw error payload go to server logs only. |
| B7 | `backend/assistant.py:778-780` | Deterministic label prepended to every fallback reply: `Deterministic reply (no LLM configured) — quoted from the stored investigation report for mint …, not generated AI.` | **REPLACE.** Keep the provenance, drop the configuration fact: "Quoted from the investigation report — not generated by an AI model." This is the same wording the frontend banner (Defect 3) should use; the two must agree. |
| B8 | `backend/assistant.py:749-754` | No-investigation-in-context reply: `…and no LLM is configured, so I can only quote a stored investigation report.` | **REPLACE.** "No investigation is in context for this conversation yet, so I can only quote a stored investigation report. Send a token mint address to start an investigation, then ask about it." |
| B9 | `backend/assistant.py:762-767` | Failed-investigation reply: `Investigation {id} for mint {mint} failed: {record error}. No report was produced…` — renders the raw record error verbatim. | **REPLACE.** "That investigation failed, so no report was produced and there is nothing to quote. Try the investigation again, or investigate a different mint." |
| B10 | `web/components/AssistantPanel.tsx:488` | Assistant send failure renders `err.message` verbatim — from `web/lib/api.ts:24`, which returns `Request failed ({HTTP status})` or the backend's `detail`/`error` field unchanged. | **REPLACE.** "The assistant didn't answer. Try again." The retry button already exists beside it. HTTP statuses and backend detail strings never reach the user. |
| B11 | `web/components/MintForm.tsx:58-66` | Start-investigation failure renders `err.message` verbatim (same `api.ts:24` source); the fallback text is `Could not start the investigation. Is the backend running?` (L55). | **REPLACE.** "That investigation couldn't be started. Check the mint address and try again; if it keeps failing, try again in a moment." No HTTP status, no backend detail, no "is the backend running". |
| B12 | `web/components/RecentInvestigations.tsx:83-84` | Recent rows render the raw investigation error inline (`{inv.error}` in red, break-all) next to the verdict badge. | **REMOVE** from the row. The row already carries a `Failed` badge; the failure detail lives on the investigation page (B1's replacement). A raw exception in a list row is not evidence. |

### C. Usage metrics and operations metadata

| ID | Location | What the user sees | Disposition / proposed replacement |
|---|---|---|---|
| C1 | `web/components/ReportView.tsx:1081-1082` | Operations footnote: `{N} CoinGecko calls` / `CoinGecko calls unknown`, after "Investigation took {duration}s". | **REMOVE the call count only.** Keep "Investigation took {duration}s · generated {time}." Duration and generation time are about the investigation; the call count is Tailproof's own data-source consumption. |
| C2 | `web/components/RecentInvestigations.tsx:78-81` | Per-row `{N} CoinGecko calls` in every Recent list row. | **REMOVE.** Keep the timestamp and duration. (Note: the file's own comment at L21-22 claims there is "no operations metadata" in this list — the comment is stale; the calls are rendered.) |
| C3 | `web/app/page.tsx:45` | Home page: `An investigation takes about 25 seconds live and uses roughly 17 CoinGecko calls.` | **REMOVE the call count only.** "An investigation usually takes about 25 seconds." The number is also stale — the verified per-investigation cost on the deploy is 15 calls, not 17 — so the sentence is wrong as well as internal. |
| C4 | `web/components/ReportView.tsx:1061-1069` | `Engine output` — a collapsed `<details>` containing the raw engine markdown dump in a `<pre>`. | **REMOVE.** The same content is already rendered as the narrative report above it; the raw dump is a debug affordance, not product information. Evidence entries (filenames, sha256) remain in the Evidence section. |

### D. Internal naming and jargon in user-facing copy

| ID | Location | What the user sees | Disposition / proposed replacement |
|---|---|---|---|
| D1 | `web/components/ReportView.tsx:434,573,647,928,1029` | `D-19` — the internal decision ID — in five places: pool-strip caption ("measurable under D-19 scope"), KPI sub-label, Findings "Pool set" row ("D-19 measurable candidates"), pool-table badge ("Measurable (D-19)"), Unknowns list ("pools outside the D-19 scope"). | **REPLACE** at all five sites with plain scope language: "measurable under the current scope" / "Measurable" / "pools outside the measured scope". The scope limitation itself is preserved — only the internal ID goes. |
| D2 | `web/components/ReportView.tsx:647,1028` | `provider-bounded` — "The search is provider-bounded" / "The pool list is provider-bounded". | **REPLACE.** "The search covers the sources Tailproof can reach; an incomplete search is not proof no other pools exist." The incompleteness disclosure is preserved. |
| D3 | `web/components/InvestigationPage.tsx:19-20` | Running note: `…the backend does not stream live stage events in P0, so no stage is claimed here…` | **REPLACE.** "A live investigation takes about 25 seconds. The engine works through identity, market, liquidity, and classification; this page updates automatically when the report lands." Keep the honest "no stage is claimed" meaning without naming the backend or the milestone. |
| D4 | `web/components/ReportView.tsx:310-311` | Window coverage, unknown state: `Retrieval coverage is unknown for this window — the engine did not return a trade count or page count.` | **REPLACE.** "Retrieval coverage is unknown for this window — no trade or page count was recorded for it." The UNKNOWN disclosure is preserved; "the engine" as an actor goes. |
| D5 | `web/components/ReportView.tsx:879,1033` | `Current reserve_in_usd` — the raw snake_case API field name used as a visible label (market table and Unknowns list). | **RENAME** to "Current reserve (USD)". The UNRELIABLE warning beside it is kept unchanged — it is a meaningful data limitation. |
| D6 | `web/components/ReportView.tsx:894` | `OHLCV: {m.ohlcv_status}` — an unexplained acronym as a label. | **REPLACE.** "Price history: not available in this check." The unavailability disclosure is preserved in words the user can read; the acronym goes. (The About section already states "OHLCV was not available in this check" — that line should use the same plain wording.) |
| D7 | `web/components/AssistantPanel.tsx:401` | `via {m.provider}` — the provider name on every assistant message ("via deterministic-fallback", "via gemini"). | **REMOVE** the provider label. Provenance is already carried by the "deterministic quote" badge (D-affirmed, §4) when the reply is a quote; a generated reply needs no provider name. |
| D8 | `web/components/AssistantPanel.tsx:415-425` | Tool-call badges showing raw backend function names (e.g. `get_market_overview`) with a wrench icon. | **REPLACE** with plain-language activity labels ("Checked market data", "Looked up pool details") or remove the badges. The fact the assistant checked something is useful provenance; the function name is an implementation identifier. (No tool badges appear in any existing screenshot — fallback replies make zero tool calls — so this is currently latent.) |
| D9 | `web/components/EvidenceExplorer.tsx:148-151` | `Evidence is write-once in the backend store: a file's name and sha256 identify the exact bytes the finding rests on.` | **REPLACE.** "A file's name and sha256 hash identify the exact bytes the finding rests on. If a hash does not match, the evidence does not support the finding." The storage-architecture clause goes; the verification mechanism stays. |
| D10 | `web/components/MintForm.tsx:146` | `Try the JOB demo token — investigated end to end in the product milestone.` | **REPLACE.** "Try the JOB demo token — a completed example investigation." "Product milestone" is internal process language. |
| D11 | `web/app/page.tsx:45-46` | `The report is generated by the deterministic engine — the same engine behind every interface.` | **REPLACE.** Drop the clause entirely; the preceding sentence ("…reports exactly what the evidence establishes — and what it doesn't") already says what the user needs. "Deterministic engine" and "every interface" (Telegram/API/MCP do not exist yet) are internal architecture claims. |
| D12 | `web/app/page.tsx:69` | Covers strip: `Boundary measurement, walk, sha256 refs.` | **REWORD (borderline).** "Boundary measurement, walk, evidence files with verifiable hashes." The hash mechanism is legitimate methodology disclosure; the bare `sha256 refs` label is jargon in a one-line strip. The About section's fuller explanation stays. |

## 3. Where the strings come from (for the implementer)

The inventory above is organised by what the user sees. The
underlying sources, so the fix does not have to be repeated per
render site:

- **Investigation error:** `backend/main.py:202` stores
  `record["error"] = str(exc)`. Everything downstream (B1, B9, B12)
  renders that string. Map exceptions to a small set of
  plain-language failure kinds at the point of storage; keep the full
  exception in server logs.
- **Market / liquidity errors:** `src/tailproof/market.py:167`
  (`windowed volume lookup failed: {exc}`),
  `src/tailproof/market.py:201-204` (`current pool state lookup
  failed: {exc}`), `src/tailproof/identity/resolve.py:306`
  (`pool discovery failed: {exc}`). These are provider-exception
  strings. The report should carry a structured failure kind
  (which data, what it means) instead of the interpolated exception.
- **API error parser:** `web/lib/api.ts:24` returns `Request failed
  ({HTTP status})` or the backend's `detail`/`error` field verbatim.
  Every `catch (err) { setError(err.message) }` in the frontend then
  shows it. The parser should return a stable, plain-language
  message; the status and detail stay in the console/server log.
- **Assistant preamble and labels:** `backend/assistant.py:998-1001`
  (provider-failure preamble), `:778-780` (deterministic label),
  `:749-754` (no-context reply), `:762-767` (failed-investigation
  reply). These are backend strings that reach the UI inside
  `reply` — the fix is in the backend, not the panel.
- **Health endpoint contract:** `web/lib/types.ts:14-19`
  (`HealthResponse` carries `status`, `version`, CoinGecko
  `used`/`limit`). Removing the UI does not require changing the
  endpoint — the contract stays for internal monitoring; the
  frontend simply stops rendering it.

No backend architecture, investigation methodology, evidence record,
or API contract change is needed for any item in this inventory. The
changes are: stop rendering the health/usage components, map raw
errors to plain language at their source, and reword the listed
copy. (The fix workstream's immediate narrow scope — removing the
"Backend ok · v0.1.0" label and any backend/API/DB health indicators
from the UI now, frontend strings only — covers A1, A2, A4, A5 and
is consistent with this inventory; the broader replacements wait
for this audit.)

## 4. Affirmed keeps — legitimate product information, do not remove

These were examined and are **not** internal-detail leaks. They are
the evidence disclosures the principle requires, or legitimate
product information presented appropriately.

1. **Classification and evidence language:** VERIFIED / OBSERVED /
   INFERRED / UNKNOWN / PARTIAL / CURRENT / Complete badges and the
   "How to read a Tailproof report" disclosures (`web/app/page.tsx`,
   About section; `web/components/ReportView.tsx` verdict banner,
   KPI badges). The core of the product's honesty. Keep unchanged.
2. **Rules version:** "Rules version" (`ReportView.tsx:227-229`) and
   "At T, rules {version}" (`:561`). A methodology disclosure: which
   measurement rules produced the classification. Keep.
3. **Token, pool, and transaction identifiers:** mint, pool addresses,
   boundary transaction hashes, with Solscan links and copy buttons
   (`EvidenceExplorer.tsx`, `ReportView.tsx`, `InvestigationPage.tsx`).
   Keep — the user checks the work through these.
4. **Evidence references and hashes:** stored evidence files with
   filenames, sha256 hashes, sizes, and timestamps
   (`EvidenceExplorer.tsx`); "Evidence refs (N)" in assistant replies
   (`AssistantPanel.tsx:415-436`). Keep — with the Defect 5
   duplication fix already tracked separately, not this audit.
5. **"Deterministic quote" badge** (`AssistantPanel.tsx:404`). Keep:
   it is the provenance disclosure (the reply quotes the report), and
   it is what remains once the provider label (D7) and the
   configuration wording (B7) are removed.
6. **Source attribution:** "returned by CoinGecko" (`ReportView.tsx:630`)
   — naming the data source behind a finding. Keep. (Contrast A2/C1/C2:
   naming the source of evidence is legitimate; reporting the
   service's monthly call budget is not.)
7. **Freshness and scope:** "Generated {time} — the figures below are
   as of that check, not live" (verdict banner); "Historical findings —
   not current market conditions" (Recent list header); "Missing data is
   shown as unknown, never zero"; "No signal is validated. No numeric
   score." Keep all.
8. **Duration:** "Investigation took {duration}s" (report footnote),
   "6.5s" per Recent row, "takes about 25 seconds" (home page). How
   long the check took is about the investigation, not the machinery.
   Keep.
9. **Honest empty states:** "No investigations yet", "No market summary
   was produced for this check", "No on-chain transaction evidence was
   produced", "No evidence files were stored for this check." Keep.
10. **Deferred-capability honesty:** "Compare — Soon / Coming in a later
    milestone" (`AppShell.tsx`). A capability that does not exist is
    labelled, not faked and not silently absent. Keep.
11. **Plain-English validation:** mint validation messages
    (`web/lib/format.ts` `validateMint`) and the mint hint ("A base58
    Solana address, 32–44 characters…"). Keep.
12. **"Unknown — missing data is never zero"** for absent trade counts
    (`ReportView.tsx`). Keep.
13. **The UNRELIABLE reserve warning** beside the current reserve figure
    (`ReportView.tsx:884-888`). Keep unchanged; only the field-name
    label (D5) changes.
14. **"Page-capped fetch — a lower bound, not the window total"**
    (volume KPI and coverage bar). Keep.
15. **"No report was produced" / "The failure is recorded, not hidden"**
    (failed-investigation state). Keep the meaning; only the raw
    exception (B1) goes.
16. **"Nothing here is cached or faked"** (Recent unavailable state).
    Keep the sentence; only the "backend" clause (A6) goes.
17. **"Try asking" chips and follow-up suggestions** (assistant panel).
    Keep.
18. **"Checks run as described below; no risk conclusion is drawn"**
    (verdict) and "No numeric score, no Signal A outcome, no risk
    tier: no signal is validated." Keep.
19. **"Investigation {short id} · started {time}"** (report header).
    An identifier for the investigation the user is looking at. Keep.

## 5. Screenshot mapping

Frames are the six 1919px desktop captures from the 3 Dec 2026
screenshot pass: **i1** home top, **i2** home scrolled,
**i5** investigation top, **i7** coverage bar, **i8** pool strip,
**i9** assistant panel open. The auditor has not seen the image
files; the mapping below rests on the pass's recorded contents.
"In frame by construction" means the component renders the item on
that screen, although the recorded contents do not describe it
individually.

| Frame | Inventory items visible in it |
|---|---|
| i1 — home top | C3 + D11 (the "25 seconds … 17 CoinGecko calls … deterministic engine" line under the form); D12 ("sha256 refs" in the covers strip); D10 ("Try the JOB demo token" button, by construction); A1 + A2 (sidebar HealthCard — the desktop sidebar is persistent across all frames; the pass records "Backend ok · v0.1.0" and CoinGecko usage in the sidebar). |
| i2 — home scrolled | A1 + A2 (sidebar, as above); C2 (per-row "CoinGecko calls" in the Recent list, by construction); D12 (covers strip in full); B12 (no error text visible — all four listed rows are completed/running, so the raw-error render site is not exercised in this frame). |
| i5 — investigation top | A1 + A2 (sidebar); D1 (KPI "Pools" sub-label, "1 measurable under D-19 scope"); D7 (assistant panel in resting position — the "via deterministic-fallback" label is on the messages; the panel is visible in the frame). |
| i7 — coverage bar | A1 + A2 (sidebar); D5 ("Current reserve_in_usd $255,611.44 with warning" is explicitly in the recorded contents of the market metrics table); D6 (OHLCV line sits under the same table — in frame by construction, not individually described); B6 + B7 (assistant panel scrolled: the fallback replies' preamble and label are in the panel; the recorded contents describe long JSON error text clipped at the right edge); D7 ("via deterministic-fallback" on the messages). |
| i8 — pool strip | A1 + A2 (sidebar); D1 (pool-strip caption, "measurable under D-19 scope — marked in lime"); B6 + B7 + D7 (assistant panel scrolled, as in i7). |
| i9 — assistant panel open | A1 + A2 (sidebar); B6 (provider-failure preamble with the truncated error JSON — explicitly in the recorded contents: the banner reads "…not gener…" and "long JSON error text … clipped at the right edge"); B7 (the "Deterministic reply (no LLM configured)" label opening the replies); D7 ("via deterministic-fallback" on each assistant message); the "deterministic quote" badge (§4 item 5, keep). No tool-call badges appear (D8): the fallback replies make zero tool calls. |

## 6. Pending captures — screens with no screenshot

No screenshot exists for any of these; do not claim otherwise.
Captures must be of the real deployed app, unstaged, after the fix
where the item is a fix verification:

- **Mobile 360px, all screens** (home, investigation top, pool strip
  + coverage bar, assistant as sheet, evidence + market table) —
  blocked in both cloud environments; founder real-device capture.
- **Intermediate widths 768 / 1024 / 1280 / 1440** — same, if a
  resizable environment becomes available.
- **Empty states:** no investigations yet; no evidence files; no
  market summary; no on-chain transaction evidence.
- **Loading states:** investigation running (D3's running note);
  assistant "Checking the report…"; Suspense fallbacks (A5's
  replacement); Recent list loading skeleton.
- **Error states:** investigation failed (B1); load error (A7);
  assistant send error (B10); MintForm submit error (B11); Recent
  unavailable (A6); 404 page (A8); a failed market/liquidity
  measurement (B2–B4); a retrieval failure (B5); a failed-
  investigation assistant reply (B9); a no-context assistant reply
  (B8).
- **Report bottom:** the operations footnote (C1) and the collapsed
  "Engine output" (C4, expanded and collapsed).
- **Pool table** with the "Measurable (D-19)" badge (D1) and the
  Unknowns list (D1/D2/B5) — both below the fold in the captured
  frames.
- **Evidence section** with the "write-once" sentence (D9).
- **WindowCoverage unknown state** (D4) — needs a window with no
  trade/page count.
- **Tool-call badges** (D8) — needs a Gemini-path reply with tool
  calls; blocked until Defect 1 (Gemini 400) is fixed and verified
  live.
- **HealthDot** (A4) — mobile top bar only; needs a mobile capture.
- **Post-fix verification captures (required, not optional):** the
  assistant panel at 1919px after the Defect 6 layout fix (no
  clipping, no overlapping notice, visible usable close control,
  correct behaviour with long errors/JSON/long messages), and the
  home + investigation screens after the A1/A2 removal (sidebar
  with no health card).

## 7. Direction-file check — do the visual directions leak?

Checked `~/workspace/tailproof-design/design/directions/*/index.html`
(branch `design/directions`) for backend status, version, debug,
provider, and model strings.

| Direction | Result |
|---|---|
| **Direction 1 — Obsidian Lime** | **One leak.** The assistant is labelled with a `GEMINI` tag (`index.html:503,506,508,582,585`) — the provider name as a visible label, the same class as D7 ("via {provider}"). Replace with a provenance label ("Report-grounded answer" / the "deterministic quote" equivalent) or no tag. Frame annotation at L484 ("Static mock — answers shown are report-grounded, deterministic-style content") uses internal vocabulary ("deterministic-style") in a review annotation — not product UI, but reword to "report-grounded answers" so the presented concept carries no internal term. "Rules 2026-12-03.3" appears as methodology disclosure — legitimate, keep. No "backend ok", no version, no health indicator. |
| **Direction 2 — Terminal Graphite** | **Two leaks.** (1) `● backend ok` appears **four times** (`index.html:388,466,741,791`) — the exact label the founder ruled out, reproduced in the direction mock. Remove from all four frames. (2) The Recent table has Duration and **CoinGecko-calls columns** (`:429` note: "Duration and CoinGecko calls per run are not recorded in check-job.json, so they are shown as not recorded — not estimated") — the internal usage metric reproduced as a column. Remove the calls column from the direction (the "not recorded" treatment is honest, but the column itself is the leak). No provider/model strings found. |
| **Direction 3 — Daylight Ledger** | **Clean on this check.** No backend, health, version, debug, provider, model, or "backend ok" strings found. No CoinGecko-calls column. |

The direction files are mock concepts, not the product — but a
direction that reproduces the forbidden label would carry the leak
into the rebuild. Fix the two directions' leaks (Direction 1: GEMINI
tag + frame note; Direction 2: "backend ok" ×4 + calls column)
before or alongside the direction choice, so the chosen direction
does not re-introduce what this audit removes.

## 8. Notes and limits

- **Method:** full read of `web/app/`, `web/components/`, `web/lib/`
  (all user-facing strings) plus the backend strings that reach the
  UI (`backend/assistant.py`, `backend/main.py:202`,
  `src/tailproof/market.py:167,201`,
  `src/tailproof/identity/resolve.py:306`,
  `src/tailproof/report.py:121-124`, `web/lib/api.ts:24`). Code
  comments and docstrings were not counted as findings (they are not
  rendered), except where a comment contradicts the code
  (RecentInvestigations L21-22, see C2).
- **What was not audited:** server-side logs and internal monitoring
  (the correct home for the diagnostics removed here — the audit
  names the destination but does not design it); the Railway
  deployment itself; the CoinGecko dashboard; any Telegram/API/MCP
  surface (not built).
- **Classification judgement:** the line between "internal" and
  "legitimate" follows the founder's rule: does the item tell the
  user something about the *token and the evidence*, or about the
  *system delivering it*? Duration, rules version, source names, and
  hash mechanisms are about the evidence and stay. Call budgets,
  backend status, provider names, and exception text are about the
  system and go. Where the call was close (D12 "sha256 refs"), the
  item is marked borderline and the replacement rewords rather than
  removes.
- **Interaction with other work:** Defects 3 (misleading banner) and
  4 (raw error JSON) are the same theme as this audit — B6/B7 are
  their backend counterparts and the frontend banner
  (`AssistantPanel.tsx:347-358`) is recorded in the verification
  report; this audit does not re-litigate them, it places them in
  the inventory. The fix workstream's immediate narrow scope
  (remove the "Backend ok · v0.1.0" label and health indicators now)
  is consistent with A1/A2/A4/A5 here. The visual directions'
  leaks (§7) belong to the design workstream. Nothing here changes
  the evidence standard: no replacement conceals a limitation, and
  no incomplete investigation is made to look complete.
- **Verification after implementation:** the post-fix captures listed
  in §6 are required evidence, not optional polish. A CSS inspection
  is not sufficient — the same standard the founder set for the
  Defect 6 layout fix applies here.
