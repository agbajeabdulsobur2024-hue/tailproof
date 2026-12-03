# Tailproof web — Next.js frontend (Track D)

Evidence-backed Solana token intelligence. Deep charcoal / near-black
workspace, graphite surfaces, restrained electric lime accent. The
frontend NEVER implements investigation logic — all analysis is
server-side in the FastAPI backend (`../backend/`), which wraps the
shared engine (`src/tailproof/service.py::check_mint`).

## Screens (P0)

- **A — home / investigation workspace** (`app/page.tsx`): branding,
  mint input as the primary action, natural-language question entry,
  example questions, recent investigations (the P0 history surface).
- **B — token investigation report** (`app/investigations/[id]/page.tsx`
  + `components/ReportView.tsx`): token overview with data freshness,
  investigation summary, identity / market / liquidity intelligence,
  and the Evidence Explorer (transaction signatures, pool addresses,
  source refs, timestamps, Solscan links, sha256 evidence files).
- **C — AI investigation assistant** (`components/AssistantPanel.tsx`):
  right-hand panel on desktop, full-screen sheet on mobile. Follow-up
  context via the backend session; tool calls shown; evidence refs
  shown. When no LLM is configured the backend answers with a
  deterministic quote of the stored report (`fallback: true`) and the
  panel says so — never a fake AI answer.

Comparison (screen D) and history improvements are P1 — not built.

## Run locally

```bash
# 1. Backend (separate terminal, repo root):
cd ~/workspace/tailproof
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 2. Frontend (this directory):
cd ~/workspace/tailproof/web
cp .env.example .env.local   # API_INTERNAL_URL=http://127.0.0.1:8000
npm install
npm run dev                  # http://localhost:3000
```

Production build: `npm run build` then `npm start` (port from `$PORT`,
default 3000).

## How the browser reaches the backend

Browser calls go to same-origin `/api/*` on this Next.js server,
which rewrites them server-side to `API_INTERNAL_URL`
(`next.config.ts`). The browser never calls the backend directly and
no `NEXT_PUBLIC_*` API URL exists. Server components fetch the backend
directly with the same env var (`lib/api.ts::serverApiBase`).

## Honesty rules (brief §11 — the UI must not break them)

- A field whose data does not exist is shown as **Unknown** — never
  zero-filled, never presented as if it exists.
- **CURRENT** figures are labelled as pool state at check time, with
  the check timestamp shown. **PARTIAL** volume is labelled a lower
  bound. Stale data is never presented as current.
- The verdict is only **INSUFFICIENT EVIDENCE** or the plain-language
  summary. No score, no Signal A outcome, no risk tier. The Jupiter
  link-out appears only on the plain-language summary (D-24).
- Evidence links are only the ones the backend returned (Solscan
  links are derived from those addresses/signatures, never invented).

## Responsive

Mobile-first: desktop sidebar + right-hand assistant panel; tablet
collapsible nav / adaptive two-column; mobile bottom nav, stacked
findings, full-screen assistant, tables as cards, no page-level
horizontal overflow (`overflow-x: clip` on `html, body`).

## Stack

Next.js 16.5 + React 19 + TypeScript + Tailwind CSS v4 + shadcn/ui
(button, input, card, badge, skeleton, tabs, dialog). No Turbopack
experiments beyond the scaffold default. No paid assets: the Framer
templates in the brief were design reference only (layout, hierarchy,
component patterns) — nothing was purchased or copied.
