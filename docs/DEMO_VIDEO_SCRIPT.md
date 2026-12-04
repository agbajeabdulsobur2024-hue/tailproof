# Tailproof demo video — recording script (≤ 3 minutes)

For the CoinGecko × Superteam Long Tail submission (AI Agents track).
Publish to YouTube, Loom or X — viewable by anyone with the link — and put
the link in the README and the submission form.

## Before you record

- Open the live app: https://accomplished-optimism-production-d09a7522.up.railway.app
- Confirm the app is up (home page loads, Recent list shows investigations).
- Use the **live path** below if a fresh investigation is acceptable: it spends
  ~16 CoinGecko calls and takes ~20–50 seconds. Use the **replay path** if
  not: it spends zero calls and shows the seeded JOB record from 3 Dec 2026.
- Never show a Railway dashboard, an API key, or any secret on screen.
  Record the browser window only.
- Keep the narration in plain language. No safety claims, no score, no
  "this token is safe" — the verdict is always "checks run as described
  below; no risk conclusion is drawn."

## Script — live path (preferred, ~2:45)

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:15 | Home page | "Tailproof is evidence-backed Solana token intelligence. You paste a mint, it investigates, and every claim cites its evidence." |
| 0:15–0:35 | Paste the ABR mint `R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump`, click **Start investigation** | "One address is the whole starting point. No account, no wallet." |
| 0:35–0:55 | Investigation running, then the report landing | "It resolves identity with CoinGecko, discovers the pools, then checks liquidity on-chain, trade by trade." |
| 0:55–1:20 | Overview: identity MEDIUM, boundary liquidity $3,802,282.52 EXACT, 39 pools | "Boundary liquidity is exact — verified on-chain. Identity is medium, because deployer and authority are not established. Nothing is overstated." |
| 1:20–1:40 | Liquidity and pools section; point at the measured vs identified split | "One pool measured, the rest only identified. Measured and identified are kept apart — that distinction is the whole point." |
| 1:40–2:05 | Evidence index / a stored evidence file (hash visible) | "Every finding carries its evidence — pool addresses, transaction signatures, stored files with hashes. If a hash doesn't match, the finding doesn't stand." |
| 2:05–2:30 | Ask assistant: "What's happening with this token?" — the answer with evidence refs | "Ask a follow-up. The investigator answers from the stored report and cites its evidence — it never invents findings." |
| 2:30–2:45 | Back to home / Recent list | "Tailproof — understand what was found, see why it matters, verify the evidence yourself. Powered by CoinGecko." |

## Script — replay path (zero CoinGecko calls, ~2:00)

Same shots, but open the worked example instead of starting an investigation:
home → **See the worked example →** (JOB, investigated 3 Dec 2026) → overview
(boundary liquidity $131,859.82 EXACT, 999 trades / $53,796.66 PARTIAL, 17
pools, 1 measured) → evidence index → Ask assistant. Say once, on camera:
"This is the seeded worked example from 3 Dec 2026 — cached figures, not
live market activity."

## Shot list (what the camera must capture)

1. Home page with the mint form and the worked-example link.
2. A mint being pasted and the investigation starting (live path only).
3. The report overview: identity, boundary liquidity EXACT, volume PARTIAL.
4. The measured-vs-identified pool split.
5. An evidence reference and a stored evidence file / hash.
6. The Ask assistant answering with evidence refs.
7. The "Powered by CoinGecko" attribution wherever CoinGecko data is shown.

## Do not show

- The Railway dashboard, `.env` files, API keys, or the Telegram bot token.
- A mocked or edited screen. If a shot fails, re-record it — do not fabricate it.
- Any claim the product does not make: no safety verdict, no numeric score,
  no Signal A outcome (no signal is validated).

## After recording

- Publish (YouTube / Loom / X), set to viewable by anyone with the link.
- Add the link to `README.md` (Demo video section) and to the submission.
- Keep this script with the recording notes: date recorded, path used
  (live or replay), mint investigated, CoinGecko calls spent.
