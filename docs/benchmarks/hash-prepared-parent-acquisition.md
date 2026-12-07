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
