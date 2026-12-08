"""Paired parent vs parent+links public MCP comparison and phase-loss audit."""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import gzip
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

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
            protocol = getattr(args, "language_protocol", None)
            if protocol is not None and not getattr(args, "raw_language_control", False):
                for case in list(questions.values()):
                    translated = protocol["translations"].get(case["id"])
                    if translated:
                        if translated in questions:
                            raise ValueError("ambiguous phase trace question")
                        questions[translated] = case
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
    if args.language_preflight:
        from eval.hash_language_preflight import build_protocol
        args.language_protocol = build_protocol(cases, docs)
    baseline.save(args.output / "manifest.json", {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=baseline.REPO, text=True).strip(),
        "arms": ARMS, "graphs": GRAPHS, "cap": baseline.CAP,
        "language_protocol": getattr(args, "language_protocol", None),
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
    if args.language_preflight:
        protocol = args.language_protocol
        status_receipts = []
        for arm in ARMS:
            for family in docs:
                saved = baseline.read(args.output / arm / family / "language-status.json")
                status_receipts.append({"arm": arm, "family": family, "seconds": saved["seconds"]})
        summary["language_preflight"] = {
            "recipe": protocol["recipe"], "status_calls": len(status_receipts),
            "status_seconds": baseline.percentiles([r["seconds"] for r in status_receipts]),
            "translated_cases": sorted(protocol["translations"]),
            "translated_context_calls": sum(bool(r["language_protocol"]["search_question_sha256"]) for r in rows),
            "unexpected_missing_native_trace": [
                {"arm": r["arm"], "id": r["id"]} for r in rows
                if "native_top" not in phases.get((r["arm"], r["id"]), {})
            ],
        }
        # Isolate the intentional protocol violation from the corrected score.
        # Same sources, catalog declarations, retrieval settings and cap;
        # fresh preparation, two questions per arm, status still performed.
        control = SimpleNamespace(
            work=args.work / "raw-control", output=args.output / "raw-control",
            arms=ARMS, acquisition_graphs=GRAPHS, trace_filename=args.trace_filename,
            language_protocol=protocol, raw_language_control=True,
        )
        control.work.mkdir(mode=0o700)
        control.output.mkdir()
        control_cases = [c for c in cases if c["id"] in protocol["translations"]]
        control_docs = {"meridian": docs["meridian"]}
        control_rows = await baseline.run_docatlas(control, control_cases, control_docs)
        control_phases = phase_receipts(control, control_cases, control_docs)
        summary["raw_language_control"] = {
            "calls": len(control_rows), "status_calls": len(ARMS),
            "cases": [{"id": r["id"], "arm": r["arm"], "wire": r["score"],
                       "phases": control_phases.get((r["arm"], r["id"]), {}),
                       "tokens": r["size"]["actual_tokens"], "errors": r["errors"]}
                      for r in control_rows],
        }
        if (len(control_rows) != len(ARMS) * len(control_cases)
                or any(r["errors"] for r in control_rows)
                or summary["language_preflight"]["unexpected_missing_native_trace"]
                or summary["language_preflight"]["translated_context_calls"] != len(ARMS)*len(control_cases)):
            summary["complete_inventory"] = False
        for row in summary["raw_language_control"]["cases"]:
            print("LANGUAGE_RAW_CONTROL " + json.dumps(row), flush=True)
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
    parser.add_argument("--language-preflight", action="store_true",
                        help="corrected SKILL protocol; use historical translations and separate raw controls")
    args = parser.parse_args()
    args.work, args.output = args.work.absolute(), args.output.absolute()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
