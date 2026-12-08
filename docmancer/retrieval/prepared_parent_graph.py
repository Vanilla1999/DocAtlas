"""Opt-in acquisition through the prepared, generation-bound heading graph.

The existing retrieval_parents/retrieval_children tables are the persistent
nodes. The immediate author-heading parent is resolved by source order and
the canonical heading stack, not by text similarity or a generated assertion.
Only original lexical hits seed the walk. Targets are ordinary source windows
and must still pass the normal downstream source, scope and freshness checks.
"""
from __future__ import annotations

from contextlib import closing
import json
import os

ENV = "DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH"
MODE = "parents-v1"
LINK_MODE = "parents-links-v1"
MAX_SEED_ROWS = 64
MAX_PARENT_WINDOWS = 8
MAX_ADDED_ROWS = 32


def mode() -> str:
    value = os.environ.get(ENV, "off")
    if value not in {"off", MODE, LINK_MODE}:
        raise ValueError(f"{ENV} must be off, {MODE} or {LINK_MODE}")
    return value if os.environ.get(
        "DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "off"
    ) == "checked-structure-v2" else "off"


def enabled() -> bool:
    return mode() != "off"


def links_enabled() -> bool:
    return mode() == LINK_MODE


def expand_prepared_parents(store, rows, native_rows, *, filters, ceiling):
    """Add bounded one-hop targets before ordinary acquisition resource caps.

    Preserve the original ordering of lexical rows. When the pool is full,
    reserve only the number of newly discovered parent windows, displacing
    the lowest-ranked candidates (never the protected seed prefix). No extra
    candidate, byte or estimated-token allowance is granted. No recursive
    walk, cross-binding access, index writes or lexical credit. The link mode
    shares the same reserve after immediate parent acquisition.
    """
    if not native_rows or ceiling <= 1:
        return rows
    reserve = min(MAX_ADDED_ROWS, ceiling // 4)
    if not reserve:
        return rows
    ordered = []
    seen = set()
    for row in rows:
        identity = int(row["id"])
        if identity not in seen:
            seen.add(identity)
            ordered.append(row)
    retained = {int(row["id"]) for row in ordered[:ceiling]}
    added = []
    visited = set()
    filter_sql, filter_params = store._metadata_filter_sql(filters, promoted=True)
    with closing(store._connect()) as conn:
        generation = store._active_generation_id(conn)
        for rank, seed in enumerate(
            native_rows[:min(MAX_SEED_ROWS, ceiling - reserve)], start=1
        ):
            if len(added) >= reserve:
                break
            if (seed["generation_id"] != generation
                    or int(seed["id"]) not in retained
                    or (float(seed["rank"]) >= -1.0 and not seed.get("_source_locator_matches"))):
                continue
            key = (seed["source"], seed["source_identity"], seed["parent_logical_id"])
            if key in visited:
                continue
            visited.add(key)
            child = conn.execute(
                """SELECT * FROM retrieval_parents
                   WHERE generation_id = ? AND source = ? AND source_identity = ?
                     AND logical_id = ?""",
                (generation, *key),
            ).fetchone()
            if child is None or int(child["level"]) <= 1:
                continue
            parent = conn.execute(
                """SELECT * FROM retrieval_parents
                   WHERE generation_id = ? AND source = ? AND source_identity = ?
                     AND char_end <= ? AND level > 0 AND level < ?
                   ORDER BY char_start DESC, logical_id LIMIT 1""",
                (generation, key[0], key[1], child["char_start"], child["level"]),
            ).fetchone()
            if parent is None or parent["source_content_hash"] != child["source_content_hash"]:
                continue
            child_path = json.loads(child["heading_path_json"])
            parent_path = json.loads(parent["heading_path_json"])
            child_levels = json.loads(child["heading_levels_json"])
            parent_levels = json.loads(parent["heading_levels_json"])
            if parent_path != child_path[:-1] or parent_levels != child_levels[:-1]:
                continue
            windows = conn.execute(
                f"""SELECT sections.hydration_id AS id, sections.*,
                           sections.display_text AS text,
                           sections.display_token_estimate AS token_estimate,
                           sections.display_content_hash AS content_hash
                    FROM retrieval_children AS sections
                    WHERE sections.generation_id = ? AND sections.source = ?
                      AND sections.source_identity = ? AND sections.parent_logical_id = ?
                      AND sections.char_start >= ? AND sections.char_end <= ?
                      {filter_sql}
                    ORDER BY sections.chunk_index, sections.stable_chunk_id LIMIT ?""",
                (generation, key[0], key[1], parent["logical_id"],
                 parent["char_start"], parent["char_end"], *filter_params,
                 MAX_PARENT_WINDOWS),
            )
            for window in windows:
                target = int(window["id"])
                if target in retained:
                    continue
                retained.add(target)
                added.append({**dict(window), "rank": 0.0,
                              "_expansion_anchor_id": int(seed["id"]),
                              "_expansion_anchor_rank": rank,
                              "_expansion_mode": "prepared_parent"})
                if len(added) >= reserve:
                    break
        if links_enabled() and len(added) < reserve:
            from .prepared_section_links import acquire_link_targets
            acquire_link_targets(conn, generation, native_rows[:min(MAX_SEED_ROWS, ceiling-reserve)],
                                 retained, added, reserve,
                                 filter_sql=filter_sql, filter_params=filter_params)
    if not added:
        return rows
    # Keep tail candidates available if an earlier window fails the common
    # byte/token cap. The acquisition loop remains the sole final resource gate.
    targets = {int(row["id"]) for row in added}
    ordered = [row for row in ordered if int(row["id"]) not in targets]
    split = min(len(ordered), ceiling - len(added))
    return [*ordered[:split], *added, *ordered[split:]]
