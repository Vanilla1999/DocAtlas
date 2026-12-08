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
