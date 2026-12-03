# Tailproof — Reference Study (Step 2)

**Purpose:** study what makes four reference products visually convincing, so the
Tailproof design directions can learn from them *without copying them*.
Tailproof is an evidence-backed Solana token intelligence product: paste a token
mint → identity resolution → pool discovery → market data → on-chain evidence →
AI investigator → deterministic investigation report with evidence references.
The founder's target identity is **Obsidian + Electric Lime + Subtle Teal**, and
the current frontend is considered unsatisfactory.

**Status:** reference study only. No build directions, no frontend code touched,
no production app modified.

**Date / method:** 3 December 2026. Inspected with `browser.search` and
`browser.open` (text fetch) only — no live browser, no sign-in, no wallet
connection, no interaction testing. All four products are JS-heavy apps, so
text fetch returns a partial picture; this file is honest about that throughout.

## Evidence labels

- **VERIFIED** — read the primary source directly in this study (the live page
  text, the product's own docs, or a page whose text was fetched here).
- **INFERRED** — follows from verified facts, or is reported consistently by
  independent secondary sources; the confirming step is named.
- **UNKNOWN** — could not be established from the sources available to this study.

A claim labelled VERIFIED about a *page's text* is not a claim about the
rendered visual design: text fetch strips layout, colour, spacing, motion and
responsive behaviour. Where a judgement depends on seeing the render, it is
marked UNKNOWN even if the underlying content is VERIFIED.

## Sources inspected

| Product | Primary source fetched | What the fetch returned |
|---|---|---|
| Jupiter | `https://jup.ag/` (crawled 3 Dec 2026 11:15 UTC) | 36 lines: marketing hero + product list only; the swap app itself did not render as text |
| Jupiter (secondary) | TokenTopNews review, 10 Nov 2026 (desktop 1440 / tablet 1024 / phone 430 captures + empty-wallet connect test); `jup-redesign.vercel.app/process` (independent redesign audit of jup.ag captured 17 Oct 2026); webdesignhot DESIGN.md for jup.ag | Detailed second-hand UI description; **not** direct inspection |
| Meteora | `https://app.meteora.ag/` (crawled 3 Dec 2026 11:15 UTC) | Full Discover pool table, 25+ rows with live values — unusually complete for a JS app |
| Meteora (docs) | `docs.meteora.ag/user-guides/how-to-use-dlmm/dynamic-terminal` (updated 14 Nov 2026) | Full Dynamic Terminal layout, panels, controls |
| Birdeye | `https://birdeye.so/` (crawled 3 Dec 2026 11:15 UTC) | Marketing/company page only (Terminal / Peak positioning, stats); the terminal app itself did not render |
| Birdeye (secondary) | `madeonsol.com/blog/how-to-use-birdeye` (2026 guide); `data.birdeye.so` token-investigation dashboard doc | Detailed second-hand UI description; **not** direct inspection |
| Nansen | `https://nansen.ai/` (crawled 3 Dec 2026 11:15 UTC) | Marketing page only (Framer-built; repeated headlines, app-store links, feature names) |
| Nansen (secondary) | `screensdesign.com/showcase/nansen-ai` (7-screen AI app breakdown with timestamps); NFT Evening review; Nansen tutorial (`nansenyn.top`) | Detailed second-hand UI description; **not** direct inspection |

**What could not be verified at all in this study:** exact rendered colours,
typefaces, spacing, border radii, shadows, hover/focus/active states,
animation timing, and true mobile behaviour of any of the four apps — text
fetch does not carry any of that. Colour hex values below are therefore
reported from secondary design-system extractions, labelled INFERRED, never
presented as measured from the live app. Nothing in this file was established
by opening the apps in a live browser.

---

## Live-reference verification — follow-up (3 Dec 2026)

A follow-up pass attempted to verify the INFERRED/UNKNOWN colour, type and
motion values above from live sources, using `browser.open` on the live
apps and their stylesheets. Method note: `browser.open` returns crawled
*text* — it strips HTML, `<link>` tags and CSS, so the live apps'
stylesheets cannot be read through it at all. Stylesheet URLs are hashed
(Next.js `_next/static/css/…`) and are not exposed by the text fetch;
the Wayback CDX route to discover them returned 403; the raw Meteora
brand-kit SVG fetch timed out. No CSS was read from any of the four live
apps in this pass. What follows is therefore what *could* be established
from the products' own published brand materials and official docs pages,
read directly — brand tokens, not measured app CSS. Nothing below is a
claim about a rendered app surface unless it says so.

| Product | Outcome of the follow-up |
|---|---|
| Jupiter | Colours stay **INFERRED**. The official brand-kit page (`docs.jup.ag/user-docs/more/brand-kit`, fetched 3 Dec 2026) publishes no hex values — a download link and labelling rules only. The two independent secondary extractions now agree closely: webdesignhot (`bg #090d10`, lime `#c7f284`, surface `#19242e`/`#212a36`, text `#cad5e2`/`#90a1b9`, Inter) and the independent redesign tokens (`bg #0A0D12`, surface `#121823`, accent `#C8F56A`). Close agreement is corroboration, not verification. Confirming step: read the live CSS or a live render. Type (Inter vs Geist) stays **UNKNOWN**. Warning: brand searches for "Jupiter" also return a different company, jupiter.co (food/CPG, primary `#C28336`) — only jup.ag sources apply. |
| Meteora | Brand gradient and brand colour stay **INFERRED**, now corroborated. The react-web3-icons Meteora record (fetched 3 Dec 2026) states the gradient `#F5BD00 / #F54B00 / #6E45FF` is drawn from the official brand-kit symbol SVG, and lists brand colour `#f5bd00` and mono symbol `#12121C`. The official kit repo (`github.com/MeteoraAg/brand-kit`, public, fetched 3 Dec 2026) was confirmed to contain `meteora-v2/symbol/symbol.svg`, and the official docs (`docs.meteora.ag/resources/miscellaneous/brand-kit`, fetched 3 Dec 2026) link to the same kit — but both publish logos only, no hex values, and the raw SVG fetch timed out, so the gradient stops were not read from the official file itself. Confirming step: read the stops from the raw SVG or a live render. App surfaces, app typography and motion stay **UNKNOWN** — the brand kit is logos only. |
| Birdeye | Colours stay **UNKNOWN**. The official brand-assets page (`birdeyeterminal.com/docs/brand-assets`, fetched 3 Dec 2026) publishes logo variants only — no palette. The two hex values on that page (`#f8f5bb`, `#38b6ff`) are *example placement backgrounds* for the logo, not brand tokens, and must not be cited as Birdeye colours. Warning: Brandfetch's "Birdeye" (`#1976D2`) is a different company (Birdeye.com, multi-location marketing platform) — not the crypto Birdeye. Type, surfaces and motion stay **UNKNOWN**. |
| Nansen | Brand tokens **VERIFIED** from Nansen's own published brand page (`nansen.ai/brand`, fetched 3 Dec 2026): Green Primary, Teal 500 `#00FFA7`; Green Focused, Teal 600 `#09C385`; Dark Primary, Teal 900 `#122927`; type: (K) Uniforma (Semi-Bold) as primary headline font (18 styles), Inter (Medium) as secondary header font. Corroborated by the react-web3-icons Nansen record (brand colour `#00ffa7`, sourced from nansen.ai/brand). Caveat: these are *brand* tokens published by Nansen, not values measured from the app's CSS. App surfaces, body type scale, spacing and motion stay **UNKNOWN**. |

**What the follow-up could not establish:** the rendered app CSS of any of
the four products (palette tokens as used in the live app, surface/background
values, type scales, radii, shadows, states, motion). That still needs a live
browser render or a readable stylesheet source. Until then, no direction may
cite a reference product's exact token values as verified — except Nansen's
three brand greens and two brand fonts above, which are verified *as brand
tokens*, not as app values.

---

## 1. Jupiter — jup.ag

### What it is

**VERIFIED** (jup.ag fetch + TokenTopNews review): Jupiter is Solana's
dominant swap aggregator, now positioned as "The Home of Onchain Finance" /
"the everything exchange on Solana". One site bundles spot swaps, limit and
DCA orders, perps (up to 250x), lending, prediction markets, stocks onchain,
staking (SOL and JUP), portfolio, send/deposit, and a mobile wallet — no
account needed to browse, wallet connection only to transact. The homepage
itself (fetched text) leads with social proof ("100k+ users. Rated 4.9★")
and a product menu — Spot, Prediction Markets, Perps, Lend Vaults, Multiply
Loops, Stocks, Send — each as a one-line promise ("Trade up to 250x
Leverage", "Earn Yield Simply", "Send Crypto to Anyone as a Link").

### Design principles worth learning

**1. One calm action at the centre; everything else is a menu, not a wall.**
**VERIFIED** (review, 3 viewport captures): "The swap page is deliberately
plain: Market, Limit and DCA tabs, an Ultra toggle, and a big Connect
button. Chart and history are hidden until you click them, which keeps the
first screen calm." The swap card is a single centred card; the breadth of
the product lives in the sidebar (desktop) / bottom bar (phone), not on the
first screen. *For Tailproof:* the investigation input (one mint field, one
button) deserves the same treatment — a single calm centre, with identity /
pools / market / evidence as stages the user moves into, not a dashboard
that shouts all of them at once.

**2. Progressive disclosure done as a product habit, not a one-off.**
**VERIFIED** (review + redesign audit): Ultra mode "already hides most
settings"; chart and history are click-to-reveal; the redesign audit notes
the same pattern as the thing that already works. The failure mode is also
instructive — see §"What the redesign audit adds" below. *For Tailproof:*
defaults should be a complete, honest investigation; advanced controls
(time windows, venue filters, evidence depth) sit one tap deeper under
their original names, never deleted.

**3. Words over tooltips; the explanation is the interface.**
**VERIFIED** (redesign audit, jup-redesign.vercel.app/process — an
independent audit, not Jupiter's own copy): its three principles are
"Words over tooltips — every ⓘ becomes a sentence. Tooltips don't exist on
touch"; "Nothing removed — every setting still exists, one tap deeper, under
its original name"; "The explanation is the animation — where a picture can
carry the meaning, it does." Its concrete fixes are directly transferable in
spirit: a Review sheet that answers *what am I giving / what am I getting /
what could change / what does it cost*; a live sentence summary with expiry
inside it; rounded prices with ±% chips instead of `$114.2232621028`; after
confirm, three named steps with a timer and, on failure, a result in words
("nothing was swapped and you weren't charged") plus a primary button that
*is* the fix. *For Tailproof:* the investigation report should read the
same way — every finding as a sentence with its evidence attached, every
uncertainty stated in words, every failure (no pools found, API unavailable)
as a named state with a next action, never a spinner followed by an error
code. This is the single most applicable lesson in this study, and it
aligns exactly with Tailproof's VERIFIED/OBSERVED/INFERRED/UNKNOWN
evidence classifications.

**4. One accent, reserved for the one thing that matters.**
**INFERRED** (secondary design-system extraction, webdesignhot DESIGN.md for
jup.ag; corroborated by the independent redesign's token list): near-black
canvas `#090d10`, signature lime `#c7f284` (redesign tokens: bg `#0A0D12`,
surface `#121823`, accent `#C8F56A`), Inter as body type. The redesign
states the rule explicitly: "One accent, reserved for the primary action
and the target line, so it always means 'this is the thing'." Typography in
that audit: display amounts 34 SemiBold with tight tracking, sheet titles
22, buttons 17, body 15/21, secondary 13; tabular figures so prices don't
jitter; touch targets ≥44px; "Motion only where it explains state or
prevents a mistake." **UNKNOWN:** whether the live app today uses Inter or
Geist (the redesign uses Geist; the extraction says Inter) and whether the
hex values match the live CSS — neither was measured from the live app.
*Follow-up (3 Dec 2026):* the two secondary extractions now agree closely
(webdesignhot `#090d10`/`#c7f284` vs redesign `#0A0D12`/`#C8F56A`), and
Jupiter's official brand-kit docs page publishes no hex values — so the
values stay **INFERRED**, corroborated but not verified. See the
live-reference verification table above.
*For Tailproof:* the discipline matters more than the hue — one accent with
one meaning. Tailproof's Electric Lime must be rationed the same way, and
must never compete with the semantic colours (up/down/warn) or with Teal.

**5. Route transparency as a trust device.**
**VERIFIED** (review + docs via review): the quote flow shows the route
("Best Route via Orca (58%) + Raydium CLMM (42%)", "Guaranteed Price" tag,
exact `feeBps` in every order response). The independent redesign's "Verified
Token Mint" concept — mint, audit status, locked liquidity, absence of
freeze authority, shown persistently above the action button rather than in
a modal — is the same idea applied to safety. *For Tailproof:* every claim
in the report should carry its route to the evidence (which provider, which
pool, which transaction) in the same persistent, non-modal way. A "Verified"
badge that cannot be clicked through to its evidence is decoration.

**6. Mobile is a re-layout, not a shrink.**
**VERIFIED** (review, 430px capture): on phone the sidebar becomes a bottom
bar with Spot, Perps, Lend, Predict and Portfolio — thumb-reachable,
nothing cut off, tabs stay in one row at 1024px. *For Tailproof:* mobile
must re-compose the investigation (input → verdict → evidence, in that
order) rather than squeeze the desktop multi-panel workspace.

### What the redesign audit adds (second-hand, but specific)

The audit's "before" findings are a checklist of what *not* to do, all
**VERIFIED** as claims about its 17 Oct 2026 captures: unexplained jargon
on the first screen ("Ultra", "Use V1 transactions · New", "Guaranteed
Price"); no review step before commit; settings as "a flat wall behind a
warning"; six limit modes hidden in a dropdown that conceal a 2×2 decision;
a chart behind "Show Chart" that never draws the user's target; expiry as
the last row with "1W silently selected"; after confirm, "a spinner, then a
wallet error code" that doesn't say whether money moved or what to do.
Every one of these has a Tailproof analogue (unexplained "Route C" /
"mint authority" jargon, no pre-investigation summary, evidence hidden
behind tabs, silent defaults, opaque loading/failure states). Treat the
list as a pre-ship test for the Tailproof directions.

### Do NOT borrow from Jupiter

- **Do not borrow the lime-on-black identity itself.** Jupiter's lime
  (`#c7f284`/`#C8F56A` per secondary sources) on near-black *is* Jupiter's
  brand; Tailproof's Obsidian + Electric Lime brief sits dangerously close
  to it already. The directions must earn distinction elsewhere — Teal as a
  genuine second voice, typography, evidence-first composition, restrained
  motion — or Tailproof will read as a Jupiter reskin. Never use the
  cat-in-space mascot language, playful pill-CTA energy, or "front door to
  Solana" framing.
- **Do not borrow the "everything exchange" breadth.** Jupiter's sidebar
  lists ~13 products (Spot, Stocks, Perps, YOLO, Predict, Bridge, Lend,
  Offerbook, staking, Portfolio, Send, Deposit, Mobile). Tailproof does
  one thing — investigate a token — and must not grow a product menu to
  look substantial. One workflow, deep.
- **Do not borrow the crowded discovery home.** The review's Spot screen
  "devotes most of its space to Market Pulse, Spotlight, Popular, Trending,
  Stocks, SmartMoney Buys, and a market-dominance heatmap" — breadth-first,
  high cognitive load, "assumes the visitor wants breadth first". Tailproof
  must not open on trending tokens, leaderboards or heatmaps; it opens on
  a question (a mint) and an answer.
- **Do not borrow unexplained jargon on the first screen, silent defaults,
  or spinner-then-error-code failure states** (see audit list above).
- **Do not borrow the wallet-first posture.** Jupiter needs a wallet to do
  anything; Tailproof's investigation needs none, and must never gate
  reading evidence behind Connect.

### Dimension-by-dimension honesty check (Jupiter)

| Dimension | Status |
|---|---|
| Brand identity, navigation, page composition | VERIFIED via review captures + fetched hero; INFERRED for colour/type |
| Typography & hierarchy | INFERRED (redesign tokens + extraction; Inter vs Geist unresolved) |
| Colour system & gradients | INFERRED only (hex from secondary extractions, not measured live; two extractions agree closely — see follow-up table; official brand-kit docs publish no hex) |
| Surface treatments & backgrounds | UNKNOWN (no rendered CSS inspected) |
| Data presentation / tables / charts / density | INFERRED (perps screen: market list + chart + long/short panel; Lend: Earn tab + vaults, APYs 3.8–5.9% at capture) |
| Buttons / inputs / interactive states | INFERRED (Connect side panel, Ultra toggle, quote flow; hover/focus states UNKNOWN) |
| Animations / transitions | UNKNOWN (no motion inspected; redesign's "motion only where it explains state" is a prescription, not an observation) |
| Mobile responsiveness | VERIFIED via review (1440/1024/430 captures described) |
| Overall polish | INFERRED (review score 4.3/5; "sensible default", calm first screen) |

---

## 2. Meteora — app.meteora.ag

### What it is

**VERIFIED** (app.meteora.ag fetch, 3 Dec 2026): Meteora is Solana's
liquidity layer — DLMM (discrete-bin concentrated liquidity) and DAMM v2
pools, plus launch tools — aimed at liquidity providers, launchpads and
token launches. Its home page opens "We build liquidity pools" and leads
with protocol totals (at an earlier capture: $266.71M TVL, $369.07B swap
volume, $2.05B fees generated — **INFERRED** as current, from the
CoinLive review's 9 Nov 2026 capture). The fetched page *is* the product:
a Discover pool table, not a marketing hero. **VERIFIED** (docs): the
DLMM **Dynamic Terminal** is "the revamped DLMM pool interface,
purpose-built to give liquidity providers everything they need in one
place", combining charting, pool/token data, position management and quick
actions in "a single, high-performance workspace".

### Design principles worth learning

**1. The table IS the product — and it earns its density.**
**VERIFIED** (fetched table, 25+ rows): columns run Price Trend, Token
Age, Market Cap, Pool Price, TVL, Active TVL, Fees, Fees/Active TVL,
Volume, Volume/Active TVL, Swaps, Traders, Total LPs, Net Deposit,
Holders, Avg Vol/min, Avg Fees/min, Volatility, Top 10 Holders, Dev
Balance, Ape. Each row compresses a pool into one scannable line:
pair + pool type + fee + bin step ("Jellykit-SOL, DLMM, Fee: 1%, Bin Step:
80"), age ("1d 4h"), market cap with change ("$510.5K +25.81%"), pool
price, TVL, fees, volume, and a per-row **Ape In** action. Every metric
carries its own delta in the same cell ("$26.39K 0%", "$25.17K +87.27%"),
so value and change are read together, never on separate screens.
*For Tailproof:* the pool-discovery stage wants exactly this — one row per
pool, value + change + the one action that matters, with the table doing
the comparing so the user doesn't have to open six tabs. But note the
cost: ~21 columns is a desktop-only density (see "Do NOT borrow").

**2. A four-panel workspace with a job for each panel.**
**VERIFIED** (Dynamic Terminal docs): Left panel = pool stats, token info,
risk data; Centre top = TradingView price chart; Centre bottom = open
positions with real-time P&L; Right panel = position creation/management.
"Each panel is resizable and collapsible — customize the layout to match
your workflow." The left panel alone consolidates Base Fee, Bin Step,
Dynamic Fee, TVL and token ratio, liquidity distribution chart, 24h
volume/fees/Fees-per-TVL, contract address, Jupiter Organic Score, links
to Solscan/RugCheck/Bubblemaps, Token Age, Market Cap, FDV, Holders, Top
10 Holders and Top 10 Dev Wallets %, Freeze/Mint Authority status, Total
Supply, and 5m/1h/12h/24h price changes. *For Tailproof:* the investigation
workspace maps cleanly onto this shape — Evidence/Identity left, Chart
centre-top, Findings centre-bottom, Investigator (AI) right — but the
mapping must be earned: each panel needs one job and a collapse control,
not four panels because Meteora has four panels.

**3. Risk data lives next to the action, not on a separate page.**
**VERIFIED** (docs + fetched table): Freeze/Mint Authority status, Top 10
Holders %, Dev Balance, lock % ("Lock: 96.58%", "Lock: 100%") and token
age sit in the same panel/row as the Create Position / Ape In controls.
The docs' bin legend is a model of plain-language data design: "Purple
bins = Base token, Cyan blue bins = Quote token, Grey bins = Existing
liquidity already in the pool. Hover over a bin for its price and token
breakdown." Colour *means* something and the meaning is printed next to
it. *For Tailproof:* mint/freeze authority, holder concentration and
liquidity lock state belong beside the verdict and beside every pool row —
and every colour used for them needs its meaning printed, not assumed.

**4. One fast action, honestly labelled.**
**VERIFIED** (docs): "The **Ape In** button lets you deploy liquidity
fast — swap and create a position with a single token in one transaction,
based on your preferred settings. Best for moving quickly on an
opportunity." The name is brash, but the behaviour is explicit about what
it does and when to use it. Cost transparency is the same habit:
"Before confirming, review the SOL rent required: Refundable — position
creation rent… Non-Refundable — SOL for creating new bin arrays", behind
an explicit "Show cost details" control. *For Tailproof:* the analogue is
not a trade button (Tailproof does not trade) but the "Ask the
investigator" / "Run full investigation" action: one clear verb, an
explicit statement of what it will do and what it costs (time, API calls),
and cost/state shown before commit.

**5. Strategy as a choice, not a setting.**
**VERIFIED** (docs): three named volatility strategies — **Spot**
(uniform, "Good default if unsure"), **Curve** (concentrated near active
price, best for stable/low-volatility), **Bid-Ask** (concentrated at the
edges, "Useful for volatile pairs or as a DCA in/out strategy"). Each has
a one-line "when to use it". Defaults are stated (69 bins, active price
centred) and adjustable three ways (drag slider, min/max price, min/max
%). *For Tailproof:* investigation depth / evidence scope should be
offered the same way — two or three named modes with a one-line "when to
use it" and a stated default — not a wall of toggles.

**6. Brand as a gradient with a job.**
**INFERRED** (official brand kit via react-web3-icons record of
`github.com/MeteoraAg/brand-kit`): symbol gradient `#F5BD00 / #F54B00 /
#6E45FF` (amber → orange → violet), brand colour listed as `#f5bd00`.
The gradient is the identity; the app itself is a dark, dense working
surface. *Follow-up (3 Dec 2026):* the gradient stays **INFERRED**, now
corroborated — the react-web3-icons record (fetched directly) states it is
drawn from the official brand-kit symbol SVG, the official kit repo was
confirmed to contain that SVG, and the official docs link to the same kit;
the gradient stops were not read from the official file itself (raw fetch
timed out). App surfaces and typography stay **UNKNOWN**. See the
live-reference verification table above. *For Tailproof:* the lesson is
that a distinctive gradient can carry brand while the workspace stays dark
and quiet — but Tailproof's gradient must be its own (Obsidian → Lime →
Teal), not Meteora's amber/violet.

### Do NOT borrow from Meteora

- **Do not borrow the 21-column table.** **VERIFIED** (fetched table):
  the density that makes Meteora powerful on desktop is unusable as a
  Tailproof default — it is a professional LP tool, and the review notes
  the interface is "built for active LPs". Tailproof's pool table must
  show the ~6 columns that answer "which pool, how liquid, how risky"
  and disclose the rest on expansion. Density is not a personality.
- **Do not borrow the "Ape In" voice or the memecoin-casino surface.**
  The fetched table's rows are dominated by fresh memecoin pools
  (Jellykit, SPCXx, STONK, SIDOOR…) and the review notes "a long list of
  fresh memecoin pools" as a trade-off. Tailproof is an intelligence
  product; its tone must be forensic, not degen. No "Ape" language, no
  gamified fast-action framing.
- **Do not borrow the four-panel terminal wholesale.** The Dynamic
  Terminal is for *managing positions* (add/rebalance/remove/zap-out,
  claim-all-fees, close-all). Tailproof manages no positions; copying the
  terminal's right-hand "position creation" panel would invent a job the
  product doesn't have. Borrow the *panel discipline* (one job per panel,
  resizable/collapsible), not the panels.
- **Do not borrow Meteora's amber/orange/violet gradient or its purple/
  cyan bin coding.** Purple = base token, cyan = quote token is Meteora's
  visual language for bins; Tailproof needs its own coding for its own
  data (e.g. Teal for verified evidence, Lime for the finding — to be
  decided in the directions, not here).
- **Do not borrow the "everything in one place" claim at the cost of
  guidance.** The Terminal "combines everything… in one place" — but the
  review's verdict is that the trade-off is "an interface built for
  active LPs" with "active management risk". Tailproof must pair density
  with a narrative: what to look at first, what it means, what to do next.

### Dimension-by-dimension honesty check (Meteora)

| Dimension | Status |
|---|---|
| Brand identity, navigation, composition | VERIFIED (fetched table + docs layout; brand gradient INFERRED from brand-kit record) |
| Typography & hierarchy | UNKNOWN (no type scale inspected; table hierarchy is evident from structure only) |
| Colour system & gradients | INFERRED (brand-kit gradient, corroborated — see follow-up table; bin colours purple/cyan/grey VERIFIED from docs text; app surfaces UNKNOWN) |
| Surface treatments & backgrounds | UNKNOWN |
| Data presentation / tables / density | VERIFIED — the strongest evidence in this study (full live table + terminal spec) |
| Buttons / inputs / interactive states | VERIFIED for labels/behaviour (Ape In, Create Position, Auto-Fill, Max/%, Show cost details); hover/focus states UNKNOWN |
| Animations / transitions | UNKNOWN |
| Mobile responsiveness | INFERRED (review: "On tablet the table drops columns such as TVL and fees, keeping price trend…" — sentence truncated in source; phone behaviour UNKNOWN) |
| Overall polish | INFERRED (review verdict: "one of the most capable places to provide liquidity"; trade-offs noted above) |

---

## 3. Birdeye — birdeye.so / Birdeye Terminal

### What it is

**VERIFIED** (birdeye.so fetch): Birdeye positions itself as "a pioneer
in crypto intelligence, empowering traders, builders, and institutions
with real-time, customizable blockchain data" — "Powering Internet
Capital Markets". Two products are presented: **Birdeye Terminal**
("All-in-one trading data tool… real-time price charts, smart money
flows, and undiscovered gems", "41M all-time users, 400+ exchanges
tracked, 30B+ historical trades") and **Birdeye Peak** ("The unified
institutional digital asset terminal… multi-dimensional market data,
analytics, insights, news and research, all within a single unified
platform"). **INFERRED** (guide, madeonsol.com): the Terminal itself is a
broad charting, token-discovery and wallet-intelligence platform with deep
Solana coverage — TradingView-grade charts plus on-chain data (holders,
top traders, liquidity, transactions, portfolio, watchlists, alerts, API).

### Design principles worth learning

**1. One token, one page, everything about it below the chart.**
**VERIFIED** (guide): a token page is chart on top, then tabbed on-chain
data below — Transactions (every swap, live: wallet, buy/sell, amount in
tokens and USD, execution price, DEX, timestamp, signature), Top Traders
(ranked by PnL on that token: bought vs sold, realised PnL, holdings,
trade count, first/last trade), Holders (top holders by % of supply,
holder count over time, distribution breakdown), Liquidity (every pool:
platform, total liquidity, 24h volume, fee tier, creation date). A key
metrics panel sits to the right of the chart: price in USD and SOL, 24h
change, 24h volume, market cap, FDV, liquidity across all pools, holders,
24h transactions. *For Tailproof:* this is the closest structural cousin
to the investigation workspace — identity and market on top, evidence
tabs below, one token as the unit. The lesson is the *ordering* (chart
first for orientation, then evidence in tabs that each answer one
question) and the *tab discipline* (each tab is a question: who traded
it? who holds it? where is the liquidity?).

**2. The search bar is the front door.**
**VERIFIED** (guide): top bar is "Search (paste any token address or
name), chain selector, wallet connection"; left sidebar is Trending, New
Pairs, Gainers/Losers, Portfolio, Watchlist. The guide's tip #1: "Paste a
token address directly into the search bar for instant results. Faster
than browsing or searching by name." Birdeye's own data-docs frame the
same idea as a product: "A token investigation dashboard pulls everything
you need to judge one Solana token into a single screen… You paste one
token address, and the dashboard answers the questions that matter."
**VERIFIED** (data.birdeye.so doc): its eight-panel investigation model —
market snapshot, price chart, ownership concentration, behaviour tags,
top traders, fee flow by venue, supply authority + mint/burn history —
with panels that "share only the token address as input and do not depend
on each other, so fire all eight calls in parallel and render each panel
as its response lands". *For Tailproof:* paste-a-mint as the front door,
and independent evidence panels that render as they land (with their
loading/empty states shown honestly) rather than a single blocking load.
This is directly applicable to Tailproof's engine stages.

**3. Concentration as a first-class visual.**
**VERIFIED** (guide): the Holders tab's "what to look for" is explicit —
"If the top 10 holders own 80%+ of supply, the token is heavily
concentrated and vulnerable to dumps; a steadily growing holder count
suggests organic adoption." The data-docs add behaviour tags and a Rug
Checker that combines "concentration checks alongside authority, mint
and burn, and behaviour signals". *For Tailproof:* holder concentration
and supply-authority state deserve a visual treatment of their own
(distribution bars, not just a table), placed where the verdict is, with
the threshold that makes it matter stated in words.

**4. Speed as a stated product value, with a number on it.**
**INFERRED** (Breakpoint 2024 report, solanacompass.com): the redesigned
interface was presented as "2.3 times faster than its predecessor", with
a customisable **Birdeye Panel** (drag-and-drop personalised dashboards,
shareable) and a mobile app. *For Tailproof:* speed claims need numbers
and a defined measurement if they are ever made; more importantly, the
Panel idea — a personal, shareable arrangement of evidence panels — is a
later-stage idea worth noting for Tailproof's history/comparison work,
not for the first milestone.

**5. Chart craft is borrowed, not rebuilt.**
**VERIFIED** (guide): TradingView-powered candlesticks with 1m–1W
intervals, drawing tools (trendlines, support/resistance, Fibonacci,
rectangles, text), volume bars below ("Green = net buying pressure, red
= net selling pressure"), and a full indicator library (SMA/EMA, RSI,
MACD, Bollinger, volume profiles). Birdeye vs DexScreener comparison in
the same guide: Birdeye wins on "Chart Quality — TradingView (full)" vs
"TradingView (basic)", holder analysis, top traders with PnL, portfolio,
API; DexScreener wins on speed and new-token discovery. *For Tailproof:*
do not build a charting library; embed a proven one and spend the design
effort on what surrounds the chart (evidence, verdict, investigator).
Also note the trade-off the guide states plainly: "UI Complexity — More
features, steeper learning curve" for Birdeye vs "Simpler, quicker to
use" for DexScreener.

### Do NOT borrow from Birdeye

- **Do not borrow the "everything for everyone" sprawl.** Trending, New
  Pairs, Gainers/Losers, Portfolio, Watchlist, alerts, multi-chain, API —
  Birdeye is a platform for traders who live in it. Tailproof is a
  single-investigation tool; a left sidebar of discovery feeds would
  dilute the one job and invite the "generic dashboard" look the founder
  wants to avoid.
- **Do not borrow the 0–100 risk score pattern.** Birdeye's ecosystem
  (and the Devpost project built on its API) leans on a 0–100 Risk Index
  with red flags — exactly what Tailproof's blueprint forbids ("no
  universal safety score; absence of evidence is not evidence of
  safety"). Borrow the *panels* (concentration, authority, mint/burn,
  top traders); never collapse them into one number.
- **Do not borrow the dense, pro-trader default.** The guide's own
  verdict — "More features, steeper learning curve" — and the comparison
  with DexScreener's simplicity are a warning: Tailproof's first screen
  must be readable by someone who has never used Birdeye. Depth belongs
  one level down, behind the verdict.
- **Do not borrow Birdeye's brand voice or its "Internet Capital
  Markets" institutional framing.** Tailproof's voice is forensic and
  evidence-led, not institutional-terminal. (Birdeye's own brand colours
  and type were **UNKNOWN** in this study — the fetched page was a
  marketing page with image assets only — so no colour/type borrowing is
  even possible to assess; that absence is itself a finding about what
  text fetch cannot establish. *Follow-up (3 Dec 2026):* Birdeye's
  official brand-assets page (`birdeyeterminal.com/docs/brand-assets`,
  fetched directly) publishes logo variants only, no palette; the
  `#f8f5bb`/`#38b6ff` values on that page are example placement
  backgrounds, not brand tokens. Brandfetch's "Birdeye" (`#1976D2`) is a
  different company — Birdeye.com, multi-location marketing — and must
  never be cited for the crypto Birdeye.)
- **Do not borrow the live-transaction firehose as the default view.**
  A real-time swap feed is compelling and is the wrong centre for an
  investigation: Tailproof's centre is the report, with transactions as
  evidence cited by it.

### Dimension-by-dimension honesty check (Birdeye)

| Dimension | Status |
|---|---|
| Brand identity, navigation, composition | VERIFIED for positioning + IA (top bar / left sidebar / main area, from guide); INFERRED for product split Terminal vs Peak |
| Typography & hierarchy | UNKNOWN |
| Colour system & gradients | UNKNOWN (fetched page carried images only; no tokens inspected) |
| Surface treatments & backgrounds | UNKNOWN |
| Data presentation / tables / density | VERIFIED via guide (token page structure, tabs, metrics panel) |
| Buttons / inputs / interactive states | INFERRED (search, chain selector, wallet icon, star-to-watchlist, bell for alerts; states UNKNOWN) |
| Animations / transitions | UNKNOWN |
| Mobile responsiveness | INFERRED (mobile app announced at Breakpoint 2024; responsive behaviour of the web terminal UNKNOWN) |
| Overall polish | INFERRED (guide: "one of the most powerful free tools available to Solana traders"; steeper learning curve noted) |

---

## 4. Nansen — nansen.ai / Nansen AI

### What it is

**VERIFIED** (nansen.ai fetch): Nansen is now presented as **Nansen AI**
— "Trade to Win", "For traders who want to win", "The world's best
traders all in one place". Feature set as presented on the marketing page:
Moonshots ("Spot new tokens as top traders buy in"), Leaderboard ("Follow
top traders all in one place"), Nano AI ("Get trade ideas on your
schedule"), Multichain ("Trade everything onchain"), Rewards ("Earn
tokenized stocks every trade"). **INFERRED** (reviews + tutorial): the
underlying platform is on-chain analytics across 25+ networks — wallet
labelling (300M–500M labelled addresses, figures vary by source),
Smart Money tracking, Token God Mode dashboards, Wallet Profiler, Smart
Alerts, custom dashboards (Nansen 2), and an AI agent that answers
questions over on-chain data. Pricing reported as Free / Pro ($49/month);
a dedicated mobile app (Nansen AI, iOS/Android) is the current focus.
**UNKNOWN:** the current web app's layout — the fetched page is a Framer
marketing site, and no app screens were directly inspected.

### Brand tokens — VERIFIED (follow-up, 3 Dec 2026)

Nansen's own published brand page (`nansen.ai/brand`, fetched directly)
states the brand palette and type: Green Primary, Teal 500 `#00FFA7`;
Green Focused, Teal 600 `#09C385`; Dark Primary, Teal 900 `#122927`;
primary headline font (K) Uniforma (Semi-Bold, 18 styles); secondary
header font Inter (Medium). Corroborated by the react-web3-icons Nansen
record (brand colour `#00ffa7`, sourced from nansen.ai/brand). These are
*brand* tokens, not values measured from the app's CSS — the app's
surfaces, body type scale, spacing and motion remain **UNKNOWN**. This is
the only reference product in this study with any colour or type value
verified from its own published materials; it does not change the
do-not-borrow rules (no "Trade to Win" voice, no Smart Money centre,
no oracle AI), and Tailproof must not borrow Nansen's green either.

### Design principles worth learning

**1. Show the AI's thought process — transparency is the trust device.**
**VERIFIED** (screensdesign showcase, 7-screen breakdown with video
timestamps): "The standout feature is the AI agent. At 04:13, the user
asks for a summary and the app shows its 'Thought process' (04:47)
before delivering a comprehensive, well-structured report. This
transparency builds significant trust in the AI's output." This is the
most directly applicable lesson in this study for Tailproof's AI
investigator: the investigator must show its working — which evidence it
used, what it checked, what it could not establish — before or alongside
its conclusion, not as a black-box answer. **INFERRED** (same source):
pre-made prompts guide new users while free-form input serves experts —
a pattern Tailproof should copy (suggested questions + free text).

**2. Labels turn addresses into actors.**
**VERIFIED** (tutorial + reviews): Nansen's core move is labelling
wallets — Smart Money, funds, exchanges, teams — so flows can be read as
*who* is doing *what*, not as anonymous hashes. Netflow and holder views
are filtered by label, chain and time window; dashboards follow "filters
at the top, a table or chart in the middle, and a detail panel when you
click a row". *For Tailproof:* identity resolution is the same move at
token level — a mint is not just an address, it has a deployer, a
creator, a history; the investigator should name the actors the evidence
supports and mark the ones it cannot. Never present an inferred label as
a verified identity.

**3. Bottom sheets keep the main screen uncluttered.**
**VERIFIED** (screensdesign): "The app effectively uses bottom sheets
for managing complex actions like filtering transactions (02:24) or
viewing portfolio allocations (01:56), keeping the main screen
uncluttered." *For Tailproof (mobile especially):* filters, evidence
detail and follow-up actions belong in sheets over the report, not as
permanent chrome that competes with the verdict.

**4. One small privacy control, done well.**
**VERIFIED** (screensdesign): "Data privacy is handled with a simple but
effective 'hide balance' toggle (01:31) that quickly obfuscates all
sensitive financial data on the screen." *For Tailproof:* the analogue is
not balances but addresses/positions in shared screenshots — a
one-tap obfuscation control is a small, premium-feeling detail worth
considering in a later direction.

**5. A consistent dashboard grammar.**
**VERIFIED** (tutorial): "Every dashboard follows the same shape:
filters at the top, a table or chart in the middle, and a detail panel
when you click a row." **VERIFIED** (reviews): Nansen 2 added fully
customisable dashboards, reorderable widgets, smart filters. *For
Tailproof:* one repeated grammar across investigation stages (filters →
evidence → detail) will make a deep product feel learnable; each stage
should not invent its own layout.

### Do NOT borrow from Nansen

- **Do not borrow the "Trade to Win" / "world's best traders" voice.**
  Nansen's marketing is competitive, alpha-chasing, leaderboard-driven
  ("Trade new tokens the moment top traders buy them"). Tailproof is an
  intelligence product whose job is to *slow the user down* and show the
  evidence; copying Nansen's win/alpha framing would misrepresent the
  product and attract the wrong expectation.
- **Do not borrow Smart Money / copy-trading as the centre.** Following
  top traders, leaderboards and "Moonshots" are Nansen's product; they
  are not Tailproof's. Tailproof may show top traders as *evidence* (who
  traded, with what PnL), never as a signal to follow.
- **Do not borrow the density that overwhelms newcomers.**
  **VERIFIED** (screensdesign + NFT Evening review): "The main portfolio
  screen is quite dense, and a new user might feel overwhelmed"; "Steep
  Learning Curve… rich in tools and dashboards, which can appear complex
  to non-tech-savvy users." Tailproof must onboard through the
  investigation itself (one mint → one report), not through a dashboard
  tour.
- **Do not borrow gamification or the soft-paywall upsell pattern.**
  Nansen Points (NXP) quests and "Go Nansen Pro" prompts are growth
  mechanics for a subscription product; Tailproof's first milestone has
  no subscriptions, no points, no paywall — and the design must not
  reserve space for them.
- **Do not borrow Nansen's AI as an oracle.** The showcase itself notes
  the failure mode: the agent's answer about Bitcoin addresses "revealed
  data availability issues… suggesting that coverage for certain chains
  or address formats could be improved and communicated more proactively".
  Tailproof's investigator must state coverage and gaps *before* the
  user has to discover them — UNKNOWN is a first-class answer, shown
  prominently, not discovered by accident.
- **Do not borrow the multi-chain sprawl or the EVM-first assumption.**
  Reviews note most features were "made with Ethereum's EVM in mind";
  Tailproof is Solana-first and must not dilute its Solana evidence
  depth to look multi-chain.

### Dimension-by-dimension honesty check (Nansen)

| Dimension | Status |
|---|---|
| Brand identity, navigation, composition | VERIFIED for marketing framing; INFERRED for app IA (left rail, top bar with chain filter, dashboard grammar) |
| Typography & hierarchy | Brand fonts VERIFIED ((K) Uniforma headline + Inter secondary, nansen.ai/brand); app type scale UNKNOWN |
| Colour system & gradients | Brand tokens VERIFIED (#00FFA7 / #09C385 / #122927, nansen.ai/brand); app surfaces UNKNOWN |
| Surface treatments & backgrounds | UNKNOWN |
| Data presentation / tables / density | INFERRED (dashboard grammar, Token God Mode, Wallet Profiler; dense portfolio screen VERIFIED as a described weakness) |
| Buttons / inputs / interactive states | INFERRED (pre-made prompts + free-form input; bottom sheets; hide-balance toggle) |
| Animations / transitions | UNKNOWN |
| Mobile responsiveness | INFERRED (dedicated Nansen AI app, iOS/Android; "browser-based mobile experience can feel clunky" per review — second-hand) |
| Overall polish | INFERRED (showcase rating 4.2/5 from 23 ratings; "dense but clear" portfolio dashboard) |

---

## Synthesis — 8 cross-product principles for Tailproof

These are the principles the directions (Step 3) should be judged
against. Each is grounded in at least two of the studies above; the
Tailproof application is the author's inference from the brief, not a
claim about any reference product.

**1. One question, one calm centre, then depth.**
Jupiter's centred swap card, Birdeye's paste-an-address search, Meteora's
table-as-product all agree: the first screen does one job. Tailproof's
first screen is a mint input and an Investigate action — nothing else
competes with it. Trending lists, leaderboards, heatmaps and discovery
feeds (Jupiter's crowded home, Birdeye's sidebar, Nansen's Moonshots) are
explicitly out. Depth lives one step in, behind the verdict.

**2. The report is a narrative, not a dashboard.**
Jupiter's Review sheet ("what am I giving / getting / what could change /
what does it cost"), Nansen's AI report after a visible thought process,
and Birdeye's one-token-one-page ordering converge on the same shape:
orientation → findings in sentences → evidence cited inline → what is
unknown → what to do next. Tailproof's investigation report should read
top-to-bottom as an argument, with every claim carrying its evidence
reference in the same line — never a grid of widgets the user must
assemble into a conclusion themselves. No universal score, ever (the
Birdeye-ecosystem 0–100 pattern is the anti-pattern).

**3. Show the working — especially the gaps.**
Nansen's visible "Thought process" and Jupiter's failure state in words
("nothing was swapped and you weren't charged") are the same principle:
transparency builds trust. Tailproof's investigator must show which
sources it consulted, which checks passed/failed, and what it could not
establish — with UNKNOWN rendered as prominently as VERIFIED. Meteora's
printed bin legend ("Purple = base, Cyan = quote, Grey = existing
liquidity") is the small version of the same rule: every colour and every
badge has its meaning printed next to it.

**4. Evidence next to the action, not on another page.**
Meteora puts Freeze/Mint Authority, Top 10 Holders % and lock % beside
Create Position / Ape In; Jupiter puts the Verified Mint indicator above
the Swap button; Birdeye puts the metrics panel beside the chart. In
Tailproof, authority state, holder concentration and liquidity depth sit
beside the verdict and beside each pool row — the user never has to leave
the finding to check the fact it rests on. Conversely, the *action* in
Tailproof is investigation, not trading: no swap, no "Ape", no position
management panels copied from Meteora's terminal.

**5. One accent with one meaning; semantic colour is not decoration.**
Jupiter's rule ("one accent, reserved for the primary action and the
target line, so it always means 'this is the thing'") is the discipline
Tailproof's Electric Lime needs — and the hardest constraint, because
Jupiter already owns lime-on-black in the Solana user's mind. Lime must
mean *the finding / the primary action* and nothing else; Teal must earn
a distinct, consistent meaning (the directions decide what — e.g. verified
evidence); up/down/warn keep their own semantic colours and never borrow
Lime or Teal. Meteora's amber/violet gradient and Jupiter's lime are both
off-limits as palettes; Tailproof's distinction must come from how
restrained the system is, not from a louder accent.

**6. A workspace with one job per panel — collapsible, not fixed.**
Meteora's Dynamic Terminal (left: pool/token/risk; centre-top: chart;
centre-bottom: positions/P&L; right: action panel; every panel resizable
and collapsible) and Nansen's dashboard grammar (filters → table/chart →
detail panel) give Tailproof its workspace shape: Identity/Evidence
left, Chart centre-top, Findings centre-bottom, AI Investigator right.
Each panel has one job and a collapse control; panels that have no job in
Tailproof (position management, portfolio, discovery feeds) are not built.
On mobile the workspace does not shrink — it re-composes into a sequence
(input → verdict → evidence → investigator), with filters and detail in
bottom sheets (Nansen's pattern), following Jupiter's phone bottom-bar
precedent of re-laying-out rather than squeezing.

**7. Density is earned, and disclosed progressively.**
Meteora's 21-column table and Birdeye's tabbed token page prove density
can be powerful — and both products' own reviews name the cost (Meteora:
"built for active LPs"; Birdeye: "steeper learning curve"; Nansen: "dense…
a new user might feel overwhelmed"). Tailproof's pool table shows the
~6 columns that answer "which pool, how liquid, how risky" (pool, price,
liquidity, volume, holders/top-10, authority/lock) with value + change in
the same cell (Meteora's pattern), and discloses the rest on row
expansion. Investigation depth is offered as two or three named modes
with a one-line "when to use it" and a stated default (Meteora's
Spot/Curve/Bid-Ask pattern), not a wall of toggles. Independent evidence
panels render as they land (Birdeye's eight-panel model), each with an
honest loading/empty/failed state — never a single blocking spinner.

**8. Plain language is a design material, not copywriting.**
Jupiter's audit principles ("Words over tooltips", "The explanation is
the animation", rounded prices with ±% chips instead of 12-decimal
figures), Meteora's one-line strategy descriptions, Birdeye's "what to
look for" holder guidance, and Nansen's pre-made prompts all point the
same way: the interface explains itself in sentences a nervous person can
read on touch, where tooltips don't exist. For Tailproof this means:
jargon (mint authority, freeze authority, bin step, Route C) is explained
in one line where it first appears; numbers are rounded with their
precision shown only on demand; every default is stated, never silent
(Jupiter's "1W silently selected" is the cautionary tale); and the
investigator offers suggested questions for newcomers alongside free-form
input for experts.

---

## What this study did not establish (for Step 3 to resolve)

- **Rendered visual truth for any product:** no colours (beyond
  second-hand hex), typefaces, spacing, radii, shadows, hover/focus
  states, or motion were measured from a live render. Any direction that
  cites a reference product's exact token values is over-claiming from
  this study and needs a live-browser check — with one exception added
  by the follow-up: Nansen's brand tokens (`#00FFA7` / `#09C385` /
  `#122927`, Uniforma + Inter) are verified *as brand tokens* from
  nansen.ai/brand, not as app values.
- **Jupiter typography:** Inter (extraction) vs Geist (redesign) is
  unresolved; the live app's type scale is UNKNOWN. The follow-up
  confirmed Jupiter's official brand-kit docs publish no hex values.
- **Birdeye visual system:** colour, type, surfaces and motion are
  entirely UNKNOWN from the sources available here; the follow-up
  confirmed the official brand-assets page publishes logos only. Its
  lessons in this file are structural (IA, tabs), not visual.
- **Nansen visual system (app):** app surfaces, body type scale,
  spacing and motion are still UNKNOWN; only the *brand* tokens and
  brand fonts were verified in the follow-up. Its lessons remain
  structural (AI transparency, dashboard grammar), not visual.
- **Meteora app surfaces and typography:** still UNKNOWN; the brand
  kit is logos only. Only the brand gradient/colour are corroborated
  (INFERRED, not verified from the official file).
- **Mobile behaviour:** verified only for Jupiter (review captures) and
  partially for Meteora (tablet column-dropping, sentence truncated in
  source); Birdeye and Nansen mobile behaviour is INFERRED from app
  announcements and second-hand reviews.
- **DexScreener** was considered as a third alternative and not given a
  full study; it appears only as a contrast in the Birdeye section
  (simpler, faster, weaker holder/top-trader analysis, per the guide's
  comparison table). If Step 3 wants a "fast and simple" counterweight,
  DexScreener deserves its own inspection rather than a borrowed verdict.

## Sources

- https://jup.ag/ (fetched 3 Dec 2026)
- https://tokentopnews.com/article/jupiter-review-2026-is-solanas-everything-exchange-worth-using/ (review, 10 Nov 2026)
- https://jup-redesign.vercel.app/process (independent redesign audit; captures 17 Oct 2026)
- https://www.webdesignhot.com/design.md/jupiter/ (secondary design-system extraction — treat hex/type as INFERRED)
- https://app.meteora.ag/ (fetched 3 Dec 2026)
- https://docs.meteora.ag/user-guides/how-to-use-dlmm/dynamic-terminal (updated 14 Nov 2026)
- https://coinlive.me/meteora-review-2026-solanas-liquidity-layer-from-dlmm-bins-to-the-libra-lawsuit/ (review; capture 9 Nov 2026)
- https://react-web3-icons.vercel.app/icons/dex/meteora/ (brand-kit record — gradient INFERRED)
- https://birdeye.so/ (fetched 3 Dec 2026)
- https://madeonsol.com/blog/how-to-use-birdeye (guide, 2026)
- https://data.birdeye.so/docs/use-cases/risk-and-integrity/token-investigation-dashboard
- https://solanacompass.com/learn/breakpoint-24/breakpoint-2024-product-keynote-birdeye-kha-nguyen (Breakpoint 2024)
- https://nansen.ai/ (fetched 3 Dec 2026)
- https://screensdesign.com/showcase/nansen-ai (7-screen breakdown)
- https://nftevening.com/nansen-review/ (review, 2026)
- https://www.nansenyn.top/ (tutorial)

## Live-reference verification — follow-up sources (3 Dec 2026)

- https://nansen.ai/brand (Nansen's own brand page — palette + type, VERIFIED as brand tokens)
- https://react-web3-icons.vercel.app/icons/dex/meteora/ (Meteora icon record — gradient + brand colour, sourced from the official brand-kit SVG)
- https://react-web3-icons.vercel.app/icons/tracker/nansen/ (Nansen icon record — brand colour #00ffa7, sourced from nansen.ai/brand)
- https://github.com/MeteoraAg/brand-kit (public; contains meteora-v2/symbol/symbol.svg — file presence confirmed, gradient stops not read; raw SVG fetch timed out)
- https://docs.meteora.ag/resources/miscellaneous/brand-kit (official docs — download-only, no hex)
- https://docs.jup.ag/user-docs/more/brand-kit (official docs — download + labelling only, no hex)
- https://birdeyeterminal.com/docs/brand-assets (official brand assets — logo variants only, no palette)
- https://birdeyeterminal.com/ (Birdeye Terminal app — full token table as text, no CSS)
- https://app.nansen.ai/ (Nansen app — no usable content via text fetch)
- https://www.webdesignhot.com/design.md/jupiter/ (secondary extraction — full Jupiter token list; corroborated by the independent redesign tokens, still INFERRED)
- https://jup-redesign.vercel.app/process (independent redesign audit — token list corroborating the extraction)
