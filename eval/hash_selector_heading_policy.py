"""Body + own-heading reciprocal rank fusion on existing eligible graph seeds.

Research-only. Heading frequency is computed over unique bound source
sections (rather than every window inheriting the same heading). Heading
scores only reorder already eligible singleton seeds, never add evidence,
establish semantic entailment, or authorize a source.
"""
from __future__ import annotations

from collections import Counter
import math
from docmancer.retrieval.lexical_terms import character_ngrams
from docmancer.docs.application.model_context_view import canonical

RRF_K = 60


def average_ranks(values):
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


def heading_scores(rows, query_features):
    sections = {}
    keys = []
    for row in rows:
        section = row.get("section") or ""
        key = canonical({name: row.get(name) for name in (
            "project_identity", "path_or_url", "scope", "version_binding",
            "authority", "instruction_trust", "section",
        )})
        keys.append(key)
        if key not in sections:
            sections[key] = frozenset(character_ngrams(section.rsplit(" > ", 1)[-1])) if section else frozenset()
    frequency = Counter(term for terms in sections.values() for term in terms)
    weights = {term: math.log1p((len(sections)-frequency[term]+.5)/(frequency[term]+.5))
               for terms in query_features.values() for term in terms}
    totals = {q: sum(weights[t] for t in sorted(terms)) for q, terms in query_features.items()}
    scores = {
        key: sum(sum(weights[t] for t in sorted(terms & features))/totals[q]
                 if totals[q] else 0. for q,features in query_features.items())/len(query_features)
        for key,terms in sections.items()
    }
    return [scores[key] for key in keys]


def choose_rrf(pending, priority, headings, groups, trace, *, selected_before, first):
    # Recompute ranks over remaining seeds each greedy step: preserve
    # the existing cost and marginal query-coverage terms in the body lane.
    # Average exact ties; no arbitrary source order inside a tied rank.
    if any(len(groups[g]) != 1 for g in pending):
        raise ValueError("heading RRF study requires v2 singleton roots")
    body = {g: priority(g) for g in pending}
    br = average_ranks({g: v[0] for g,v in body.items()})
    hr = average_ranks({g: headings[groups[g][0]] for g in pending})
    fused = {g: 1/(RRF_K+br[g]) + 1/(RRF_K+hr[g]) for g in pending}
    choice = max(pending,key=lambda g: (fused[g], body[g]))
    if first:
        trace.emit("rrf_initial_ranking", k=RRF_K,
                   ranks=[{"group": g, "body_rank": br[g], "heading_rank": hr[g],
                           "body_priority": body[g][0], "heading_score": headings[groups[g][0]],
                           "fused_score": fused[g]}
                          for g in sorted(pending,key=lambda g:(fused[g],body[g]),reverse=True)])
    trace.emit("rrf_choice",group=choice,selected_before=selected_before,
               pending=len(pending),body_rank=br[choice],heading_rank=hr[choice],fused=fused[choice])
    return choice
