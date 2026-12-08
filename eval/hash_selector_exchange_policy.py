"""Bounded local-search study, evaluated only on checked HASH v2 rows.

The lexical set utility is sum of per-row existing relevance plus weighted
query-feature union. No semantic scorer, gold, query-shape heuristic, source
text modification, or new acquisition. This is a declared extension of the
singleton greedy numerator to sets, not a proof of answer sufficiency.
"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import heapq
from itertools import combinations
import math

MAX_ROUNDS = 2
MAX_REMOVE_BATCHES = 2
MAX_EXACT_TRIALS = 12
EPSILON = 1e-10


def local_exchange(*, rows, groups, seed_groups, bundle, score, features,
                   locator_rows, weights, totals, queries, costs, selected,
                   batches, packet, fits, limit, max_source_references,
                   budget_limited, reference_limited, trace):
    """Replace one/two whole lexical batches by a complete new bundle or seed.

    Run before local structural-neighbor fill, so no standalone parent/sibling
    batch can be orphaned. Whole accepted explicit bundles are indivisible on
    removal. All feasible positive proposals are scored under the lexical set
    objective; at most 12 best proposals per round reach the real wire fitter.
    Deterministic two-round local search; no global-optimality claim.
    """
    if not selected or len(selected) > 64:
        return selected, batches
    by_id = {row["evidence_id"]: i for i, row in enumerate(rows)}
    units = [tuple(by_id[eid] for eid in batch) for batch in batches]
    if [i for batch in units for i in batch] != list(selected):
        raise ValueError("exchange requires intact accepted batches")
    per_row = [score((i,)) for i in range(len(rows))]
    ordered_features = sorted({feature for values in features for feature in values})
    bit = {feature: 1 << i for i, feature in enumerate(ordered_features)}
    query_order = tuple(queries)
    locator_bit = {key: 1 << (len(bit)+i) for i, key in enumerate(query_order)}
    mask = [
        sum(bit[f] for f in features[i]) + sum(locator_bit[q] for q in locator_rows[i])
        for i in range(len(rows))
    ]
    weighted = {
        key: tuple((bit[(key, term)], weights[term] / totals[key])
                   for q, term in ordered_features if q == key and totals[key])
        for key in query_order
    }

    def union(indices):
        value = 0
        for i in indices:
            value |= mask[i]
        return value

    @lru_cache(maxsize=16384)
    def mass(value):
        return sum(
            1. if value & locator_bit[q] else
            sum(weight for flag, weight in weighted[q] if value & flag)
            for q in query_order
        ) / len(query_order)

    text_bytes = [len(row["snippet"].encode("utf-8")) for row in rows]
    selected = list(selected)
    for round_no in range(MAX_ROUNDS):
        current = tuple(selected)
        current_set = set(current)
        current_mass = mass(union(current))
        if not math.isclose(current_mass, score(current), abs_tol=EPSILON):
            raise ValueError("exchange feature union differs from production lexical score")
        current_value = sum(per_row[i] for i in current) + current_mass
        proposals = []
        # At most MAX_EXACT_TRIALS exact packings, but enumerate all one/two
        # whole-batch removals against the original eligible root inventory.
        # Keep a compact per-root best delta for diagnosis, independent of gold.
        best_by_root = {}
        positive = enumerated = 0
        candidates = []
        for g in seed_groups:
            seed = tuple(groups[g])
            if set(seed) <= current_set:
                continue
            full = tuple(bundle(g, seed))
            candidates.append((g, full))
            if full != seed:
                candidates.append((g, seed))
        for count in range(1, min(MAX_REMOVE_BATCHES, len(units))+1):
            for removed in combinations(range(len(units)), count):
                remove_set = set(removed)
                kept_units = [batch for j, batch in enumerate(units) if j not in remove_set]
                kept = tuple(i for batch in kept_units for i in batch)
                kept_set = set(kept)
                kept_mask = union(kept)
                kept_value = sum(per_row[i] for i in kept)
                kept_bytes = sum(text_bytes[i] for i in kept)
                for root, full in candidates:
                    add = tuple(i for i in full if i not in kept_set)
                    if not add:
                        continue
                    enumerated += 1
                    if kept_bytes + sum(text_bytes[i] for i in add) > 4*limit:
                        continue
                    gain = (kept_value + sum(per_row[i] for i in add)
                            + mass(kept_mask | union(add)) - current_value)
                    proposal = (gain, -sum(costs[i] for i in (*kept, *add)),
                                -root, removed, add)
                    old = best_by_root.get(root)
                    if old is None or proposal > old:
                        best_by_root[root] = proposal
                    if gain <= EPSILON:
                        continue
                    positive += 1
                    # Keep extra candidates for duplicate-result elimination.
                    if len(proposals) < 4*MAX_EXACT_TRIALS:
                        heapq.heappush(proposals, proposal)
                    elif proposal > proposals[0]:
                        heapq.heapreplace(proposals, proposal)
        attempted = []
        seen_trials = set()
        chosen = None
        for gain, _, neg_root, removed, add in sorted(proposals, reverse=True):
            kept_units = [batch for j,batch in enumerate(units) if j not in set(removed)]
            trial = tuple(i for batch in kept_units for i in batch) + add
            if trial in seen_trials:
                continue
            seen_trials.add(trial)
            refs = {str(rows[i]["source_uri"]) for i in trial if rows[i].get("source_uri")}
            if max_source_references is not None and len(refs)>max_source_references:
                continue
            trial_packet,_ = packet(trial,budget=budget_limited,reference=reference_limited)
            ok = fits(trial_packet,limit)
            attempt={"root":-neg_root,"gain":gain,"removed_batches":list(removed),
                     "removed_rows":[i for j in removed for i in units[j]],
                     "added_rows":list(add),"fit":ok}
            attempted.append(attempt)
            if ok:
                chosen=attempt
                selected=list(trial)
                units=[*kept_units,add]
                break
            if len(attempted)>=MAX_EXACT_TRIALS:
                break
        trace.emit("graph_exchange_round",round=round_no+1,
                   objective_before=current_value,coverage_before=current_mass,
                   selected_before=list(current),enumerated=enumerated,
                   positive_proposals=positive,best_by_root={
                       str(root):{"gain":p[0],"removed_batches":list(p[3]),"added_rows":list(p[4])}
                       for root,p in best_by_root.items()},
                   attempted=attempted,chosen=chosen,selected_after=list(selected),
                   objective_after=sum(per_row[i] for i in selected)+mass(union(selected)))
        if chosen is None:
            break
    return selected,[tuple(rows[i]["evidence_id"] for i in batch) for batch in units]
