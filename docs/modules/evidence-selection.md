# Evidence selection module

## Responsibility

Evidence selection turns current eligible candidates into source-bound,
retrieval-only context. It checks catalog membership, project and module scope,
freshness, source identity, and visible support for each explicit query before
returning evidence. A useful partial passage may be returned with missing
coverage; uncertainty must not become a fabricated complete answer.

`ContextSelectionDecision` records selected evidence IDs and covered or missing
query IDs. Original-query coverage and explicit lookup coverage remain separate.
The compatibility `ProjectAnswerContract` does not compile a
free-form documentation question into inferred proof obligations.

## Contract with question planning

Question planning preserves the original request and explicit lookups. Selection
consumes those requests without inventing subjects, relations, translations, or
expected answers. A lexical match and an exact quote do not establish entailment.

Project-only reads bypass answer certification. The host may use returned
sources to explain supported facts while identifying missing information.
Selection and `docs_context` flags cannot authorize an edit.

## Native multilingual selection

After source validation, the native route selects from the combined original
question and explicit lookup/translation candidates. Content matches determine
relevance; technical source labels do not stand in for an answer. Selection
accounts for coverage across the explicit queries and keeps whole source-bound
passages rather than taking an arbitrary prefix of the retrieval order.
Query relevance stays fixed for complementary sections; source-text similarity
discounts redundant sections once. Word frequencies are
measured on the checked pool, so common words have less influence than rare
terms. These are ranking signals, not a learned answer-sufficiency threshold.

Budget checks price the actual delivery representation with source references
and provenance. Attribution is recomputed for the selected text, omitted
candidates remain visible as omissions, and coverage stays unverified. A lexical
ranking signal is not a semantic proof or a certificate that no answer exists.
Research flags, off by default, vary native selection without a dictionary:
`DOCATLAS_EXPERIMENT_JOINT_TERMS=char4` (character 4-gram query matches, word
redundancy), `DOCATLAS_EXPERIMENT_JOINT_PRIORITY=gain` (greedy order by marginal
gain instead of gain per square root of row bytes) and
`DOCATLAS_EXPERIMENT_JOINT_FUSION=max_shared_scale` (the best explicit query on
one pool-wide scale instead of the mean of per-query scales). Results and the
blind gate outcome are in `eval/blind_project_context/STEP3_DICTIONARY_FREE_RU.md`.
`DOCATLAS_EXPERIMENT_POOL_PRUNE` first narrows the checked pool to whole
source sections that dictionary-free views keep, each view cut by Otsu's split
of its own scores. Native selection uses `body` when the variable is unset
(accepted by the blind gate, `eval/blind_project_context/STEP7_CONTEXT7_PATH_RU.md`);
`off` restores the whole pool. Native pruning only settles competition for the
delivery budget: a checked pool whose rows all fit the delivery and reference
limits is not pruned in any mode; later eligibility and gain checks still apply.
`body` keeps sections that both the retrieval
BM25 score and the character 4-gram body match keep; `vote` keeps a section
that at least two of three views keep, the third being the heading-path match;
`heading` and `heading_or_body` exist for comparison; `own_heading_or_body`
is `heading_or_body` with the heading view reading only a section's own
heading, not the parent titles its sibling sections share. Word rarity stays a
statistic of the whole checked pool. Results and the blind gate outcome are in
`eval/blind_project_context/STEP4_POOL_PRUNING_RU.md`. The same filter can run in
front of the optional MiniLM section policy (there it stays off unless the
variable is set), so the model scores only the kept sections; its receipt is
`retrieval_diagnostics.pool_pruning`
(`eval/blind_project_context/STEP5_PRE_SELECTION_FILTER_RU.md`).
Two more research flags, off by default, are measured in
`eval/blind_project_context/STEP7_CONTEXT7_PATH_RU.md`:
`DOCATLAS_EXPERIMENT_JOINT_CUT=otsu_mean|otsu_union` keeps only the upper Otsu
class of sections by relevance before the greedy loop, and
`DOCATLAS_EXPERIMENT_JOINT_RELEVANCE=dense|dense_hybrid` ranks rows by a local
multilingual-E5 embedding (`DOCATLAS_EXPERIMENT_DENSE_PATH`) alone or averaged
with the lexical lane, like `mini|hybrid` do with the cross-encoder.
The optional MiniLM section policy remains separate from native selection.
Its integration audit compares delivered rows with the full checked input of
the same call and independently verifies the frozen source corpus and facts.
The native response is itself selected and is used only as a delivery-cost
comparison, not as the complete candidate pool for the MiniLM audit.

## Experimental checked evidence graph (no models)

For ordinary native project reads, opt into a separate lexical selection arm:

```sh
DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH=checked-links-v1
DOCATLAS_CONTEXT_COMPRESSION=off
DOCATLAS_EXPERIMENT_MINIMAL_CONTEXT=0
DOCATLAS_EXPERIMENT_PAIRED_QWEN=0
DOCATLAS_EXPERIMENT_JOINT_RELEVANCE=off
```

Set these in the MCP server environment, not the model's tool arguments.
The default is `off`; no new dependencies or downloads are required. This
prototype borrows the typed-links / provenance separation described by
[HASH](https://hash.dev/blog/embeddings-as-encodings) and its
[typed graph engine](https://hash.dev/blog/announcing-hgres), not HASH code or
services. Lexical signals propose seeds; checked source occurrences establish
explicit section-reference edges, never inferred semantic facts.

The graph operates over the already admitted current rows. It reuses the
existing source-aware Markdown/HTML link parser and source-occurrence
validation. Unique section anchors, visible link witness coordinates, matching
scope/version/project/authority/trust, and target row availability are required.
External, navigation, ambiguous, document-only and reference-definition links
are not expanded in this arm. No additional source reads, writes or fetches
occur. If no eligible cross-section edge exists, or the graph construction
bounds (512 rows, 512 sections, 1 million source characters) are exceeded, the
native lexical selector runs unchanged.

The experimental selector considers the complete checked pool before native
pruning. Positive lexical seeds compete with their original one-hop linked
groups (at most eight added rows), using lexical information mass and marginal
new query features per square root of the incremental byte cost. Every trial
fits the actual wire budget and reference limit. A rejected bundle can still
deliver its original seed rows as unverified partial evidence; final repricing
retracts a whole last batch when the batch lineage remains intact. No semantic
completeness claim is made. The public MCP tool catalog stays unchanged.
The policy is reported as `checked_evidence_graph_v1` when used, and the
continuation fingerprint binds the opt-in. The graph is not a persistent index
and cannot recover a target that acquisition/admission never produced.

A separate `checked-structure-v2` arm preserves the ordinary native pruning
gate for lexical seeds, ranks exact checked rows rather than whole sections,
and only expands explicit links originating at that seed. Direct neighboring
windows and parent/child or sibling section boundaries in the same checked
document may fill spare capacity after lexical selection; they are not semantic
claims and do not initiate another hop. The policy is
`checked_evidence_graph_v2`. Set `DOCATLAS_EXPERIMENT_JOINT_TERMS=char4` to
test dictionary-free character features separately in v2. The default v2
ranking remains word-based. The explicit `checked-links-v1` arm is retained
as the original experimental control.

For both arms, `DOCATLAS_EXPERIMENT_PAIRED_TRACE=/absolute/trace.jsonl`
records checked pools, typed edge witnesses, seed eligibility, fitting
decisions and the pre-host-finalizer packet. This is a private diagnostic
containing source data; never send it to the answering model. A graph fallback
is recorded explicitly. Model/compression conflicts fail before acquisition.

This is an experimental implementation, not evidence of improvement. Before
changing the default, compare identical project corpus/query/model inputs
against current lexical DocAtlas and pinned lexical Grounded. Measure checked
pool vs final witness coverage, answer coverage, exact-source fidelity, full
provider usage, latency and negative controls. First run the public integration
scenario `tests/test_checked_evidence_graph_integration.py`; keep historical
frozen questions and rubrics unchanged.

## Checked context portions

The native project documentation response includes `more_context` after joint
selection. `next_portion` and `continuation_token` allow the caller to request
another portion using the same question, lookups, target, version and scope.
The token binds the complete checked pool and selection settings, including
rows removed by pruning. Each later portion replays full earlier selections
and their source-binding/finalization steps, excludes actually delivered
evidence IDs, then selects from the remaining checked pool. The source checks
still run on every request. A changed request or snapshot returns
`stale_context_continuation`; start a new sequence at portion 1 and revalidate
earlier evidence before treating it as current.

`candidate_rows` counts the current checked pool before pruning, `pruned_rows`
records the filter's removals, and `omitted_rows` includes every checked row
not delivered in this portion. `more_context.remaining_rows` is a candidate
count, not a missing-fact count or answer-completeness claim. It can remain
positive when a no-progress page has `next_portion=null`. Exhaustion returns
no sources, never a repeated first page. Repeated text in different source
locations remains separately attributed.

There is no arbitrary fixed maximum number of portions. Replay is bounded by
the finite pool and stops when no rows are delivered. The agent continues only
for a specific unresolved fact, and stops when answered, no useful new evidence
arrives, no next portion is issued, or its host budget is reached. MiniLM
section compression, library responses and patch representation do not offer
this continuation contract.

The response ceiling remains 12,000. The host-only research variable
`DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS` changes the native selection,
model-view, standalone-text and reversible-layout ceilings together. The
older `DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS` can additionally lower the
selection budget. Accounting checks both actual bundled o200k tokens and
UTF-8 bytes divided by four; neither is a guarantee about another model's
tokenizer. This flag does not remove relevance, source-reference or acquisition
limits. The separate opt-in host `model_context_packing` API is outside this
experiment. Normal calls never download a model or enlarge the ceiling.

## Invariants

- a retrieval hit is not proof;
- source eligibility and visible evidence support are checked before coverage is reported;
- original-query credit cannot be borrowed from host lookups;
- selected text, hashes, identity, and source-local coordinates survive projection together;
- a missing fact stays missing even when a related source is retrieved;
- complete output bytes and tokens fit the delivery envelope without clipping selected passages;
- safety, source-read, candidate-work, and lifecycle bounds remain enforced.

## Verification

Public delivery tests verify source identity, scope, stale rejection, fidelity,
and independent query attribution. Quality evaluators compare final visible
witnesses with reviewed facts from the original questions; their expectations
are not generated from the production selection result.
