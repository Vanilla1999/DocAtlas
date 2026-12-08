"""Paired parent vs parent+links public MCP comparison and phase-loss audit."""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import gzip
import json
from pathlib import Path
import subprocess

from eval import hash_graph_compare as baseline

ARMS = {"parents": ("checked-structure-v2", "char4"),
        "parents-links": ("checked-structure-v2", "char4")}
GRAPHS = {"parents": "parents-v1", "parents-links": "parents-links-v1"}
STAGES = ("native_top", "acquired", "raw_checked", "post_prune", "eligible", "selected", "wire")


def inputs():
    cases, docs = baseline.inputs()
    frozen = baseline.read(Path(__file__).with_name("hash_prepared_links_cases.json"))["cases"]
    for row in frozen:
        case = {key: value for key, value in row.items() if key != "documents"}
        if case["project_group"] in docs:
            raise ValueError("duplicate project")
        docs[case["project_group"]] = row["documents"]
        cases.append(case)
    return cases, docs


def sources_from_inventory(rows, docs):
    intervals = defaultdict(set)
    sources = []
    for row in rows:
        path, a, b = row["path"], row["start"], row["end"]
        if path not in docs or not 0 <= a < b <= len(docs[path]):
            raise ValueError(f"invalid acquisition coordinate: {path}/{a}/{b}")
        text = docs[path][a:b]
        if baseline.sha(text.encode()) != row["sha256"]:
            raise ValueError("acquisition hash mismatch")
        if (a, b) not in intervals[path]:
            intervals[path].add((a, b))
            sources.append((path, text))
    for path, spans in intervals.items():
        merged = []
        for a, b in sorted(spans):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        sources.extend((path, docs[path][a:b]) for a, b in merged)
    return sources


def phase_receipts(args, cases, docs):
    result = {}
    for arm in ARMS:
        for family, documents in docs.items():
            dest = args.output / arm / family
            project = args.work / family / "project"
            questions = {case["question"]: case for case in cases if case["project_group"] == family}
            inventories = defaultdict(lambda: {"native_top": [], "acquired": []})
            with gzip.open(dest / "pool.jsonl.gz", "rt", encoding="utf-8") as trace:
                for line in trace:
                    event = json.loads(line)
                    case = questions.get(event.get("original_question"))
                    if case is None:
                        continue
                    ident = case["id"]
                    stages = result.setdefault((arm, ident), {})
                    if event["event"] == "acquisition_inventory":
                        for stage in ("native_top", "acquired"):
                            inventories[ident][stage].extend(event[stage])
                        continue
                    if event["event"] == "pool_manifest":
                        stage = event.get("stage")
                        rows = event.get("raw_rows", [])
                    elif event["event"] == "selection_output":
                        stage = "selected"
                        rows = event.get("final_rows")
                        if rows is None:
                            continue
                    else:
                        continue
                    if stage not in STAGES or stage in stages:
                        continue
                    sources, errors, _, count = baseline.docatlas_rows(
                        json.dumps({"sources": rows}), project, documents)
                    if errors:
                        raise ValueError(f"{arm}/{ident}/{stage}: {errors}")
                    stages[stage] = {"rows": count, "score": baseline.assess(case, sources)}
            for ident, stages in inventories.items():
                case = next(c for c in questions.values() if c["id"] == ident)
                out = result.setdefault((arm, ident), {})
                for stage, rows in stages.items():
                    sources = sources_from_inventory(rows, documents)
                    out[stage] = {"rows": len({r["id"] for r in rows}),
                                  "score": baseline.assess(case, sources)}
    return result


async def run(args):
    if args.work.exists() or args.output.exists():
        raise ValueError("fresh work and output required")
    args.work.mkdir(mode=0o700, parents=True)
    args.output.mkdir(parents=True)
    args.arms, args.acquisition_graphs = ARMS, GRAPHS
    args.trace_filename = "pool.jsonl.gz"
    cases, docs = inputs()
    baseline.save(args.output / "manifest.json", {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=baseline.REPO, text=True).strip(),
        "arms": ARMS, "graphs": GRAPHS, "cap": baseline.CAP,
        "cases": [{"id": c["id"], "question_sha256": baseline.sha(c["question"].encode())} for c in cases],
        "sources": {family: {path: baseline.sha(s.encode()) for path, s in sources.items()}
                    for family, sources in docs.items()},
    })
    rows = await baseline.run_docatlas(args, cases, docs)
    phases = phase_receipts(args, cases, docs)
    by_key = {(r["arm"], r["id"]): r for r in rows}
    expected = {(arm, c["id"]) for arm in ARMS for c in cases}
    summary = {"complete_inventory": len(rows) == len(expected) and set(by_key) == expected,
               "generator_calls": 0, "groups": {}, "per_case": []}
    for group, group_cases in (("frozen", [c for c in cases if not c["id"].startswith("XL")]),
                               ("constructed", [c for c in cases if c["id"].startswith("XL")])):
        summary["groups"][group] = {}
        for arm in ARMS:
            subset = [by_key[(arm, c["id"])] for c in group_cases]
            phase_totals = {}
            for stage in STAGES[:-1]:
                observed = [phases[(arm, c["id"])][stage] for c in group_cases
                            if stage in phases.get((arm, c["id"]), {})]
                phase_totals[stage] = {"observed_cases": len(observed),
                                       "positions": sum(len(p["score"]["delivered"]) for p in observed)}
            summary["groups"][group][arm] = {
                "calls": len(subset), "errors": sum(bool(r["errors"]) for r in subset),
                "complete": sum(r["score"]["complete"] is True for r in subset),
                "scored_cases": sum(bool(r["score"]["expected"]) for r in subset),
                "positions": sum(len(r["score"]["delivered"]) for r in subset),
                "expected_positions": sum(r["score"]["expected"] for r in subset),
                "empty_negative_cases": sum(r["visible_rows"] == 0 for r in subset if not r["score"]["expected"]),
                "tokens": baseline.percentiles([r["size"]["actual_tokens"] for r in subset]),
                "token_sum": sum(r["size"]["actual_tokens"] for r in subset),
                "seconds": baseline.percentiles([r["seconds"] for r in subset]),
                "phase_totals": phase_totals,
            }
    for case in cases:
        ident = case["id"]
        pair = {}
        for arm in ARMS:
            row = by_key[(arm, ident)]
            observed = phases.get((arm, ident), {})
            absent = {}
            for witness in row["score"]["missing"]:
                absent[witness] = {stage: witness in receipt["score"]["delivered"]
                                   for stage, receipt in observed.items()}
            pair[arm] = {"wire": row["score"], "phases": observed, "missing_stage_presence": absent,
                         "tokens": row["size"]["actual_tokens"]}
        summary["per_case"].append({"id": ident, **pair})
    baseline.save(args.output / "summary.json", summary)
    print("LINK_COMPARISON_SUMMARY " + json.dumps(
        {key: value for key, value in summary.items() if key != "per_case"}), flush=True)
    for row in summary["per_case"]:
        old, new = (row[arm] for arm in ARMS)
        if old["wire"]["delivered"] != new["wire"]["delivered"] or new["wire"]["missing"] or row["id"].startswith("XL"):
            print("LINK_CASE " + json.dumps(row), flush=True)
    return 0 if (summary["complete_inventory"] and all(not r["errors"] for r in rows)
                 and all(not r["visible_rows"] or "raw_checked" in phases.get((r["arm"], r["id"]), {})
                         for r in rows)) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.work, args.output = args.work.absolute(), args.output.absolute()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
