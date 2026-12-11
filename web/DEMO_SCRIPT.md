# Long Tail demo video script — ≤3 minutes (founder records)

Public link required: YouTube / Loom / X, viewable by anyone with the
link. Deadline 15 Dec 2026, 23:59 UTC. Record on phone, portrait or
landscape, one take per segment is fine; total edited length ≤3:00.
Never show API keys, session IDs, email or any credential. Sign in
before recording if you show monitoring; do not record the sign-in.

Live app: https://accomplished-optimism-production-d09a7522.up.railway.app
Judge path: https://accomplished-optimism-production-d09a7522.up.railway.app/judge
Demo JOB record: https://accomplished-optimism-production-d09a7522.up.railway.app/investigations/7d9b7560e66d43beaeb0bc0062ca3cdb
Fresh JOB record: https://accomplished-optimism-production-d09a7522.up.railway.app/investigations/c703e25958af4d3694510ac5d7411b3a
CASH record: https://accomplished-optimism-production-d09a7522.up.railway.app/investigations/dc5def94cebb49a496de2f35ca868f8d
JOB mint: 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump
Repo: https://github.com/agbajeabdulsobur2024-hue/tailproof

## Shots (exact clicks, timing)

### 0:00–0:20 — The problem, home page
Open the live app home. Say: "I built Tailproof because a token page
tells you a price, not what the evidence supports. Paste a Solana mint
and Tailproof investigates it — what it found, what it only identified,
and what it does not know. No safety score." Point at the mint form and
the "Powered by CoinGecko" attribution.

### 0:20–0:55 — Genuine execution, judge path
Open /judge, tap "Run the live JOB investigation →". While it runs say:
"This is a live investigation, no account, no key. CoinGecko resolves
the token and its pools; Solana RPC independently verifies liquidity
on-chain." Do not promise speed: a warm run measured 28.9 s (9 Dec),
later fresh runs took 97–196 s. If it runs long, cut to the demo JOB
record and say so plainly: "This is the stored genuine investigation
from 10 December." Never present a stored record as live.

### 0:55–1:35 — The conclusion and its limits
On the JOB report, show the Conclusion card: Assessment Inconclusive,
27 pools discovered, 1 measured, boundary liquidity $131,859.82 EXACT,
first-24h 16,910 trades / $903,181.48 complete. Say: "One pool measured
is not total liquidity, and Tailproof says so in the conclusion itself.
Identity is MEDIUM; original or copycat is UNKNOWN." Scroll to the
classifications (VERIFIED / OBSERVED / UNKNOWN) and one evidence link.

### 1:35–2:05 — Decisive without overstating: CASH + adversarial
Open the CASH record. Show "Assessment: High risk" beside "INSUFFICIENT
EVIDENCE". Say: "The assessment describes what the risk evidence
supports; the verdict describes whether the evidence is sufficient.
Both are shown — a material finding is never gated away." Then on the
fresh JOB record show §11 (genuine price disagreement, about
+119.82 bps), the manipulation-cost section (measured pool only,
coverage 1 of 27, token-wide UNKNOWN — low cost means vulnerability,
not proof of manipulation) and the adversarial challenges (a genuine
did_not_survive; survival never means safe). One sentence each; do not
read figures you cannot see on screen.

### 2:05–2:30 — Interactive bubble map + monitoring
On the fresh JOB record scroll to the relationship map, tap Wallet
Relationships, tap the creator bubble. Say: "Pools, liquidity, market
activity and wallets — each marked Verified, Partial or Unknown, and
every bubble opens its evidence. No holder links are invented." Then,
signed in, open Monitoring and show your subscription. Say: "Monitoring
watches a token after the investigation and alerts on material change."
(Signed-in monitoring proven live 11 Dec 2026, 18:09–18:11 WAT.)

### 2:30–3:00 — Limitations and close
Say plainly: "Pool coverage is partial — 1 of 27 measured on JOB.
Validation rows 3, 4, 6 and 7 are still unvalidated. There is no
safety score and no safe-or-scam verdict." Close: "Tailproof is an
evidence-led investigation agent: CoinGecko for market intelligence,
Solana for independent on-chain proof, and a conclusion that never
claims more than the evidence allows. Live app and public repo are
linked below." Show the repo README screenshots/setup briefly.

## Do not
- Do not claim full acceptance, complete pool coverage, a validated
  verdict, or that survival of adversarial challenges means safe.
- Do not present estimates as measurements, identified pools as
  measured, or a stored record as a live investigation.
- Do not show keys, tokens, session IDs or sign-in credentials.
- Keep it ≤3:00; trim pauses, not limitations.

---
# Browser acceptance pass (11 steps) — internal, not the demo video

*Frontend browser acceptance, founder-approved 4 Dec 2026 ~15:08 WAT.
Updated for the D-2 consolidated layout + walkthrough re-entry +
Groq fallback labels (FE-2026-12-04-01, branch `feat/frontend-redesign`).
For the browser pass only: do not redesign during acceptance.
Report actual failures with evidence (screenshot + step + what was
expected vs seen).*

## Purpose

Drive the approved frontend end-to-end in a real browser and verify
the complete investigation journey, Understand/Verify, walkthrough
and re-entry, the Groq assistant and its evidence references,
history, comparison and share-link — on desktop and mobile.

## Setup

- App: the approved frontend running against the real backend
  (local dev or the built app). Demo JOB record is the test data:
  mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`,
  investigation `7d9b7560e66d43beaeb0bc0062ca3cdb`.
- Viewports: desktop 1440×900; mobile 390×844.
- Before Step 4: clear `localStorage` key
  `tailproof_walkthrough_seen` (fresh first-visit state).
- Steps 6 and 7 need two backend states: Step 6 with `GROQ_API_KEY`
  configured (live Groq); Step 7 with no LLM key configured
  (deterministic fallback). If only one state is available, run the
  matching step and record the other as not run, not as passed.
- Known record, not live data: the demo JOB record is a genuine
  investigation stored on 2026-12-10 (generated
  2026-12-10T18:28:00Z), shown from storage. Fresh investigations
  may run live during the pass; the stored record itself never
  presents cached figures as live. (The retired seeded record
  `aa440eb7c9ec487884b20011717af3f9`, 2026-12-03, remains
  retrievable and alone carries the seeded / prototype-replay
  label.)

## What changed since the previous script (D-2 + re-entry + labels)

- The duplicate findings/verdict list above the spine
  (`ModeFindingsList`) is REMOVED. There is one findings list, in
  Section A — Overview, and the verdict appears once, in the
  overview header. The old step "click the 8 retargeted Evidence ↓
  links" is gone with that list; Step 2 checks Section A's own
  evidence links instead (#liquidity, #trading, #evidence).
- The demo record is the 10 Dec 2026 investigation `7d9b7560…`
  (R3 pointer swap), not the retired 3 Dec seeded record: its
  first-24h trading window is complete (16,910 trades /
  $903,181.48) and it identifies 27 pools, 1 measured.
- The workspace header now carries a discreet "How to investigate"
  link (Step 5). It appears only after the first walkthrough run.
- Assistant turns now carry an explicit source label (Steps 6–7):
  live turns read "Live · Groq"; fallback turns read
  "Deterministic quote" plus the reason.

## Steps

### 1 — Complete investigation journey (desktop 1440×900)
**Do:** Open home. Submit the JOB mint. Wait for the investigation
page to load with a completed report.
**Expect:** Token JOB, mint, identity MEDIUM, engine verdict
verbatim ("Checks run as described below; no risk conclusion is
drawn."), spine Sections A–F with the rail.
**Pass:** The report loads without error; no placeholder, fabricated
figure, or safety claim appears.

### 2 — Consolidated findings (Section A only)
**Do:** Read Section A — Overview top to bottom. Click the
evidence links in the findings (Pool list, Trading details,
Evidence E1 / E5).
**Expect:** ONE findings list: Token identity (VERIFIED), original
vs copycat (UNKNOWN), Pool set (OBSERVED), Boundary liquidity
(VERIFIED, EXACT), Trading activity (OBSERVED, window complete,
16,910 trades / $903,181.48), What remains unknown
(UNKNOWN). The verdict appears ONCE, in the overview header.
**Pass:** No second findings list or second verdict anywhere above
the spine. Every finding carries its classification and a working
evidence link. No finding, classification, or verdict is missing
relative to the pre-consolidation list.

### 3 — Understand / Verify
**Do:** Switch the toggle to Verify, read Section A, switch back to
Understand.
**Expect:** Same findings, same classifications, same verdict, same
unknowns in both modes. Verify adds technical detail (addresses,
transactions, timestamps, methodology); it never upgrades a
conclusion. Place in the investigation is not lost on switching.
**Pass:** Nothing changes except the amount of detail shown.

### 4 — Walkthrough, first run (desktop)
**Do:** With `tailproof_walkthrough_seen` cleared, reload the
investigation page. Step through all four stages with Next.
Dismiss once with Skip on a fresh load (repeat the clear + reload).
**Expect:** The card auto-shows at Identify on the first visit
only. Stages: 1 Identify the token, 2 Explore market and on-chain
activity, 3 Understand the findings, 4 Verify the evidence. Each
stage teaches what is shown, why it matters, what the evidence
establishes, and what to investigate next, using the live JOB data.
Skipping or closing marks the tour seen. After dismissing, reload:
the tour does NOT reappear.
**Pass:** Auto-show once, four stages in order, seen-state survives
reload, no dimming, no glow ring, card never covers a finding, a
classification tag, the verdict, or an explorer link.

### 5 — Walkthrough re-entry (desktop)
**Do:** After Step 4 (tour seen), find the "How to investigate"
link in the workspace header. Click it. Step through to Verify,
then dismiss. Reload the page.
**Expect:** The link is discreet (small muted text, not a button).
Clicking replays the live four-stage walkthrough from Identify,
on the current investigation's actual data. The replay never
auto-restarts: after dismissing, and after reload, the tour does
not show uninvited. The once-only first-investigation behaviour is
unchanged.
**Pass:** Link present and discreet; replay starts at Identify;
no auto-show after replay or reload.

### 6 — Groq assistant, live turn (GROQ_API_KEY configured)
**Do:** In the assistant panel, ask: "Why is the boundary
liquidity EXACT, and is the trading volume complete?"
**Expect:** An answer grounded in the stored report. The turn is
labelled "Live · Groq". Tools used are listed. Evidence refs are
present and openable (E4 boundary liquidity, E5 trading).
**Pass:** Live label present; answer references the report's real
figures; no invented figure; evidence refs resolve.

### 7 — Fallback turn, distinguishable (no LLM key configured)
**Do:** With no LLM key configured, ask a follow-up question in
the same investigation.
**Expect:** The panel banner states the reason ("No language model
is configured — answers are quoted from the stored report, not
generated." — or the provider-failed variant when a configured
model fails). The turn is labelled "Deterministic quote — no model
configured" (or "— model unavailable"), visibly distinct from a
live Groq turn. The answer is still correct (quoted from the
stored report).
**Pass:** Fallback is labelled per turn with its reason; a reader
cannot mistake it for a live Groq response.

### 8 — Investigation history
**Do:** Open history / Recent investigations. Find the JOB
investigation. Open it.
**Expect:** The investigation is listed with its status and
generated time. Opening it returns the same record (same
investigation id, same findings, same verdict).
**Pass:** History lists the record; reopening is consistent, not a
second copy or a different verdict.

### 9 — Token comparison
**Do:** Open `/compare?a=<JOB investigation id>`. Pick a second
completed investigation as slot B.
**Expect:** A difference summary, the shared field list, and any
comparability warnings render. Staleness is stated where it
applies.
**Pass:** Comparison is built from real stored investigations. NO
ranking, score, winner, or safety tick is drawn anywhere.

### 10 — Share-link
**Do:** On the investigation page, use Copy link, then Copy
summary.
**Expect:** Copy link gives a stable URL for this investigation.
Copy summary gives plain text with the verdict, the coverage
caveats, and no safety claim.
**Pass:** Link opens the same investigation. Summary stays within
its character cap and carries the coverage limitation.

### 11 — Mobile (390×844)
**Do:** Repeat the journey spine on a 390×844 viewport: open the
JOB investigation, read Section A, toggle Understand/Verify, open
the walkthrough (fresh seen-state), use the "How to investigate"
re-entry link, ask the assistant one question, open a pool
deep-dive.
**Expect:** Single-column layout; the walkthrough is a bottom
sheet with a drag handle; the detail panel is a bottom sheet; the
assistant sits in flow after the spine. The re-entry link is
reachable. No horizontal overflow, no clipped text, no overlapped
controls.
**Pass:** Every capability from Steps 1–7 is reachable and usable
on mobile; nothing is desktop-only.

## Recording results

For each step record: pass / fail, viewport, and (on failure) a
screenshot plus the exact text seen vs expected. A step that could
not be run (e.g. Step 6 without a configured key) is recorded as
not run — never as passed.
