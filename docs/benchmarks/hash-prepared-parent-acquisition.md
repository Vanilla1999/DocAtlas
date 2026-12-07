# Prepared parent acquisition (research arm)

Base: 8bc681cddd0dfb77e0619f18ee1fba0788c280cb, PR #262.

Opt-in only: DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH=checked-structure-v2,
DOCATLAS_EXPERIMENT_JOINT_TERMS=char4,
DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH=parents-v1.

The prepared generation already contains author-heading nodes and their child
windows. Resolve immediate ancestor using canonical heading path/level and
source coordinates within the same active generation, source identity and
existing metadata filters. Use up to 64 ranked lexical seed rows, at most
8 target windows per parent and 32 newly discovered windows (within the existing
256-candidate, byte and estimated-token ceiling). A full pool trades lower
ranked seeds for the new targets; this trade-off is measured, not hidden.
Ordinary source/reference checking is unchanged. The checked graph also
verifies the immediate heading-parent relation from live source coordinates
when sibling sections are missing. No synthetic evidence or lexical score
is assigned to structural targets. No database schema change or query write.

This is a first structural graph retrieval arm, not a semantic HASH entity
graph or a cross-document graph. It cannot solve a zero-seed multilingual
query. A long parent can exceed its window cap, and relevance/budget selection
may still omit a retrieved parent. Default remains off.

Comparison: the existing 44 frozen questions and source hashes, both arms
on the same runner, v2+char4 on both, 3000 tokens and 12000 bytes, public
stdio MCP, unchanged frozen evaluator. Strict position counts are heterogeneous
witness positions, not individual atomic facts. The comparison also records
raw_checked/post_prune/eligible coverage. The public integration scenario
requires a parent absent from the old pool (intervening sibling), recovery in
the new output, source fidelity, module isolation, no seed behavior and stale
source refusal. No generated answer or independent holdout claim.

## First measured paired execution

[Run 47927088405](https://github.com/Vanilla1999/DocAtlas/actions/runs/47927088405),
product commit `0ef32d0a36901a4ddc9dfd30a24c50127ce1a4ba`.
All 88 installed public MCP calls returned, no source/policy/budget errors.
Same runner, same traces enabled, no model calls.

| Metric | Old checked v2 + char4 | Prepared parents |
| --- | ---: | ---: |
| Strict raw checked positions /51 | 42 | 43 |
| Strict final positions /51 | 39 | 40 |
| Strict complete supported cases /35 | 30 | 31 |
| p50 actual text tokens | 2331 | 2338 |
| p95 actual text tokens | 2508 | 2514 |
| p50 wall seconds | 1.464 | 1.523 |
| p95 wall seconds | 4.232 | 4.304 |
| Empty negative retrievals /9 | 1 | 1 |

M2 is the sole changed strict coverage: original checked pool 20 rows, 5/6
positions; new 21 rows, 6/6 positions; all survive pruning, eligibility and
delivery. Tokens 1702 -> 1745. M1 still has no seed; E01 still loses the
required witness in selection/delivery budgeting. No strict witness regression
on these questions. No general quality or generated-answer claim.

First CI run is red: module-size check passed, but the new test module was
not yet classified (pytest stopped at collection, so no test pass is claimed).
The comparison executed all 88 calls and saved the complete scores and raw
evidence; its final exit gate incorrectly required 44 observed raw_checked
traces per arm. Empty M1 and M4 have no stage trace. The follow-up registers
the behavioral module and fixes accounting of empty public replies without
claiming an observed stage. It replays the saved 88 replies with identical
product source rather than repeating the comparison solely to fix the harness.

Validation run [47928152139](https://github.com/Vanilla1999/DocAtlas/actions/runs/47928152139):
all five public integration scenarios and module size passed, including the
new nonadjacent ancestor recovery, no-seed negative, scope, stale-source
and read-only checks. The first saved-reply replay stopped at the wrapper
format (the exact MCP response is under `wire`); the replay adapter was
corrected, not the product or gold. No new comparative MCP calls were made.
