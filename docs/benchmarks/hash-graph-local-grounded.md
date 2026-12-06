# Grounded 3.2.1: local model-free comparison

## Execution receipts

- Exact original Grounded npm package 3.2.1, Node 22.23.5, transferred from [offline-runtime workflow](https://github.com/Vanilla1999/DocAtlas/actions/runs/47709493634). All seven archive parts and complete runtime SHA-256 verified before execution in an offline local container.
- Same frozen V40 plus Meridian corpus, 44 unchanged questions, all 21 source documents indexed, 132 chunks, no missing/unexpected indexed paths and **zero non-null embeddings**.
- 44 primary local MCP stdio queries with limit=5, then 220 additional queries at limits 1 through 5. All completed without errors. No model credentials or generated answers.
- Compared to 176 original DocAtlas public MCP calls at commit 34be78e598e6bcb222af2cb7b67d6777e8a68d4a ([execution](https://github.com/Vanilla1999/DocAtlas/actions/runs/47707819396), [wire extraction](https://github.com/Vanilla1999/DocAtlas/actions/runs/47710096725)). Different hosts: latency comparison is not controlled.
- The previous CI failure was reproduced locally: Grounded's schema requires embeddingModel to be a string; null resets configuration and loses allowedRoots. Corrected configuration plus an isolated credential-free environment and SQL embedding audit restores legitimate lexical indexing.

## Results

The frozen strict span score is unchanged. An additional post-run question-essential literal witness audit inspected strict misses on both systems, accepting formatting differences and explicitly documented equivalent source locations, but not guessing missing facts. This is not a blinded independent gold, not a new held-out benchmark and not generated-answer quality. Meridian positions retained as originally defined.

| Arm | Strict complete /35 | Reviewed complete /35 | Reviewed positions /51 | p50 model-visible tokens |
| --- | ---: | ---: | ---: | ---: |
| DocAtlas native | 29 | 30 | 39 | 2265 |
| HASH links-v1 | 30 | 31 | 40 | 2343 |
| HASH structure-v2 | 29 | 32 | 41 | 2326 |
| HASH structure-v2 + char4 | 30 | 32 | 41 | 2324 |
| Grounded limit=5, native | 22 | 34 | 43 | 4295 |
| Grounded limit=5, whole-result prefix capped at 3000 | 20 | 30 | 39 | 2311 |

Grounded native has 30/44 responses above the conservative cap. The prefix is a separate external truncation policy, not a built-in Grounded token budget. One empty negative retrieval per arm, not an answer correctness measure.

## Grounded fixed-limit sweep (44 queries per limit)

| Limit | Native reviewed complete /35 | Native p50 tokens | Native over 3000 /44 | Capped prefix reviewed complete /35 | Capped prefix p50 tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 24 | 576 | 0 | 24 | 576 |
| 2 | 30 | 1537 | 5 | 29 | 1534 |
| 3 | 31 | 2642 | 17 | 29 | 1846 |
| 4 | 31 | 3360 | 28 | 29 | 1976 |
| 5 | 34 | 4295 | 30 | 30 | 2311 |

## Interpretation

- Under the external whole-result 3000-token cap, structure-v2 covered 32/35 question-essential evidence cases versus the best tested Grounded fixed-limit prefix's 30/35. Uncapped Grounded reached 34/35. No general superiority claim.
- Grounded's strict score undercounts visible content: Black default line length and Textual single-refresh rule are genuinely delivered. DocAtlas's strict score also undercounts Poetry's variable conversion and ESLint's ignore rules, where necessary text survives but examples or original long spans do not. ESLint E04 has an equivalent allowed source in configuration-files.md; the same alternative is applied to both systems.
- All DocAtlas arms genuinely miss V40-E01 (six flat-config filenames), Russian Meridian V-M1 (all eight positions) and V-M2's execution-versus-ownership qualifier. Grounded retrieves E01 and all six V-M2 positions but also misses Russian V-M1 without translation. Structural v2 restores T02 and V03 versus native. Graphs cannot recover an unacquired row.
- Local Grounded p50 query wall time ~3 ms; prior CI DocAtlas v2 ~2.27 s. This is not an apples-to-apples latency claim; profile both on one host. Grounded's larger native context is a real token tradeoff.

The original public wire files, local raw MCP responses, source manifests, reproducible scripts, null-config reproduction and audit receipts were exported in the conversation as grounded-3.2.1-local-comparison.zip (SHA-256 7334a5de63894db94f15a5deaae9a6583a8f7cc3dda8a8cc937db4d6cf1abe6c). Original frozen benchmark inputs and oracles are not modified. Keep graph experiment opt-in and PR draft pending independently reviewed quality and same-host timing.
