# HASH selector loss forensics

Research-only branch, based on PR #264 head e7e3714a5992d627efacbe42a1543741aa4588a8.
Product source is unchanged. No model or generated answer calls.

## Evidence and scope

[CI 48023906974](https://github.com/Vanilla1999/DocAtlas/actions/runs/48023906974):
PASS, commit 8f24b4a632145365cc66d4bbf39502ca8e8ca0f9. The offline audit reads the exact saved
language-corrected parents-links arm from CI 48017190757 (44 frozen and
four constructed questions, reported separately in the original comparison).
The source SHA256 inventory is verified against the frozen inputs; selected
row counts and frozen scores are checked against saved public responses.
The E01 priority replay reproduces every greedy seed choice (145).
The separate targeted experiment makes two installed public stdio MCP
context calls, two docs_status calls and one preparation, same corpus,
catalog language, store, raw checked rows and snapshot digest, char4,
pruning, and 3000-token/12000-byte cap. No gold enters runtime selection;
the complete enumeration is detected only by the observation/score code.
Only runtime guard order in the standalone text lane is changed in
late-cost. Instrumented latency is not a production latency estimate.
Large traces are stored compressed. No full repository CI, unseen test
corpus or generated-answer-quality claim.

## What the actual selector optimizes

In checked_evidence_graph.py, v2 ranks a singleton seed by

    (relevance(seed) + uncovered query-feature mass(seed)) / sqrt(raw JSON bytes(seed))

The relevance is normalized IDF-weighted query char4 intersection. IDF
counts raw checked windows rather than independent documents or propositions.
Neither lexical overlap nor new query-gram coverage proves a fact answers
the question. Absolute relevance remains positive after lexical coverage
saturates. Graph explicit neighbors are tried as a bundle, but v2 prices
the seed alone for priority. Local structural neighbors are appended after
seed competition. A rejected bundle is tried as seed and then single row.
Already accepted rows are never exchanged to make room for a later candidate.
Actual wire fitting happens separately.

## E01: why the complete enumeration loses

The correct original row is index 67, configuration-files.md lines 19–29,
93 source-text tokens; 930 raw JSON bytes. Initial lexical priority rank
46/149 seeds, score 0.187884. Same seed pool with words: score 0.117170,
rank 94 (ranking-only diagnostic, not a full word-mode public run).
Native rank 68 from corrected acquisition trace. 256 checked rows,
176 eligible. The verified greedy replay considers the correct row at
seed ordinal 46, after 18 other rows. At that point 57/59 query char4
features and 93.5622% of weighted query-feature mass are covered, but
only eslint.config.js is in the delivered packet. Target new coverage
is zero. Its own 25/59 matched grams include no new gram at this point.
It is rejected three times for wire_budget (bundle [67,35,100], seed
[67], single row [67]). No retraction follows selection.

The query word filenames has df=1, IDF=5.143611; flat df=2,
IDF=4.632785. Neither appears as a word in the correct enumeration
("configuration file may be named"). The selected filenames passage
is about filenames starting with a dot. Introduction relevance 0.302793,
CLI --inspect-config 0.332421, configuration file resolution 0.327564,
correct answer 0.187884. The selector can reward the wrong kind of
lexical match. Seven selected rows arrive in two explicit bundles;
the five-row configuration-object naming bundle is ranked using its
seed rather than the price of all its new rows. Eleven of 18 selected
rows add zero new query grams. Zero novelty is not proof of semantic
irrelevance: distinct conditions can have the same query matches.

## Corpus-level trace accounting (parents-links, corrected language)

| Metric | Value |
|---|---:|
| Saved cases / graph selected | 48 / 48 |
| Graph decisions | 4008 |
| Selected batches | 666 |
| wire_budget rejects | 3342 |
| Repeated observed trial states | 2167 |
| Retracted rows | 0 |
| Single-query, no-explicit-locator char4 cases | 38 |
| Selected rows in that subset | 553 |
| Zero-new-query-gram rows | 290 |
| Exact source bytes in final selected rows (all 48) | 233998 |
| Repeated overlapping source bytes | 0 |

Repeated observable trial states are keyed on the accepted prefix, added
indices, and recorded budget/reference state, not exact serialized packet
hashes. The targeted live run below measures actual exact packet hashes.
Exact overlap is computed by locating each original row within its stated
source line span; no ambiguous rows in this run. No overlap does not prove
semantic distinctness, and zero new query features does not prove duplication.
Do not delete all zero-novelty rows: E01 itself has zero novelty.

## Current-head controlled pricing ablation

Both targeted calls have the same 256 checked rows and normalized row/snapshot
hashes. The normal renderer attempts the target after 18 selected rows.

| Actual captured baseline trial | Model view tokens | Standalone literal tokens | Assembled tokens | Fits 3000 and 12000 bytes after assembly |
|---|---:|---:|---:|---|
| 18 selected + target (19 rows) | 2673 | 3124 | 2514 | yes (9673 bytes) |
| 18 selected + target and two links (21 rows) | 2909 | 3446 | 2756 | yes (10568 bytes) |

Both trials actually rejected by standalone_context_output_limit. The
offline renderer exposes the layouts at a diagnostic ceiling of 12000
tokens, then independently compares actual bytes and tokens to the original
3000/12000 limits. Compact decoding preserves every non-source_uri field;
the existing compact policy intentionally omits the per-row storage handle.
No oversized reply is delivered.

| Real public reply | Baseline | Late-cost only |
|---|---:|---:|
| Selected rows | 18 | 23 |
| Actual wire tokens | 2370 | 2995 |
| Complete enumeration | no | no |
| Literal supported filenames delivered | 1/6 | 1/6 |
| _delivery_fits calls | 449 | 453 |
| Distinct exact packet hashes | 156 | 159 |
| Repeated exact packet calls | 293 | 294 |

In late-cost the freed space is consumed earlier in the same greedy
competition. When target is tried with 23 already selected rows, the
24-row assembled packet costs 3139 tokens and 12168 bytes. The rejection
is now justified. Thus the premature cost guard is real but fixing
cost order alone cannot solve E01. The old ranking/irreversible
allocation is a separate problem. No claim that a ranking replacement
already works, and no new scoring rule tested in production.

## Recommended next controlled experiment

Keep FTS5, BM25, acquisition graph, validation, Otsu and the frozen
language protocol fixed. Use the same checked pools and original caps.

1. Price candidates at the final representation; memoize only identical
   trial packets within one request, with no authority change.
2. Independently compare priority based on own-row vs full incremental bundle
   cost, and distinguish query-term overlap from evidence diversity.
3. Compare irreversible greedy vs bounded one/two-row exchange/repacking;
   measure final witness coverage, not number of selected rows.
4. Evaluate separately on previously unseen list/default/condition and
   no-answer questions before adopting a new selection policy.

The previously corrected 51-position frozen benchmark has 51/51 in the
eligible pool, 48/51 strict final and 50/51 post-run diagnostic essential
coverage. The meaningful frozen failure is E01. XL04 remains a separately
constructed two-hop acquisition limitation. This is not a claim of overall
98% answer accuracy.
