# Jupiter quote fixtures — provenance (write-once, never overwritten)
#
# Source: Jupiter Swap API v1 quote endpoint, keyless, $0
#   GET https://api.jup.ag/swap/v1/quote
#     ?inputMint=9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump (JOB)
#     &outputMint=So11111111111111111111111111111111111111112 (WSOL)
#     &amount=<tier size at the GeckoTerminal spot price 0.003479898354>
#     &slippageBps=50
# Fetched live: 2026-12-09 ~08:19 WAT (07:19 UTC) by the
# insight-04-executability implementer, saved verbatim (no edits).
# Each file is one tier's full response body. All three routes route
# 100% through the measurable PumpSwap pool
# HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8.
#
# sha256 (verified at save time):
#   jupiter_quote_job_500_2026-12-09.json    b01ee877c8e9e258c389b75b92fab766b911de6cbf9f1f50d48ac8407f52387b
#   jupiter_quote_job_2500_2026-12-09.json   01569438aaa9e3b10616f129d2acf2c62be9c917fae5bf2d95f63aa44d2b002b
#   jupiter_quote_job_10000_2026-12-09.json  297b17359feb0ab9b0b425e4e7628a07e5d08f2a488154de466dd37b63103f9b
#
# Realised values from these responses (Jupiter's own swapUsdValue):
#   $500   -> $493.57 (1.29% below nominal), priceImpactPct 0.0137190994529027204181419692
#   $2,500 -> $2,422.05 (3.12% below nominal), priceImpactPct 0.032032379912271295625527402
#   $10,000 -> $9,058.21 (9.42% below nominal), priceImpactPct 0.0949741366014281678548271822
# Note: the $500 tier was quoted twice during the probe (once before
# the fixtures were saved); the two quotes differ (priceImpactPct
# 0.00429 vs 0.01372) because quotes are live point-in-time
# observations. The saved file is the second quote.
#
# Token API v2 search fixtures (D-19A candidate discovery) — provenance
# (write-once, never overwritten)
#
# Source: Jupiter Token API v2 search endpoint, keyless, $0
#   GET https://api.jup.ag/tokens/v2/search?query=JOB
#   GET https://api.jup.ag/tokens/v2/search?query=<JOB mint>,<CLuL5fpf mint>
# Fetched live: 2026-12-09 ~12:51-12:52 UTC (13:51-13:52 WAT) by the
# D-19A implementer, saved verbatim (no edits). No API key was sent.
# The JOB name search returned 20 tokens (the documented default —
# "closest matches for a name or symbol (20 by default)"), first
# result the submitted JOB mint itself (isVerified True). The batch
# mint lookup returned both mints with name/symbol/verification/dev/
# launchpad/createdAt. Rate-limit headers present on both calls
# (x-ratelimit-remaining 3, x-ratelimit-current 2).
#
# sha256 (verified at save time):
#   jupiter_token_search_JOB_2026-12-09.json          6306a71caeac54042716d0f75d0553bdf44e299a2dd8966933f81219b9840f31
#   jupiter_token_lookup_JOB_CLuL5fpf_2026-12-09.json 895b5edd4b1ecffa654fb3f4bc19a4447ba4d1e7dabef011d8412b7080c4661f
#
# Notable values in these responses (Jupiter's own fields):
#   JOB (9Pq7aLAbh…): DogWifJob / JOB, isVerified True,
#     dev BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo,
#     launchpad pump.fun, createdAt 2026-10-27T19:13:28Z.
#   CLuL5fpf… (2026-12-02 copycat): DogWifJob / JOB, isVerified
#     absent (None), dev Dv4jXZWs4CG7TNApPLETGbNtyBnH3qhUaQht1MVEyEhY,
#     launchpad pump.fun, createdAt 2026-12-02T18:25:18Z.
# The two mints have different dev addresses: no shared creator.
