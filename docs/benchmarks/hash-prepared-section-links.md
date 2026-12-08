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
