# Helius DAS getAsset fixtures (D-19A candidate discovery) — provenance
# (write-once, never overwritten)
#
# Source: Helius DAS API via the registered custom.helius connector
# (mainnet.helius-rpc.com, api-key query param via surrogate — the key
# value never appears in any file). DAS methods are JSON-RPC on the
# same RPC host. Cost basis per Helius docs: 10 credits per DAS call
# (all DAS methods); free plan 1,000,000 credits/month, no card.
#   getAsset {"id": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"}
#   getAssetBatch {"ids": ["9Pq7aLAbh…", "CLuL5fpfQds1RrREz5ZVDoM1frETjj5pfeVc55xupump"]}
# Fetched live: 2026-12-09 ~12:52 UTC (13:52 WAT) by the D-19A
# implementer. Each file is the RPC `result` object (the JSON-RPC
# envelope stripped — the client returns `result`, so the fixture is
# what the parser receives), saved verbatim otherwise (no edits).
#
# sha256 (verified at save time):
#   das_get_asset_JOB_2026-12-09.json                 2ebfd5be4d66472137ff0beff71b0f3de0f2b0d1450a3e0d7b75429fce8033e8
#   das_get_asset_batch_JOB_CLuL5fpf_2026-12-09.json  c4de26607b1d079eecb10684896ce2998f34778ac68f9e2099faeb603056afb9
#
# Notable values in these responses (DAS's own fields):
#   JOB: name DogWifJob, symbol JOB, description "IT'S\nLITERALLY\nJUST
#     A DOG\nWIF A JOB.", json_uri https://sumo-ipfs.quicknode-ipfs.com/
#     ipfs/QmYipKxs7TzPP4NUS5oviSXEwVqDbQ1H3hSXD7BNTGPgda, image
#     https://sumo-ipfs.quicknode-ipfs.com/ipfs/Qmc6hJFNBg2aBjoAho7zWyuB2p4GKHqSD95UV8SyWQUobj,
#     external_url https://dogwifjob.com, creators [], mutable True,
#     interface FungibleToken, token_program Token-2022
#     (TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb).
#   CLuL5fpf…: SAME description verbatim ("IT'S\nLITERALLY\nJUST A DOG\n
#     WIF A JOB.") but a DIFFERENT json_uri (turbo-gateway.com) and a
#     DIFFERENT image URI — copied description, different metadata
#     URI/image. creators [] (DAS reports no creators for these
#     pump.fun tokens — the observed shape, not proof of no creator).
