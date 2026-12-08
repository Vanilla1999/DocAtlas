# HASH body + own heading RRF study

Research branch based on e7adf71bfad833174d2045f60e40146372d6689a.
Product unchanged from PR #264. Compare the original checked HASH v2
selector against body + own section heading reciprocal rank fusion.
K=60 fixed before comparison. The body lane is the actual existing
greedy priority (including marginal Char4 IDF coverage and the original
raw JSON byte proxy). Heading lane uses independent IDF over distinct
source-bound section identities and only the last segment of the checked
section metadata. Average tied ranks. Both lanes rerank the remaining
eligible singleton roots each step; fuse and break ties with the original
body priority. Heading does not change admissibility, graph edges, Otsu,
source binding, the original question or its translation. Both use the
same original budget guards and request-local exact-packet price memo.
No gold in scoring. No model or generated answer.

Paired public installed stdio benchmark: 44 frozen cases plus four
separate constructed link cases, 96 context calls, 20 status calls,
same prepared store per project, original 3000 token/12000 byte cap.
Verify ordered checked/pruned/eligible row and snapshot digests and
graph-edge digests. Keep exact wire receipts and compressed traces,
including RRF first ranking and selected seed ranks. Report any strict
gains/losses and post-run essential diagnostics separately.
This is a seen-corpus test, not a held-out evaluation.

## Measured result (CI PASS)

[CI 48035545358](https://github.com/Vanilla1999/DocAtlas/actions/runs/48035545358),
research commit `7ae41b052aec0f4fb3bdc4f0be8cf5b9a8ea9fff`. 96 public get_docs_context
calls, 20 docs_status calls, ten prepared projects, no runtime errors and
zero model/generator calls. Same prepared store per paired project.
Module size gate passed. No full repository CI claim.

| Frozen 44 cases | Baseline | RRF heading |
|---|---:|---:|
| Eligible strict positions /51 | 51 | 51 |
| Strict wire positions /51 | 48 | 48 |
| Strict complete supported cases /35 | 32 | 32 |
| Context tokens p50 | 2324 | 2311 |
| Context tokens p95 | 2514 | 2489 |
| Total context tokens | 95090 | 94194 |
| Negative-case context tokens (9 cases) | 20693 | 20735 |
| Context wall seconds p50 | 1.659 | 1.722 |
| Context wall seconds p95 | 4.115 | 4.382 |
| Fit checks / cache hits | 4074 / 2210 | 4002 / 2159 |

All 48 paired cases match ordered raw checked, post-prune and eligible
row and snapshot digests, and graph edge digest. All strict delivered
witness sets match case-by-case (no gain or regression). Constructed link
cases stay 8/9 positions and 3/4 complete. XL04 second-hop remains outside
acquisition. Same old fitting guards, no late-cost/exchange intervention.
The one-run timing is descriptive, not a replicated latency benchmark.

## E01 essential answer recovered

Checked row 67 (configuration-files.md 19–29) contains the six file names.
Baseline considers the target after 18 selected rows and rejects its bundle
[67,35,100], seed and single-row attempt for wire_budget. RRF initially
ranks it 8th among 149 seeds (body rank 46, mean tied heading rank 5.5).
At greedy ordinal 8 with seven previously selected rows, the body rank is
still 46 and heading rank 3.5. The original explicit bundle [67,35,100]
passes the actual unchanged wire fitter.

| E01 | Baseline | RRF |
|---|---:|---:|
| Final visible rows | 18 | 17 |
| Actual wire tokens | 2369 | 2357 |
| Supported file names delivered | 1/6 | 6/6 |
| Strict frozen block | missing | missing |

The strict E01 witness includes lines 19–30. Line 30 starts the separate
statement about placement at the project root and exporting configuration
objects. RRF delivers the entire requested enumeration in the exact source
row 19–29, not that extra line. Do not silently rewrite the frozen oracle.
Separate post-run question-essential checks show P03 naming rule and
E04 ignore/default patterns remain present, and E05 preserves the jiti
2.2.0+ requirement and native Node alternative. Thus the named diagnostic
essential coverage goes 50/51 -> 51/51, 34/35 -> 35/35 supported/documented
cases, including partial cases for their documented parts only. This is
a known-corpus witness audit, not a blind generated-answer accuracy rate.

M1 retains 8/8 under the restored SKILL language protocol, M2 6/6.
All nine unsupported frozen cases still retrieve nonempty context; RRF
does not demonstrate improved answerability discrimination.

## Artifact and independent wire check

Artifact 16156137261, 12865100 bytes,
SHA256 a3d58e2b80ed6094221686671fc6cd36bfd3fd76e31d39759d508977e4a2ce18.
Independent offline reading of the exact downloaded ZIP verified this hash,
all 96 selected-output/public-MCP ordered source rows and raw phase row
digests, byte counts and row counts; allowed only the existing documented
representation omissions (content_sha256 and compact source_uri).
88 compact and eight standalone wire packets. No new product calls.
The independent check did not re-tokenize or re-score the full frozen gold;
those checks were done by the public CI harness.

## Decision

RRF body + own heading is the first tested scoring intervention that
recovers E01's complete required list at the same cap without losing
any strict witness on this corpus. Keep this research variant separate:
the selected heading metadata is a ranking signal, not semantic proof,
and the known E01 was used to motivate the study. Next qualify on unseen
documents and questions, including heading distractors, inherited headings,
generic headings and cross-document requirements, and on negative/partial
cases with a host answerability evaluation. No product implementation or
default change yet. Do not merge based on the seen-corpus score alone.
