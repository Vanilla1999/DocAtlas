"""Bounded same-binding section links across already prepared documents.

Acquisition reads only immutable generation rows; never opens a filesystem
path supplied by a link. The existing masked-source parser resolves literal
section references. The checked selector re-resolves the edge on its own
live-validated endpoints. An edge proposes evidence, never proves an answer.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json

MAX_DOCUMENTS = 32
MAX_CHARS = 1_000_000
MAX_SECTIONS = 512
MAX_WINDOWS = 8
BINDING = (
    "project_identity", "project_path", "doc_scope", "module_id",
    "source_class", "authority", "library_id", "resolved_version",
    "version_family", "lifecycle_status", "temporal_relevance", "index_freshness",
)


def resolved_destination(parsed, link):
    """Same parser in acquisition and checked selection; unique definitions only."""
    from docmancer.docs.application.bounded_context_links import _literal_destination
    from docmancer.docs.application.minimal_context_structure import _label
    from docmancer.docs.application.checked_evidence_graph import _destination
    if link.reason or link.navigation:
        return None
    if link.kind == "definition":
        if link.target.startswith("^"):
            return None
        definitions = parsed.definitions.get(_label(link.target), ())
        if len(definitions) != 1:
            return None
        _, target = definitions[0]
        link = replace(link, kind="url", target=_literal_destination(target))
    destination = _destination(parsed.doc.path, link)
    if destination is None:
        return None
    path, fragment = destination
    if path in {".", ".."} or path.startswith(("/", "../")) or "\x00" in path or "\x00" in fragment:
        return None
    return destination


def acquire_link_targets(conn, generation, seeds, retained, added, reserve,
                         *, filter_sql, filter_params):
    """One hop from lexical windows, with the parent's shared expansion reserve.

    Path resolution uses exact catalog-relative paths in the filtered active
    generation. Ambiguous source or anchor, nonproject binding, partial source
    link and oversized target section are rejected. No target is a new seed.
    """
    from docmancer.core.structured_chunking import parse_markdown_parents
    from docmancer.docs.application.bounded_context_links import _SourceLinks, _body_start
    from docmancer.docs.application.minimal_context_structure import _Document, StructuralContextError

    parsed = {}
    resolved = {}
    visited = set()
    chars = sections = 0

    def parse(source, identity, path):
        nonlocal chars, sections
        key = source, identity, path
        if key in parsed:
            return parsed[key]
        if len(parsed) >= MAX_DOCUMENTS:
            return None
        parsed[key] = None
        if chars >= MAX_CHARS or sections >= MAX_SECTIONS:
            return None
        row = conn.execute(
            """SELECT content, content_hash, metadata_json FROM generation_sources
               WHERE generation_id=? AND source=? AND source_identity=?
                 AND length(content)<=?""",
            (generation, source, identity, MAX_CHARS-chars),
        ).fetchone()
        if row is None:
            return None
        raw = row["content"]
        chars += len(raw)
        meta = json.loads(row["metadata_json"] or "{}")
        if (meta.get("project_doc_path") != path
                or hashlib.sha256(raw.encode("utf-8")).hexdigest() != row["content_hash"]):
            return None
        parents = parse_markdown_parents(raw, identity)
        sections += len(parents)
        if sections > MAX_SECTIONS:
            return None
        try:
            result = _SourceLinks(_Document(identity, path, raw, [], parents))
        except StructuralContextError:
            return None
        parsed[key] = result
        return result

    def target_for(path, seed):
        key = (path, tuple(seed[field] for field in BINDING))
        if key in resolved:
            return resolved[key]
        columns = ", ".join("sections." + field for field in BINDING)
        matches = list(conn.execute(
            f"""SELECT DISTINCT sections.source, sections.source_identity, {columns}
                FROM retrieval_children AS sections
                WHERE sections.generation_id=? AND sections.source_path=?
                  AND json_extract(sections.metadata_json,'$.project_doc_path')=?
                  {filter_sql}
                LIMIT 2""", (generation, path, path, *filter_params),
        ))
        target = matches[0] if len(matches) == 1 else None
        if target is not None and any(target[field] != seed[field] for field in BINDING):
            target = None
        resolved[key] = target
        return target

    for rank, seed in enumerate(seeds, start=1):
        if len(added) >= reserve:
            break
        if (seed["generation_id"] != generation or seed["source_class"] != "project_file"
                or not seed["project_identity"] or int(seed["id"]) not in retained
                or (float(seed["rank"]) >= -1.0 and not seed.get("_source_locator_matches"))):
            continue
        path = seed["source_path"]
        if not isinstance(path, str) or not path or path.startswith(("/", "../")):
            continue
        origin = parse(seed["source"], seed["source_identity"], path)
        if origin is None:
            continue
        start, end = int(seed["char_start"]), int(seed["char_end"])
        if not 0 <= start < end <= len(origin.doc.raw) or origin.doc.raw[start:end] != seed["text"]:
            continue
        own = next((i for i, p in enumerate(origin.doc.parents)
                    if p.logical_id == seed["parent_logical_id"] and p.char_start <= start < end <= p.char_end), None)
        if own is None:
            continue
        for link in origin.by_section.get(own, ()):
            if not start <= link.start < link.end <= end:
                continue
            destination = resolved_destination(origin, link)
            if destination is None or destination[0] == path:
                continue
            target_path, anchor = destination
            target = target_for(target_path, seed)
            if target is None:
                continue
            other = parse(target["source"], target["source_identity"], target_path)
            if other is None or anchor in other.rejected_anchors:
                continue
            matches = other.anchors.get(anchor, ())
            if len(matches) != 1:
                continue
            index = next(iter(matches))
            parent = other.doc.parents[index]
            key = target["source"], parent.logical_id
            if key in visited:
                continue
            visited.add(key)
            windows = list(conn.execute(
                f"""SELECT sections.hydration_id AS id, sections.*,
                           sections.display_text AS text,
                           sections.display_token_estimate AS token_estimate,
                           sections.display_content_hash AS content_hash
                    FROM retrieval_children AS sections
                    WHERE sections.generation_id=? AND sections.source=?
                      AND sections.source_identity=? AND sections.parent_logical_id=?
                      AND sections.char_start>=? AND sections.char_end<=?
                      {filter_sql}
                    ORDER BY sections.chunk_index, sections.stable_chunk_id LIMIT ?""",
                (generation, target["source"], target["source_identity"], parent.logical_id,
                 parent.char_start, parent.char_end, *filter_params, MAX_WINDOWS+1),
            ))
            if (not windows or len(windows) > MAX_WINDOWS
                    or any(other.doc.raw[w["char_start"]:w["char_end"]] != w["text"] for w in windows)):
                continue
            body_start = _body_start(other.doc, index)
            missing = [w for w in windows if int(w["id"]) not in retained and w["char_end"] > body_start]
            # Do not silently crop an explicitly addressed target to fit reserve.
            if len(missing) > reserve-len(added):
                continue
            for window in missing:
                retained.add(int(window["id"]))
                added.append({**dict(window), "rank": 0.0,
                              "_expansion_anchor_id": int(seed["id"]),
                              "_expansion_anchor_rank": rank,
                              "_expansion_mode": "prepared_section_link"})
            if len(added) >= reserve:
                break


def trace_inventory(query, native, admitted, filters, mode):
    """Private coordinate-only acquisition receipt; no duplicate source bytes."""
    from docmancer.docs.application.experimental_qwen_checked_pool import PoolTrace
    trace = PoolTrace({"documentation_query_plan": {"original_question": query}}, None, None, None, 1)
    if not trace.path:
        return
    trace.base.update(arm=mode, scope="prepared acquisition before reference checking")

    def rows(values):
        return [{
            "path": row["source_path"], "start": row["char_start"], "end": row["char_end"],
            "sha256": hashlib.sha256(row["text"].encode("utf-8")).hexdigest(),
            "id": row["stable_chunk_id"], "expansion": row.get("_expansion_mode"),
        } for row in values]
    trace.emit("acquisition_inventory", filters=filters, native_top=rows(native),
               acquired=rows(admitted))
