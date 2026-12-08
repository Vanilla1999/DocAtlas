# Reviewed HASH RRF heading selector

Base: #264 at e7e3714a5992d627efacbe42a1543741aa4588a8. The earlier
[research RRF result](https://github.com/Vanilla1999/DocAtlas/blob/a09ff14169662c5d417a4c89624883d04605fe23/docs/benchmarks/hash-selector-heading-rrf.md)
recovered E01's six names without a strict witness regression, but used a
runtime-patched selector and display section labels. It does not qualify the
reviewed product version automatically.

## Review and disposition

* Replace runtime code rewriting with an explicit default-off product mode:
  DOCATLAS_EXPERIMENT_GRAPH_SCORING=rrf-heading-v1. Require checked-structure-v2
  and char4; incompatible configurations fail before acquisition. No changes
  to FTS5, BM25, acquisition graph, seed eligibility, Otsu, budget, or source
  validation. Native fallback when graph edges cannot be built remains explicit.
* The display field section is a lossy serialization of heading paths:
  literal " > " may occur in titles, duplicate headings may share the same
  string, and Introduction/Document may be synthetic. Use the already parsed
  canonical source-verified author section owner, distinct by bound document
  identity and character start. No additional read or parse. Unbound rows and
  level-zero synthetic sections get no heading signal.
* Preserve RRF K=60, exact tied average ranks, dynamic body priority and
  remaining-seed reranking. Body lane retains old novelty/cost behavior.
  RRF does not establish semantic relevance or completeness.
* Distinct public selection policy, recognized by the unchanged finalizer,
  and continuation binding. No default-token change when flag off. Original
  budget guards and reference limits stay in force. No pricing/cache/exchange
  intervention and no research runtime monkeypatch for the product comparison.

## Qualification plan

Installed public CLI: 44 frozen + four constructed link cases, corrected
SKILL language protocol, plus separate original H20 external-doc questions
and frozen coordinates (20 cases, eight projects). H20 uses exact source
bytes from its pinned corpus_ref and source manifest, the original question
and required-fact descriptions; its strict witness score checks the original
complete line span, not a generated answer. The H20 corpus has not been used
to tune RRF, but is a previously seen repository benchmark, not a new
independent blinded study. No model or generator calls. Same prepared store
per paired project. Compare exact ordered checked/pruned/eligible row and
snapshot hashes, edge digests, public source text/provenance, strict witness
sets, and E01's existing supplementary literal enumeration diagnostic.
New integration coverage uses public MCP for continuation, incompatible
settings, scope, exact repeated/literal-heading ownership and stale sources.
Preserve raw receipts and compressed traces. Do not merge or switch defaults
if qualification fails. Strict gold remains unchanged.

## First qualification attempt

[CI 48045601937](https://github.com/Vanilla1999/DocAtlas/actions/runs/48045601937):
module size PASS; all ten public integration scenarios PASS (5.95s).
Comparison stopped before preparation or context calls: the historical H20
corpus commit is no longer reachable in the checked-out Git history, although
its tree remains accessible through the GitHub API. Independently compared the
historical tree to the current tree: all 14 source blob IDs and the source
manifest blob ID match exactly. Freeze those original Git object IDs in
`eval/hash_rrf_h20_blob_pins.json`; verify local Git blob SHA-1, manifest SHA256
and byte count in the offline benchmark instead of requiring a detached commit
in the checkout. No change to source bytes, questions, gold, or product code.
