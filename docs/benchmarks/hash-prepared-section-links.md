# Prepared cross-document section links

Follow-up to #263, base c3802b33be6a2fd9af715bd7156754b504ba1ebe.

Opt-in only: checked-structure-v2 + char4, acquisition mode parents-links-v1.
The existing prepared heading acquisition remains; explicit relative Markdown
or HTML section links (including unique reference-style definitions) in an
original lexical seed can add target windows from the same authorized
generation and binding. Exact catalog-relative target path and unique
anchor are required. No external fetch, new filesystem access, cross-scope
access, synthetic text, model, changed default or database schema. Links share
the existing 32-window structural reserve inside Top-256, after parents.
Only one hop; no whole-document link expansion or inferred semantic relations.
Existing source verification applies to both endpoints, and the checked
selector re-resolves the link independently before bundling. Reference
definitions may be used for routing without the entire definition being
delivered; this is not semantic entailment or a completeness claim.

Compare parents-v1 and parents-links-v1 on the unchanged frozen 44 questions,
separately report four explicitly constructed cross-document diagnostic
questions (not an independent blind benchmark), and record lexical top,
acquired, checked, pruned, eligible, selected where observed and public
witnesses. Unobserved phase is not filled with zero. No gold enters runtime
retrieval. Full compressed traces and original replies are retained.

The additional cases distinguish a direct link, reference-style syntax,
exact relative path when another basename exists, and a two-hop chain that
the deliberately single-hop graph cannot fully recover. Integration checks
cover exact provenance, scoped module exclusion, navigation/code/ambiguous
targets, focused path, stale source, read-only state and delivery caps.

## Measured result: 96 public MCP calls

[CI 48008229149](https://github.com/Vanilla1999/DocAtlas/actions/runs/48008229149),
product commit `28f550ce89faddc3a994da72a6c87c22aa21bb5d`: PASS, eight integration
checks and module size, 48 questions in each arm. No runtime errors or
changed frozen gold. Generator calls zero. Same runner and instrumentation.

| Metric (44 original cases) | Parents | Parents + links |
| --- | ---: | ---: |
| Native top strict positions /51 | 42 | 42 |
| Acquired /51 | 43 | 43 |
| Checked /51 | 43 | 43 |
| After pruning /51 | 43 | 43 |
| Eligible /51 | 43 | 43 |
| Final selected /51 | 40 | 40 |
| Wire /51 | 40 | 40 |
| Complete supported cases /35 | 31 | 31 |
| Median tokens | 2351 | 2349 |
| Total tokens | 92036 | 92083 |
| Median seconds | 1.992 | 2.019 |

Native and acquired inventories observed on all 44; checked and later phases
observed for 42 (M1 and M4 have empty acquisition; no inner trace).
No strict regression on frozen corpus. No increase in frozen coverage.
Constructed cross-document cases: 4/9 -> 8/9 positions and 0/4 -> 3/4 complete.
XL01 inline, XL02 reference-style and XL03 exact relative path all recovered
2/2; XL04 recovers 2/3 (second hop absent from acquisition by design).
No additional losses after expansion on the four constructed cases.

## Remaining loss boundaries

M1: actual native_top=0 and acquired=0 for both modes, rather than inference
from a missing checked trace. A graph cannot start. M2 remains recovered.
E01: full witness exists in the 256 native/acquired/checked rows, survives
149 post-prune and 176 eligible rows, but absent from 18 selected rows and
public reply. P03/E04 strict blocks likewise disappear at selection; check
essential literal content separately, as their historical strict scores
were known to overstate missing answer facts. No additional loss between
selected and public witness scores. Multi-hop XL04 is a separate, deliberately
constructed acquisition limit, not a regression in the old benchmark.

Full raw evidence: artifact 16144067592, 329542722 bytes, SHA256
d2fa8c530a6ea811aa1748963271db8b4294e5e946a253cf22dc1fb4451a4c90.
The follow-up offline audit uses these same saved responses and traces rather
than additional comparative product calls. No general generated-answer or
held-out quality claim; keep Draft.

## Verified remaining-loss audit

[CI 48009174886](https://github.com/Vanilla1999/DocAtlas/actions/runs/48009174886):
PASS. Verified all 96 exact saved public replies, source spans, frozen
scores and token counts with unchanged product source. Zero new product
calls. Supplementary literal witness audit, not a change to the oracle:

* P03: both modes deliver the complete POETRY_ naming rule (uppercase,
  dots and dashes replaced by underscores). The longer frozen witness
  includes extra example material.
* E04: both modes deliver exact default ignore paths and JavaScript glob
  patterns from the allowed configuration-files.md alternative. Literal
  checking preserves asterisks; the strict expected source is ignore.md.
* E01: both modes deliver only eslint.config.js among the six supported
  names. The complete enumeration was native lexical rank 68 (one-based),
  acquired rank 68, checked index 67, configuration-files.md lines 19–29.
  It survived pruning and eligibility. In each mode the graph selector
  tried its explicit bundle (indices 67, 35, 100), the seed alone, and the
  same single row again after selecting 18 other rows. All three returned
  wire_budget. Final actual text: 2362 tokens (parents), 2371 (links).
  The remaining downstream loss is selection plus packet cost, not lookup,
  qualification, Otsu or MCP serialization after the final selection.
  Prior #262 audit established a premature pre-assembly cost rejection
  on E01; no new cost-order ablation was executed in this PR.

Diagnostic essential coverage (frozen, same three reviewed cases) is 42/51
positions, 33/35 supported cases in both modes. Keep the official strict
40/51 and 31/35 separate: this is a post-run literal audit.

The largest remaining acquisition loss is zero-seed multilingual M1
(eight witness positions belonging to one question); one-hop XL04 supplies
a separate deliberate graph-depth limit. Do not equate eight positions
with eight independent failures. After acquisition, E01 is the verified
next actionable loss. Recommended next controlled experiment: same checked
pool, compare final representation cost and answer-bearing evidence
priorities independently. Do not increase the 3000-token cap or tune on
E01 alone. Follow with unseen list/default/condition questions, and measure
regressions on the old corpus. No merge or default change.

## Methodological correction: SKILL language preflight

The previous comparison deliberately exercised literal public MCP requests but
did not emulate the SKILL's language step. Its eight missing M1 witness
positions therefore characterize a raw untranslated search, not a correctly
orchestrated host search. M4 is also Russian, with no supported witness.

The corrected mode (`--language-preflight`) keeps all question, source and
gold bytes unchanged. Temporary fixture catalogs explicitly declare their
known English language. Meridian's declarations and six source hashes are
checked against the historical Step14 A receipts. Each bound project/arm
performs real `docs_status(action="project", include_language=true)` before
retrieval, requiring declared English, exact current catalog SHA256 and all
source declarations. Original questions are unchanged. Only the two Russian
questions receive the exact first historical `search_question`; no speculative
lookups or generated answers. Status requests and wall time are accounted for
separately. The coordinate trace auditor maps both original and translated
acquisition lanes to their case; its native/acquired counts are unions over
the observed lanes, not a single Top-256 pool.

Corrected comparison is separate from the historical raw request diagnostic;
four additional deliberate untranslated controls on the same six declared
documents (two modes, two Russian questions) are not included in the corrected
44-case or four constructed-case totals. No product retrieval code is changed.

## Corrected measured comparison (language protocol)

[CI 48017190757](https://github.com/Vanilla1999/DocAtlas/actions/runs/48017190757):
PASS, commit `c29a9c5bf4c98bd9edad99d90ad8843798b4b751`, unchanged product
source. 96 corrected context calls (44 frozen and four constructed per arm),
four untranslated controls and 22 docs_status calls. No generator calls or
MCP errors. All original 44 phase inventories observed in both corrected arms.

| Frozen metric | Parents | Parents + links |
|---|---:|---:|
| Native lexical union positions /51 | 50 | 50 |
| Acquired /51 | 51 | 51 |
| Checked /51 | 51 | 51 |
| Post-prune /51 | 51 | 51 |
| Eligible /51 | 51 | 51 |
| Selected /51 | 48 | 48 |
| Final strict positions /51 | 48 | 48 |
| Strict complete supported cases /35 | 32 | 32 |
| Median context tokens | 2341 | 2353 |
| Total context tokens | 95194 | 95418 |
| Median context seconds | 1.706 | 1.736 |
| Empty negative retrievals /9 | 0 | 0 |

M1: both corrected arms deliver 8/8 (21 rows, 1745/1752 tokens).
Untranslated controls still have zero lexical/acquired rows and 0/8.
This demonstrates a benchmark-protocol omission, not a requirement to
change FTS5, tokenizer, BM25, or multilingual retrieval in the product.
M4: corrected retrieval returns 20/21 rows (1681/1758 tokens) for a
question with no documented witness. Its raw controls are empty.
Nonempty negative retrieval is not evidence of generated hallucination;
the benchmark has no generator. It does expose context cost and a
potential separate answerability/precision investigation.

M2 stays recovered by structural expansion. Constructed link cases stay
4/9 versus 8/9, with XL04 second-hop still absent. The strict frozen
selection-stage misses remain P03, E01 and E04. No new acquisition loss
after graph expansion on the original 44. Remaining selection and
packing losses should be audited on the corrected saved responses, not
inferred from previous runs. Status-call p50 0.044 s on the 20 corrected
calls; timing excludes answer generation and historical translation cost.

Full evidence: artifact 16148286274, 330568109 bytes, SHA256
999c50d3c7034859b3846c3f3b0d57efbafa6c05bcbef2c987e745f70897f556.
A parallel historical raw comparison (48017190600) was also triggered by
the changed shared benchmark script; it is not part of corrected totals.

## Verified corrected-language loss audit

[CI 48020869601](https://github.com/Vanilla1999/DocAtlas/actions/runs/48020869601):
PASS. Offline replay verified 96 corrected context replies, four untranslated
controls and 22 language status replies. Recomputed source spans, token counts,
frozen scores and all recorded phase scores; compared request translations and
language status to the historical first request and prepared catalog digest.
No new product or generator calls. Product unchanged since 28f550c.

Both corrected arms deliver all 51 frozen positions to the eligible pool,
48 to the final packet. P03 and E04 again contain the question-essential
literal evidence, with original strict gold unchanged. Supplementary post-run
diagnostic: 50/51 positions and 34/35 supported cases in both arms. These
are known-corpus witness checks, not generated-answer or blind accuracy.

E01: full enumeration in configuration-files.md lines 19–29, native/acquired
rank 68 (one-based), checked index 67. After 18 selected rows, the explicit
bundle (67,35,100), seed 67 and repeated single row 67 are rejected with
wire_budget in both arms. Final actual text: 2353 tokens in each arm.
Only eslint.config.js among six names is present. This reproduces the next
downstream loss after complete acquisition. No new pricing ablation yet.

M1: native lexical union already 8/8, all 21 rows delivered; no new
multilingual algorithm required by this test. Raw untranslated controls remain
0/8. M4 has no expected positions and returns nonempty packets after translation.
All nine unsupported frozen cases have nonempty retrieval in both corrected
arms; total context cost across them is 20760 / 20824 tokens. Not evidence of
hallucination or incorrect abstention, since no answer generator was called.

Next isolate final-representation cost and ranking/selection on the same
verified pool, with the original 3000-token/12000-byte cap, not by modifying
BM25 or Otsu. Evaluate additional unseen list/default/condition questions
separately before claiming broader improvement. Do not mix the deliberately
constructed XL04 multi-hop limit into the original 51-position denominator.
