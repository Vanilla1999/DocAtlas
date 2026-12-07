"""Paired public MCP experiment: same v2+char4 selector, index-parent acquisition off/on.

Frozen 44 questions; no model, no gold passed to retrieval, no Grounded rerun.
The new arm also verifies immediate parent edges against the checked source
even when intervening sibling sections are absent. Full traces stream to gzip.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
from pathlib import Path
import subprocess

from eval import hash_graph_compare as baseline

ARMS = {"checked-v2": ("checked-structure-v2", "char4"),
        "prepared-parents": ("checked-structure-v2", "char4")}
GRAPHS = {"checked-v2": "off", "prepared-parents": "parents-v1"}


def phase_receipts(args, cases, docs):
    results = {}
    for arm in ARMS:
        for family, documents in docs.items():
            dest = args.output / arm / family
            project = args.work / family / "project"
            questions = {case["question"]: case for case in cases if case["project_group"] == family}
            with gzip.open(dest / "pool.jsonl.gz", "rt", encoding="utf-8") as trace:
                for line in trace:
                    event = json.loads(line)
                    case = questions.get(event.get("original_question"))
                    if case is None or event.get("event") != "pool_manifest":
                        continue
                    stage = event.get("stage")
                    if stage not in {"raw_checked", "post_prune", "eligible"}:
                        continue
                    key = (arm, case["id"])
                    stages = results.setdefault(key, {})
                    if stage in stages:
                        continue
                    raw_rows = event.get("raw_rows", [])
                    sources, errors, _, count = baseline.docatlas_rows(
                        json.dumps({"sources": raw_rows}), project, documents,
                    )
                    stages[stage] = {"rows": count, "score": baseline.assess(case, sources),
                                     "errors": errors,
                                     "digest": event.get("normalized_rows_sha256")}
    return results


async def run(args):
    if args.work.exists() or args.output.exists():
        raise ValueError("fresh work and output required")
    args.work.mkdir(mode=0o700, parents=True)
    args.output.mkdir(parents=True)
    args.arms, args.acquisition_graphs = ARMS, GRAPHS
    args.trace_filename = "pool.jsonl.gz"
    cases, docs = baseline.inputs()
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
               "generator_calls": 0, "arms": {}, "per_case": []}
    for arm in ARMS:
        subset = [r for r in rows if r["arm"] == arm]
        raw = [stages["raw_checked"] for (name, _), stages in phases.items()
               if name == arm and "raw_checked" in stages]
        summary["arms"][arm] = {
            "calls": len(subset), "errors": sum(bool(r["errors"]) for r in subset),
            "complete": sum(r["score"]["complete"] is True for r in subset),
            "scored_cases": sum(bool(r["score"]["expected"]) for r in subset),
            "positions": sum(len(r["score"]["delivered"]) for r in subset),
            "expected_positions": sum(r["score"]["expected"] for r in subset),
            "raw_checked_cases": len(raw),
            "raw_checked_positions": sum(len(p["score"]["delivered"]) for p in raw),
            "phase_source_errors": sum(len(p["errors"]) for p in raw),
            "empty_negative_cases": sum(r["visible_rows"] == 0 for r in subset if not r["score"]["expected"]),
            "tokens": baseline.percentiles([r["size"]["actual_tokens"] for r in subset]),
            "seconds": baseline.percentiles([r["seconds"] for r in subset]),
        }
    for case in cases:
        ident = case["id"]
        pair = {arm: {"wire": by_key[(arm, ident)]["score"],
                      "phases": phases.get((arm, ident), {}),
                      "tokens": by_key[(arm, ident)]["size"]["actual_tokens"]}
                for arm in ARMS}
        summary["per_case"].append({"id": ident, **pair})
    baseline.save(args.output / "summary.json", summary)
    print("PARENT_COMPARISON_SUMMARY " + json.dumps(
        {key: value for key, value in summary.items() if key != "per_case"}), flush=True)
    for row in summary["per_case"]:
        old, new = (row[arm] for arm in ARMS)
        if old["wire"]["delivered"] != new["wire"]["delivered"] or row["id"] in {"V-M1", "V-M2", "V40-E01"}:
            print("PARENT_CASE " + json.dumps(row), flush=True)
    return 0 if (summary["complete_inventory"]
                 and all(not r["errors"] for r in rows)
                 and all(a["raw_checked_cases"] == len(cases) and not a["phase_source_errors"]
                         for a in summary["arms"].values())) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.work, args.output = args.work.absolute(), args.output.absolute()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
