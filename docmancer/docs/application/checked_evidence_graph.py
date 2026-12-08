"""Experimental, model-free typed graph over already checked project evidence.

HASH's separation of candidate generation, typed links and source provenance
inspires this selector. No HASH service, embeddings, model, or source fetch is
needed. Edges propose a bundle, not a proof of semantic entailment.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from html import unescape
import json
import math
import os
import posixpath
import re
from urllib.parse import unquote, urlsplit

from docmancer.core.structured_chunking import parse_markdown_parents
from docmancer.retrieval.lexical_terms import character_ngrams, lexical_terms, query_terms

from .bounded_context_links import _SourceLinks, _body_start
from . import checked_heading_rrf as heading_rrf
from .joint_context_lineage import _occurrence
from .minimal_context_structure import _Document, StructuralContextError

ENV = "DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH"
POLICY = "checked_evidence_graph_v1"
STRUCTURAL_POLICY = "checked_evidence_graph_v2"
RRF_POLICY = "checked_evidence_graph_v2_rrf_heading"
POLICIES = frozenset({POLICY, STRUCTURAL_POLICY, RRF_POLICY})
MAX_ROWS = 512
MAX_DOCUMENT_CHARS = 1_000_000
MAX_SECTIONS = 512
MAX_LINKED_ROWS = 8


def mode() -> str:
    value = os.environ.get(ENV, "off")
    if value not in {"off", "checked-links-v1", "checked-structure-v2"}:
        raise ValueError(f"{ENV} must be off, checked-links-v1 or checked-structure-v2")
    return value


def enabled() -> bool:
    return mode() != "off"


def policy() -> str:
    if mode() == "checked-structure-v2":
        return RRF_POLICY if heading_rrf.enabled() else STRUCTURAL_POLICY
    return POLICY


def validate_model_free() -> None:
    """Reject alternate model routes before acquisition or asset validation."""
    if heading_rrf.enabled():
        from .experimental_qwen_profile import joint_experiment
        if mode() != "checked-structure-v2" or joint_experiment("DOCATLAS_EXPERIMENT_JOINT_TERMS") != "char4":
            raise ValueError("heading_rrf_requires_checked_structure_v2_and_char4")
    if not enabled():
        return
    from .section_compression import enabled as compression_enabled
    if (os.environ.get("DOCATLAS_EXPERIMENT_PAIRED_QWEN", "0") != "0"
            or os.environ.get("DOCATLAS_EXPERIMENT_QWEN_STUDY", "0") != "0"
            or os.environ.get("DOCATLAS_EXPERIMENT_MINIMAL_CONTEXT", "0") != "0"
            or os.environ.get("DOCATLAS_EXPERIMENT_JOINT_RELEVANCE", "off") != "off"
            or os.environ.get("DOCATLAS_EXPERIMENT_ACQUISITION_E5", "off") not in {"off", "0"}
            or os.environ.get("DOCATLAS_EXPERIMENT_SELECTOR")
            or compression_enabled()):
        raise ValueError("checked_evidence_graph_requires_lexical_selection")


@dataclass(frozen=True)
class EvidenceEdge:
    origin: int
    target: int
    kind: str
    witness_start: int
    witness_end: int


def _binding(source: dict, row: dict) -> str:
    """A cross-document edge must not cross a checked authorization boundary."""
    reference = source["_reference_evidence"]["source"]
    # Catalog-entry and document hashes are deliberately NOT equality keys
    # across different documents. Each endpoint retains its own verified
    # entry/hash through _occurrence and the existing final source checks.
    return json.dumps({
        "scope_key": reference["scope"],
        "source": {key: source.get(key) for key in (
            "project_identity", "generation_id",
            "resolved_version", "doc_scope", "module_path",
        )},
        "public": {key: row.get(key) for key in (
            "project_identity", "scope", "version_binding", "authority",
            "instruction_trust",
        )},
    }, sort_keys=True)


def _destination(path: str, link):
    if link.kind != "url" or link.reason or link.navigation:
        return None
    try:
        uri = unescape(link.target)
        if link.syntax == "markdown":
            uri = re.sub(r"\\([^\w\s])", r"\1", uri)
        target = urlsplit(uri)
        relative = unquote(target.path)
        if (target.scheme or target.netloc or target.query or not target.fragment
                or "\\" in relative or relative.startswith("/")
                or (relative and not relative.lower().endswith((".md", ".markdown")))):
            return None
        return (posixpath.normpath(posixpath.join(posixpath.dirname(path), relative))
                if relative else path, unquote(target.fragment))
    except ValueError:
        return None


def build_checked_edges(rows: list[dict], snapshot: dict, *, structural=False,
                        heading_owners: dict | None = None) -> tuple[EvidenceEdge, ...]:
    """Only original, unambiguous row occurrences can participate in edges.

    Documents not represented in the checked pool are never opened. A link
    must appear in the visible origin row, and its target must be an admitted
    row inside a unique, explicitly addressed section of the same binding.
    The parser masks code, comments, inline literals and navigation links.
    """
    if len(rows) > MAX_ROWS:
        return ()
    documents = {}
    occurrences = defaultdict(list)
    paths = defaultdict(set)
    bindings = {}
    chars = sections = 0
    for i, row in enumerate(rows):
        occurrence = _occurrence(row, snapshot)
        if occurrence is None:
            continue
        identity, start, end = occurrence
        source = snapshot[row["evidence_id"]]["source"]
        ref = source["_reference_evidence"]
        if identity not in documents:
            raw = ref["raw_document"]
            chars += len(raw)
            if chars > MAX_DOCUMENT_CHARS:
                return ()
            parents = parse_markdown_parents(raw, ref["source"]["document_id"])
            sections += len(parents)
            if sections > MAX_SECTIONS:
                return ()
            doc = _Document(identity, ref["source"]["canonical_path"], raw, [], parents)
            documents[identity] = doc
            bindings[identity] = _binding(source, row)
            paths[doc.path].add(identity)
        occurrences[identity].append((i, start, end))

    try:
        parsed = {identity: _SourceLinks(doc) for identity, doc in documents.items()}
    except StructuralContextError:
        return ()
    # Bind only complete occurrences contained in one parsed section. A
    # cross-section crop has no unambiguous owner and remains a lexical row.
    owners = defaultdict(list)
    for identity, spans in occurrences.items():
        doc = documents[identity]
        for i, start, end in spans:
            for section, parent in enumerate(doc.parents):
                if parent.char_start <= start < end <= parent.char_end:
                    owners[identity, section].append((i, start, end))
                    if heading_owners is not None and parent.level and parent.title:
                        # Reuse the canonical owner already verified by this graph.
                        # Distinct repeated headings keep their source coordinates.
                        heading_owners[i] = (identity, parent.char_start, parent.title)
                    break

    from docmancer.retrieval.prepared_parent_graph import links_enabled
    from docmancer.retrieval.prepared_section_links import resolved_destination
    prepared_links = structural and links_enabled()
    edges = set()
    for (identity, section), spans in owners.items():
        doc = documents[identity]
        for link in parsed[identity].by_section.get(section, ()):
            destination = (resolved_destination(parsed[identity], link) if prepared_links
                           else _destination(doc.path, link))
            if destination is None:
                continue
            path, anchor = destination
            identities = paths.get(path, set())
            if len(identities) != 1:
                continue
            other = next(iter(identities))
            if bindings[identity] != bindings[other]:
                continue
            target_parser = parsed[other]
            targets = target_parser.anchors.get(anchor, set())
            if len(targets) != 1 or anchor in target_parser.rejected_anchors:
                continue
            target = next(iter(targets))
            body_start = _body_start(documents[other], target)
            target_rows = [j for j, _, end in owners.get((other, target), ()) if end > body_start]
            if not target_rows or len(target_rows) > MAX_LINKED_ROWS:
                continue
            for i, start, end in spans:
                if start <= link.start < link.end <= end:
                    for j in target_rows:
                        if i != j:
                            edges.add(EvidenceEdge(i, j, "section_reference",
                                                   link.start, link.end))
    if structural:
        edges.update(_structural_edges(documents, owners))
        from docmancer.retrieval.prepared_parent_graph import enabled as parent_graph_enabled
        if parent_graph_enabled():
            edges.update(_prepared_heading_edges(documents, owners))
    return tuple(sorted(edges, key=lambda e: (e.origin, e.target, e.kind, e.witness_start, e.witness_end)))


def _structural_edges(documents, owners):
    """Only original checked boundary windows in a canonical heading stack.

    These edges propose local context, not semantic entailment. No edge
    skips a missing section, crosses a binding, or reopens a source.
    """
    for identity, doc in documents.items():
        for section, parent in enumerate(doc.parents):
            own = sorted(owners.get((identity, section), ()), key=lambda row: (row[1], row[2], row[0]))
            for a, b in zip(own, own[1:]):
                i, start, end = a
                k, next_start, next_end = b
                if end <= next_start and not doc.raw[end:next_start].strip():
                    yield EvidenceEdge(i, k, "adjacent_window", end, next_start)
                    yield EvidenceEdge(k, i, "adjacent_window", end, next_start)
            if section + 1 >= len(doc.parents) or not own or not parent.level:
                continue
            following = doc.parents[section + 1]
            next_rows = owners.get((identity, section + 1), ())
            if not next_rows or not following.level:
                continue
            a = tuple(zip(parent.heading_levels, parent.heading_path))
            b = tuple(zip(following.heading_levels, following.heading_path))
            if len(b) == len(a) + 1 and b[:-1] == a:
                kind = "child_section"
            elif len(a) > 1 and len(b) == len(a) and a[:-1] == b[:-1]:
                kind = "sibling_section"
            else:
                continue
            i, start, end = max(own, key=lambda row: (row[2], -row[1], -row[0]))
            k, next_start, next_end = min(next_rows, key=lambda row: (row[1], -row[2], row[0]))
            first_body = _body_start(doc, section)
            next_body = _body_start(doc, section + 1)
            if (end <= first_body or next_end <= next_body
                    or doc.raw[end:parent.char_end].strip()
                    or doc.raw[next_body:max(next_body, next_start)].strip()):
                continue
            yield EvidenceEdge(i, k, kind, following.char_start, next_body)
            yield EvidenceEdge(k, i, "parent_section" if kind == "child_section" else kind,
                               following.char_start, next_body)


def _prepared_heading_edges(documents, owners):
    """Recheck the immediate author-heading relation on the live source.

    Intervening sibling sections need not be retrieved. Both endpoints must
    already be checked occurrences in exactly the same canonical document.
    Only parent context is proposed, never semantic entailment.
    """
    for identity, doc in documents.items():
        stack = []
        for index, child in enumerate(doc.parents):
            if not child.level:
                continue
            while stack and doc.parents[stack[-1]].level >= child.level:
                stack.pop()
            if stack:
                parent_index = stack[-1]
                parent = doc.parents[parent_index]
                if (parent.heading_path == child.heading_path[:-1]
                        and parent.heading_levels == child.heading_levels[:-1]):
                    body_start = _body_start(doc, index)
                    parent_start = _body_start(doc, parent_index)
                    targets = sorted(owners.get((identity, parent_index), ()),
                                     key=lambda row: (row[1], row[2], row[0]))
                    targets = [row for row in targets if row[2] > parent_start][:MAX_LINKED_ROWS]
                    for origin, _, end in owners.get((identity, index), ()):
                        if end > body_start:
                            for target, _, _ in targets:
                                yield EvidenceEdge(origin, target, "parent_section",
                                                   child.char_start, body_start)
            stack.append(index)


def select_graph_portion(payload, snapshot, retrieval, *, cap, limit, queries, max_source_references):
    """Prefer one-hop lexical bundles, fitting the real source-attributed wire.

    Returns None if no checked edge exists; the ordinary lexical route then
    runs unchanged. A whole seed section is preferred, but if the bundle is
    too large its seed, then the original whole rows, remain eligible as
    explicitly unverified partial context. No selected row is rewritten.
    """
    # Local import keeps the existing selection/finalization boundary intact.
    from .joint_context_selection import (
        _bound_locator_queries, _delivery_fits, _groups, _selected_packet,
        _whole_pool_fits, finalize_joint_context_delivery,
    )
    from .experimental_pool_pruning import prune_checked_pool
    from .experimental_qwen_checked_pool import PoolTrace
    from .experimental_qwen_profile import JOINT_POOL_PRUNE_DEFAULT, joint_experiment

    rows = payload.get("sources") or []
    structural = mode() == "checked-structure-v2"
    trace = PoolTrace(retrieval, cap, limit, max_source_references,
                      (payload.get("more_context") or {}).get("portion", 1))
    if trace.path:
        trace.base.update(arm=policy(), scope="checked evidence graph, no model",
                          equality_claim="compare raw_checked only; seed eligibility intentionally differs")
    trace.manifest("raw_checked", rows, snapshot, graph_mode=mode())
    use_rrf = structural and heading_rrf.enabled()
    heading_owners = {} if use_rrf else None
    edges = build_checked_edges(rows, snapshot, structural=structural, heading_owners=heading_owners)
    trace.emit("graph_edges", count=len(edges), edges=[{
        "origin": edge.origin, "target": edge.target, "kind": edge.kind,
        "witness_start": edge.witness_start, "witness_end": edge.witness_end,
    } for edge in edges])
    if not edges:
        trace.emit("graph_fallback", reason="no_checked_edges_or_construction_bound")
        return None
    groups = [(i,) for i in range(len(rows))] if structural else _groups(rows, snapshot)
    by_row = {i: group for group, indices in enumerate(groups) for i in indices}
    linked, local = defaultdict(set), defaultdict(set)
    for edge in edges:
        if by_row[edge.origin] != by_row[edge.target]:
            target = local if structural and edge.kind != "section_reference" else linked
            target[by_row[edge.origin]].add(by_row[edge.target])
    if not linked and not local:
        trace.emit("graph_fallback", reason="no_cross_unit_edges")
        return None

    # v2 applies ordinary native filtering to seeds, not checked targets.
    seed_rows, prune_receipt = rows, None
    if structural and not _whole_pool_fits(payload, snapshot, retrieval, rows, limit,
                                           len(queries), max_source_references):
        pruned, prune_receipt = prune_checked_pool(payload, snapshot, queries,
                                                  default_mode=JOINT_POOL_PRUNE_DEFAULT)
        seed_rows = pruned.get("sources") or []
    allowed_ids = {row["evidence_id"] for row in seed_rows}
    trace.manifest("post_prune", seed_rows, snapshot, pruning_receipt=prune_receipt)
    use_char4 = structural and joint_experiment("DOCATLAS_EXPERIMENT_JOINT_TERMS") == "char4"
    tokenize = character_ngrams if use_char4 else lexical_terms
    query_tokenize = character_ngrams if use_char4 else query_terms
    terms = [frozenset(tokenize(row["snippet"])) for row in rows]
    frequency = Counter(term for values in terms for term in values)
    query_features = {key: frozenset(query_tokenize(query["text"])) for key, query in queries.items()}
    weights = {term: math.log1p((len(rows) - frequency[term] + .5) / (frequency[term] + .5))
               for values in query_features.values() for term in values}
    totals = {key: sum(weights[t] for t in sorted(values))
              for key, values in query_features.items()}
    locator_rows = [_bound_locator_queries(row, snapshot, queries) for row in rows]
    features = [
        frozenset((key, term) for key, values in query_features.items()
                  for term in values.intersection(terms[i]))
        for i in range(len(rows))
    ]
    costs = [max(1, len(json.dumps(row, ensure_ascii=False).encode("utf-8"))) for row in rows]

    # All candidates derive from the same live checked pool. Lexical signals
    # route seeds, not neighbors: the explicit link is the only expansion
    # signal. Added neighbors never initiate recursive expansion.
    def score(indices, covered=frozenset()):
        found = set().union(*(features[i] for i in indices))
        locators = set().union(*(locator_rows[i] for i in indices))
        mass = Counter()
        for key, term in sorted(found - covered):
            mass[key] += weights[term]
        return sum(max(mass[key] / totals[key] if totals[key] else 0.0,
                       1.0 if key in locators else 0.0)
                   for key in queries) / len(queries)

    def bundle(group, seed):
        neighbor = sorted({i for g in linked[group] for i in groups[g]})
        if len(neighbor) > MAX_LINKED_ROWS:
            return seed
        return tuple(dict.fromkeys((*seed, *neighbor)))

    pending = {g for g, indices in enumerate(groups)
               if any(rows[i]["evidence_id"] in allowed_ids for i in indices) and score(indices) > 0}
    eligible = {i for g in pending for i in bundle(g, groups[g])}
    eligible.update(i for g in pending for target in local[g] for i in groups[target])
    pruned_count = sum(row["evidence_id"] not in allowed_ids and i not in eligible
                       for i, row in enumerate(rows))
    trace.manifest("eligible", [rows[i] for i in sorted(eligible)], snapshot,
                   raw_indices=sorted(eligible), seed_groups=sorted(pending),
                   seed_terms="char4" if use_char4 else "word")
    heading_values = heading_rrf.heading_scores(len(rows), heading_owners, query_features) if use_rrf else None
    first_rrf = True
    if use_rrf and trace.path:
        trace.emit("rrf_heading_owners", owners=[{
            "index": i, "path": rows[i]["path_or_url"], "char_start": start, "title": title,
        } for i, (_, start, title) in sorted(heading_owners.items())])
    selected = []
    selected_set = set()
    references = set()
    covered = set()
    batches = []
    seed_roots = []
    budget_limited = reference_limited = False

    def packet(indices, *, budget, reference):
        return _selected_packet(payload, snapshot, retrieval, [rows[i] for i in indices],
                                selection={
            "policy": policy(), "scope": "source_checked_merged_candidates",
            "query_count": len(queries), "candidate_rows": len(rows),
            "eligible_rows": len(eligible), "pruned_rows": pruned_count,
            "budget_limited": budget, "reference_limited": reference,
        })

    def attempt(indices, phase):
        nonlocal budget_limited, reference_limited
        add = tuple(i for i in indices if i not in selected_set)
        if not add:
            return True
        refs = {str(rows[i]["source_uri"]) for i in add if rows[i].get("source_uri")}
        if max_source_references is not None and len(references | refs) > max_source_references:
            reference_limited = True
            trace.emit("graph_decision", phase=phase, indices=add, decision="reference_limit", selected_before=len(selected))
            return False
        trial_indices = [*selected, *add]
        if sum(len(rows[i]["snippet"].encode("utf-8")) for i in trial_indices) > 4 * limit:
            budget_limited = True
            trace.emit("graph_decision", phase=phase, indices=add, decision="text_lower_bound", selected_before=len(selected))
            return False
        trial, _ = packet(trial_indices, budget=budget_limited, reference=reference_limited)
        if not _delivery_fits(trial, limit):
            budget_limited = True
            trace.emit("graph_decision", phase=phase, indices=add, decision="wire_budget", selected_before=len(selected))
            return False
        trace.emit("graph_decision", phase=phase, indices=add, decision="selected", selected_before=len(selected), seed_score=score(add))
        selected.extend(add)
        selected_set.update(add)
        references.update(refs)
        for i in add:
            covered.update(features[i])
        batches.append(tuple(rows[i]["evidence_id"] for i in add))
        return True

    while pending:
        # A neighbor already delivered by another seed cannot cause a second
        # expansion. Lexically related but distinct rules are not suppressed
        # by a cosine/MMR similarity penalty.
        pending = {g for g in pending if not set(groups[g]) <= selected_set}
        if not pending:
            break

        def priority(group):
            seed = tuple(i for i in groups[group] if i not in selected_set)
            trial = tuple(i for i in bundle(group, seed) if i not in selected_set)
            relevance = score(seed)
            priced = seed if structural else trial
            return ((relevance + score(seed, covered)) / math.sqrt(sum(costs[i] for i in priced)),
                    relevance, -min(seed))

        if use_rrf:
            group = heading_rrf.choose_rrf(pending, priority, heading_values, groups, trace,
                                           selected_before=len(selected), first=first_rrf)
            first_rrf = False
        else:
            group = max(pending, key=priority)
        pending.remove(group)
        seed = tuple(i for i in groups[group] if i not in selected_set)
        if score(seed) <= 0:
            continue
        if attempt(bundle(group, seed), "explicit_bundle") or attempt(seed, "seed"):
            seed_roots.append(group)
            continue
        for i in sorted(seed, key=lambda i: (-score((i,)) / math.sqrt(costs[i]), i)):
            if score((i,)) > 0:
                attempt((i,), "seed_row")

    # Structural neighbors are weaker than explicit references. Fill spare
    # capacity only after lexical competition, from independently chosen roots.
    for group in seed_roots:
        for target in sorted(local[group])[:MAX_LINKED_ROWS]:
            attempt(groups[target], "structural_neighbor")

    # Only the current private request carries batch boundaries. The public
    # result contains original rows, not generated claims or internal graph
    # data. The ordinary finalizer uses these boundaries when repricing.
    retrieval["_checked_graph_batches"] = tuple(batches)
    result, bound = finalize_joint_context_delivery(
        *packet(selected, budget=budget_limited, reference=reference_limited), retrieval)
    ids = {row["evidence_id"] for row in result.get("sources") or []}
    trace.emit("selection_output", greedy_indices=selected,
               final_indices=[i for i in selected if rows[i]["evidence_id"] in ids],
               final_rows=result.get("sources") or [],
               stage="graph_portion_after_fitter_before_host_finalization")
    return result, bound


def retraction_count(payload: dict, retrieval: dict) -> int:
    """Retract a whole last admitted batch if final binding changes wire cost."""
    ids = tuple(row["evidence_id"] for row in payload.get("sources") or ())
    batches = retrieval.get("_checked_graph_batches") or ()
    flattened = tuple(item for batch in batches for item in batch)
    if ids != flattened[:len(ids)]:
        return 1  # An independently changed packet remains unverified.
    end = 0
    for batch in batches:
        start, end = end, end + len(batch)
        if start < len(ids) <= end:
            return len(ids) - start
    return 1
