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
