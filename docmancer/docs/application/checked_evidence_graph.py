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
from docmancer.retrieval.lexical_terms import lexical_terms, query_terms

from .bounded_context_links import _SourceLinks, _body_start
from .joint_context_lineage import _occurrence
from .minimal_context_structure import _Document, StructuralContextError

ENV = "DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH"
POLICY = "checked_evidence_graph_v1"
MAX_ROWS = 512
MAX_DOCUMENT_CHARS = 1_000_000
MAX_SECTIONS = 512
MAX_LINKED_ROWS = 8


def enabled() -> bool:
    mode = os.environ.get(ENV, "off")
    if mode not in {"off", "checked-links-v1"}:
        raise ValueError(f"{ENV} must be off or checked-links-v1")
    return mode == "checked-links-v1"


def validate_model_free() -> None:
    """Reject alternate model routes before acquisition or asset validation."""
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


def build_checked_edges(rows: list[dict], snapshot: dict) -> tuple[EvidenceEdge, ...]:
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
                    break

    edges = set()
    for (identity, section), spans in owners.items():
        doc = documents[identity]
        for link in parsed[identity].by_section[section]:
            destination = _destination(doc.path, link)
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
            target_rows = [j for j, _, end in owners[other, target] if end > body_start]
            if not target_rows or len(target_rows) > MAX_LINKED_ROWS:
                continue
            for i, start, end in spans:
                if start <= link.start < link.end <= end:
                    for j in target_rows:
                        if i != j:
                            edges.add(EvidenceEdge(i, j, "section_reference",
                                                   link.start, link.end))
    return tuple(sorted(edges, key=lambda e: (e.origin, e.target, e.witness_start, e.witness_end)))


def select_graph_portion(payload, snapshot, retrieval, *, limit, queries, max_source_references):
    """Prefer one-hop lexical bundles, fitting the real source-attributed wire.

    Returns None if no checked edge exists; the ordinary lexical route then
    runs unchanged. A whole seed section is preferred, but if the bundle is
    too large its seed, then the original whole rows, remain eligible as
    explicitly unverified partial context. No selected row is rewritten.
    """
    # Local import keeps the existing selection/finalization boundary intact.
    from .joint_context_selection import (
        _bound_locator_queries, _delivery_fits, _groups, _selected_packet,
    )

    rows = payload.get("sources") or []
    edges = build_checked_edges(rows, snapshot)
    if not edges:
        return None
    groups = _groups(rows, snapshot)
    by_row = {i: group for group, indices in enumerate(groups) for i in indices}
    linked = defaultdict(set)
    for edge in edges:
        if by_row[edge.origin] != by_row[edge.target]:
            linked[by_row[edge.origin]].add(by_row[edge.target])
    if not linked:
        return None

    terms = [frozenset(lexical_terms(row["snippet"])) for row in rows]
    frequency = Counter(term for values in terms for term in values)
    query_features = {key: frozenset(query_terms(query["text"])) for key, query in queries.items()}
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

    pending = {g for g, indices in enumerate(groups) if score(indices) > 0}
    eligible = {i for g in pending for i in bundle(g, groups[g])}
    selected = []
    selected_set = set()
    references = set()
    covered = set()
    batches = []
    budget_limited = reference_limited = False

    def packet(indices, *, budget, reference):
        return _selected_packet(payload, snapshot, retrieval, [rows[i] for i in indices],
                                selection={
            "policy": POLICY, "scope": "source_checked_merged_candidates",
            "query_count": len(queries), "candidate_rows": len(rows),
            "eligible_rows": len(eligible), "pruned_rows": 0,
            "budget_limited": budget, "reference_limited": reference,
        })

    def attempt(indices):
        nonlocal budget_limited, reference_limited
        add = tuple(i for i in indices if i not in selected_set)
        if not add:
            return True
        refs = {str(rows[i]["source_uri"]) for i in add if rows[i].get("source_uri")}
        if max_source_references is not None and len(references | refs) > max_source_references:
            reference_limited = True
            return False
        trial_indices = [*selected, *add]
        if sum(len(rows[i]["snippet"].encode("utf-8")) for i in trial_indices) > 4 * limit:
            budget_limited = True
            return False
        trial, _ = packet(trial_indices, budget=budget_limited, reference=reference_limited)
        if not _delivery_fits(trial, limit):
            budget_limited = True
            return False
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
            return ((relevance + score(seed, covered)) / math.sqrt(sum(costs[i] for i in trial)),
                    relevance, -min(seed))

        group = max(pending, key=priority)
        pending.remove(group)
        seed = tuple(i for i in groups[group] if i not in selected_set)
        if score(seed) <= 0:
            continue
        if attempt(bundle(group, seed)) or attempt(seed):
            continue
        for i in sorted(seed, key=lambda i: (-score((i,)) / math.sqrt(costs[i]), i)):
            if score((i,)) > 0:
                attempt((i,))

    # Only the current private request carries batch boundaries. The public
    # result contains original rows, not generated claims or internal graph
    # data. The ordinary finalizer uses these boundaries when repricing.
    retrieval["_checked_graph_batches"] = tuple(batches)
    return packet(selected, budget=budget_limited, reference=reference_limited)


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
