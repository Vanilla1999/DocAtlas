# HASH selector exchange: bounded local-search study

Base: selector forensics at bf85d0846d28a2429b6640a4b7453c4110720649
(product from PR #264). Product code and defaults unchanged.

## Research protocol

[Paired CI 48027160421](https://github.com/Vanilla1999/DocAtlas/actions/runs/48027160421).
Four research-only variants of the installed public MCP service, same 44
original questions plus four constructed link cases, same source bytes,
language declarations and SKILL preflight, prepared generation, acquisition
graph, char4 scorer and 3000-token/12000-byte cap:

* baseline: original graph greedy and original cost guards;
* late-cost: check final assembled representation instead of intermediate cost;
* bundle-cost: late-cost plus raw JSON byte proxy of the complete incremental
  explicit bundle rather than just its seed in the priority denominator;
* exchange: bundle-cost plus two rounds of one/two-whole-batch local exchange
  before local structural-neighbor fill. Max 12 exact-fit proposals per round,
  using the declared set objective sum of existing per-row lexical relevance
  plus weighted union query-feature score. This is a set extension of the
  singleton numerator, not a semantic objective or global optimum guarantee.

All arms share request-local exact-packet pricing memoization (never cache
source authorization), compact compressed trace receipts with raw rows and
normalized snapshot digests, and research-mode continuation binding.
No gold enters the selector. Compare raw, post-prune and eligible rows and
snapshot hashes plus graph edges; report any changed whole-pool pruning due
to late-cost separately. Original strict witness scorer unchanged.
No independent holdout or generated-answer test.

## Completed offline diagnostic on the previous E01 calls

Source artifact 16151721589 from successful forensic CI 48023906974, exact
saved checked rows, graph decisions, final compact reply and target trials.
Recomputed the original char4 score (target row 67: 0.18788401215003578)
and accepted batch order. Enumerated all one/two-whole-batch removals from
the saved baseline and late-cost final sets, then add target 67 alone
or its explicit bundle (67,35,100). Utility is sum of per-row existing
relevance plus weighted union query feature score, same declared set
objective as the new study. This is an offline gold-directed diagnostic
of feasible directions, not a new selected result.

| Saved state | Baseline | Late-cost |
|---|---:|---:|
| Final rows | 18 | 23 |
| Accepted batches | 13 | 18 |
| One/two-batch removal combinations | 91 | 171 |
| Current set objective | 5.404455 | 6.681359 |
| Positive gain with target alone | 0 | 0 |
| Best target-alone gain | -0.069505 | -0.036671 |
| Positive gain with full target bundle | 12 | 33 |
| Positive full-bundle proposals within byte limit (reconstruction only) | 12 | 3 |

The compact wire envelope was reconstructed from the saved final reply and
raw rows, updating selected/omitted/remaining counts, preserving original
ref/path/section/span/text and rebuilding group indices. Reproduced actual
baseline and late-cost compact UTF-8 byte lengths (9129,11624) exactly.
All five layouts evaluated for byte length only. In late-cost, the best
byte-feasible positive full-bundle proposal removes rows 21 and 28, adds
67,35,100, yields +0.00705091 utility and 11889 bytes in compact layout.
No tokenizer or full live source packet rebuild was available for that
offline swap; token feasibility and actual MCP delivery are not asserted.
Positive proposals are not necessarily among the bounded optimizer's top
exact trials. This distinguishes failure of the objective to favor the
answer by itself from a possible search/cost interaction for its bundle.
