"""Opt-in reciprocal-rank fusion over checked graph seeds.

Only the graph's canonical, source-verified own heading occurrence contributes
to the structural lane. An inferred display label, ancestor heading, or
unbound/cross-section occurrence cannot introduce a heading signal. Ranking
never adds rows, rewrites source text, or grants evidence/answer authority.
"""
from __future__ import annotations

from collections import Counter
import math
import os

from docmancer.retrieval.lexical_terms import character_ngrams

ENV = "DOCATLAS_EXPERIMENT_GRAPH_SCORING"
RECIPE = "rrf-heading-v1"
RRF_K = 60


def mode() -> str:
    value = os.environ.get(ENV, "off")
    if value not in {"off", RECIPE}:
        raise ValueError(f"{ENV} must be off or {RECIPE}")
    return value


def enabled() -> bool:
    return mode() == RECIPE


def _average_ranks(values):
    order = sorted(values, key=lambda i: (-values[i], i))
    ranks = {}
    j = 0
    while j < len(order):
        k = j + 1
        while k < len(order) and values[order[k]] == values[order[j]]:
            k += 1
        rank = (j + 1 + k) / 2
        ranks.update((i, rank) for i in order[j:k])
        j = k
    return ranks


def heading_scores(row_count, owners, query_features):
    """IDF counts distinct checked author-section occurrences, not windows."""
    sections = {}
    for identity, start, title in owners.values():
        key = identity, start
        if key not in sections:
            sections[key] = frozenset(character_ngrams(title))
    frequency = Counter(term for terms in sections.values() for term in terms)
    weights = {term: math.log1p((len(sections)-frequency[term]+.5)/(frequency[term]+.5))
               for terms in query_features.values() for term in terms}
    totals = {q: sum(weights[t] for t in sorted(terms)) for q, terms in query_features.items()}
    scores = {
        key: sum(sum(weights[t] for t in sorted(terms & features))/totals[q]
                 if totals[q] else 0. for q, features in query_features.items())/len(query_features)
        for key, terms in sections.items()
    }
    result = [0.] * row_count
    for i, (identity, start, _) in owners.items():
        result[i] = scores[identity, start]
    return result


def choose_rrf(pending, priority, headings, groups, trace, *, selected_before, first):
    """Fuse the existing dynamic body priority with the canonical heading lane."""
    if any(len(groups[g]) != 1 for g in pending):
        raise ValueError("heading RRF requires checked-structure-v2 singleton seeds")
    body = {g: priority(g) for g in pending}
    br = _average_ranks({g: v[0] for g, v in body.items()})
    hr = _average_ranks({g: headings[groups[g][0]] for g in pending})
    fused = {g: 1/(RRF_K+br[g]) + 1/(RRF_K+hr[g]) for g in pending}
    choice = max(pending, key=lambda g: (fused[g], body[g]))
    if trace.path:
        if first:
            trace.emit("rrf_initial_ranking", k=RRF_K,
                       ranks=[{"group": g, "body_rank": br[g], "heading_rank": hr[g],
                               "body_priority": body[g][0], "heading_score": headings[groups[g][0]],
                               "fused_score": fused[g]}
                              for g in sorted(pending, key=lambda g: (fused[g], body[g]), reverse=True)])
        trace.emit("rrf_choice", group=choice, selected_before=selected_before,
                   pending=len(pending), body_rank=br[choice], heading_rank=hr[choice], fused=fused[choice])
    return choice
