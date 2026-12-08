"""Reviewed product RRF: same installed CLI, no runtime patch or mock.

Compare the known corrected-language 48-case corpus and the separately frozen
H20 external documentation corpus (not used for RRF tuning). H20's original
required descriptions stay unchanged; the strict diagnostic here asks whether
the entire pinned witness line span was delivered. Not generated-answer quality.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

from eval import hash_graph_compare as baseline
from eval.hash_prepared_links_compare import inputs
from eval.hash_language_preflight import build_protocol
from eval.hash_remaining_loss_audit import essential
from docmancer.docs.application.experimental_qwen_checked_pool import digest, normalized
from docmancer.docs.application.context_assembly import decode_context

ARMS = {"baseline": ("checked-structure-v2", "char4"),
        "rrf": ("checked-structure-v2", "char4")}
GRAPHS = {arm: "parents-links-v1" for arm in ARMS}
SCORING = {"baseline": "off", "rrf": "rrf-heading-v1"}
STAGES = ("raw_checked", "post_prune", "eligible")


def additional_inputs(cases, docs):
    root = baseline.REPO / "eval/retrieval_recheck"
    qs = baseline.read(root / "holdout20_questions.json")
    gold = baseline.read(root / "holdout20_gold.json")
    by_id = {row["id"]: row for row in gold["cases"]}
    if len(qs["cases"]) != 20 or set(by_id) != {row["id"] for row in qs["cases"]}:
        raise ValueError("H20 inventory changed")
    ext = baseline.REPO / "eval/evidence_quality_v2"
    pins = baseline.read(Path(__file__).with_name("hash_rrf_h20_blob_pins.json"))
    if pins["corpus_ref"] != gold["corpus_ref"]:
        raise ValueError("H20 corpus ref mismatch")
    manifest_path = ext / "source-manifest.json"
    manifest_raw = manifest_path.read_bytes()
    if pins["files"].get(str(manifest_path.relative_to(baseline.REPO))) != hashlib.sha1(
            f"blob {len(manifest_raw)}\x00".encode()+manifest_raw).hexdigest():
        raise ValueError("H20 source manifest differs from original corpus tree")
    source_manifest = baseline.read(manifest_path)
    for item in source_manifest["sources"]:
        family = "h20-" + item["project"]
        path = item["path"]
        actual = ext / "sources" / item["project"] / path
        raw = baseline.checked(actual, item["sha256"])
        if len(raw) != item["bytes"]:
            raise ValueError("H20 source bytes changed")
        relative = str(actual.relative_to(baseline.REPO))
        blob = hashlib.sha1(f"blob {len(raw)}\x00".encode()+raw).hexdigest()
        if pins["files"].get(relative) != blob:
            raise ValueError("H20 source differs from original frozen corpus tree")
        docs.setdefault(family, {})[path] = raw.decode("utf-8")
    for q in qs["cases"]:
        g = by_id[q["id"]]
        prefix, path = g["source"].split("/", 1)
        if prefix != q["project_group"]:
            raise ValueError("H20 source binding mismatch")
        family = "h20-" + prefix
        lines = docs[family][path].splitlines(keepends=True)
        first, last = g["line_start"], g["line_end"]
        if not 1 <= first <= last <= len(lines):
            raise ValueError("invalid original H20 witness coordinates")
        cases.append({"id": q["id"], "project_group": family, "question": q["question"],
                      "answerability": "within_budget", "claims": [("required_span", [[
                          (path, "".join(lines[first-1:last]))
                      ]])], "original_required": g["required"]})
    return {"corpus_ref": gold["corpus_ref"],
            "questions_sha256": baseline.sha((root/"holdout20_questions.json").read_bytes()),
            "gold_sha256": baseline.sha((root/"holdout20_gold.json").read_bytes()),
            "manifest_sha256": baseline.sha((ext/"source-manifest.json").read_bytes()),
            "blob_pins_sha256": baseline.sha(Path(__file__).with_name("hash_rrf_h20_blob_pins.json").read_bytes())}


def _wire_rows(text):
    payload = json.loads(text)
    if str(payload.get("context_format", "")).startswith("docatlas."):
        payload = decode_context(payload)
    common = payload.get("source_context") or {}
    return [{**common, **row} for row in payload.get("sources") or []]


def _signature(row):
    return {**{k: row.get(k) for k in ("section", "line_start", "line_end", "scope",
                "version_binding", "authority", "instruction_trust", "project_identity")},
            "path": row.get("path_or_url", row.get("path")),
            "text": row.get("snippet", row.get("text")),
            "ref": row.get("evidence_id", row.get("ref"))}


def read_traces(args, cases, docs):
    out = {}
    for arm in ARMS:
        for family, documents in docs.items():
            dest = args.output / arm / family
            project = args.work / family / "project"
            questions = {c["question"]: c for c in cases if c["project_group"] == family}
            active = {}
            with gzip.open(dest / "pool.jsonl.gz", "rt", encoding="utf-8") as trace:
                for line in trace:
                    event = json.loads(line)
                    case = questions.get(event.get("original_question"))
                    if case is None:
                        continue
                    ident, run_id = case["id"], event["run_id"]
                    kind, stage = event["event"], event.get("stage")
                    record = out.setdefault((arm, ident), {"stages": {}, "fallback": None, "rrf_choices": 0})
                    if kind == "pool_manifest" and stage == "raw_checked":
                        record["stages"] = {}
                        active[run_id] = ident
                    if run_id not in active:
                        continue
                    if kind == "graph_edges":
                        record["edge_digest"] = digest(event["edges"])
                    elif kind == "graph_fallback":
                        record["fallback"] = event["reason"]
                        active.pop(run_id)
                    elif kind == "pool_manifest" and stage in STAGES:
                        if stage in record["stages"]:
                            raise ValueError(f"duplicate stage {arm}/{ident}/{stage}")
                        if event["normalized_rows_sha256"] != digest(normalized(event["raw_rows"])):
                            raise ValueError("checked rows digest mismatch")
                        sources, errors, _, count = baseline.docatlas_rows(
                            json.dumps({"sources": event["raw_rows"]}), project, documents)
                        if errors:
                            raise ValueError(f"source mismatch {arm}/{ident}/{stage}: {errors}")
                        record["stages"][stage] = {
                            "rows": count, "rows_sha256": event["normalized_rows_sha256"],
                            "snapshots_sha256": event["normalized_snapshots_sha256"],
                            "score": baseline.assess(case, sources),
                        }
                        if stage == "raw_checked" and ident == "V40-E01":
                            record["target"] = [i for i, row in enumerate(event["raw_rows"])
                                if "configuration file may be named" in row["snippet"]
                                and all("eslint.config."+s in row["snippet"] for s in ("js","mjs","cjs","ts","mts","cts"))]
                    elif kind == "rrf_initial_ranking" and ident == "V40-E01":
                        record["target_initial"] = [{"ordinal": j+1, **v} for j,v in enumerate(event["ranks"])
                                                    if v["group"] in record.get("target", ())]
                    elif kind == "rrf_choice":
                        record["rrf_choices"] += 1
                    elif kind == "graph_decision" and any(i in record.get("target", ()) for i in event["indices"]):
                        record.setdefault("target_decisions", []).append({k: event[k] for k in
                            ("phase", "decision", "selected_before", "indices")})
                    elif kind == "selection_output":
                        record["selected_signatures"] = [_signature(row) for row in event.get("final_rows", [])]
                        active.pop(run_id)
    return out


async def run(args):
    args.work.mkdir(mode=0o700, parents=True)
    args.output.mkdir(parents=True)
    cases, docs = inputs()
    h20 = additional_inputs(cases, docs)
    args.language_protocol = build_protocol(cases, docs)
    args.arms, args.acquisition_graphs, args.graph_scoring = ARMS, GRAPHS, SCORING
    args.trace_filename = "pool.jsonl.gz"
    baseline.save(args.output/"manifest.json", {
        "commit": subprocess.check_output(["git","rev-parse","HEAD"], cwd=baseline.REPO, text=True).strip(),
        "arms": ARMS, "graphs": GRAPHS, "scoring": SCORING, "cap": baseline.CAP,
        "language_protocol": args.language_protocol, "h20": h20,
        "cases": [{"id": c["id"], "question_sha256": baseline.sha(c["question"].encode())} for c in cases],
        "sources": {f: {p: baseline.sha(s.encode()) for p,s in d.items()} for f,d in docs.items()},
    })
    rows = await baseline.run_docatlas(args, cases, docs)
    traces = read_traces(args, cases, docs)
    by_key = {(r["arm"],r["id"]):r for r in rows}
    expected = {(arm,c["id"]) for arm in ARMS for c in cases}
    if set(by_key) != expected or len(rows) != len(expected):
        raise ValueError("incomplete public comparison")
    summary = {"calls": len(rows), "errors": sum(bool(r["errors"]) for r in rows),
               "status_calls": len(ARMS)*len(docs), "generator_calls": 0,
               "groups": {}, "per_case": [], "pool_differences": [], "wire_mismatches": [],
               "policy_mismatches": []}
    for case in cases:
        ident, family = case["id"], case["project_group"]
        pair = {}
        for arm in ARMS:
            row = by_key[(arm,ident)]
            trace = traces.get((arm,ident), {})
            saved = baseline.read(args.output/arm/family/(ident+".json"))
            text = baseline.model_visible_text(saved["wire"], "text")
            sources, errors, _, count = baseline.docatlas_rows(text, args.work/family/"project", docs[family])
            if errors or count != row["visible_rows"] or baseline.assess(case,sources) != row["score"]:
                raise ValueError(f"saved wire mismatch {arm}/{ident}")
            actual = [_signature(r) for r in _wire_rows(text)]
            expected_rows = trace.pop("selected_signatures", None)
            if actual and expected_rows != actual:
                summary["wire_mismatches"].append({"arm": arm, "id": ident})
            selection = row.get("selection") or {}
            if actual and not trace.get("fallback"):
                policy = "checked_evidence_graph_v2_rrf_heading" if arm == "rrf" else "checked_evidence_graph_v2"
                if selection.get("policy") != policy or (arm == "rrf" and not trace.get("rrf_choices")):
                    summary["policy_mismatches"].append({"arm": arm, "id": ident})
            reviewed = essential(ident, sources)
            pair[arm] = {"wire": row["score"], "tokens": row["size"]["actual_tokens"],
                         "rows": count, "policy": selection.get("policy"),
                         "essential": {k: bool(v) if isinstance(v,list) else v for k,v in reviewed.items()},
                         "trace": trace}
        a,b = (pair[arm]["trace"] for arm in ARMS)
        for key in ("stages","edge_digest","fallback"):
            if a.get(key) != b.get(key):
                summary["pool_differences"].append({"id": ident, "key": key})
        summary["per_case"].append({"id": ident, **pair})
    for label, subset in (
        ("frozen", [c for c in cases if c["id"].startswith("V")]),
        ("constructed", [c for c in cases if c["id"].startswith("XL")]),
        ("h20", [c for c in cases if c["id"].startswith("H")]),
    ):
        summary["groups"][label] = {}
        for arm in ARMS:
            selected = [by_key[(arm,c["id"])] for c in subset]
            summary["groups"][label][arm] = {
                "calls": len(selected), "positions": sum(len(r["score"]["delivered"]) for r in selected),
                "expected": sum(r["score"]["expected"] for r in selected),
                "complete": sum(r["score"]["complete"] is True for r in selected),
                "supported_cases": sum(bool(r["score"]["expected"]) for r in selected),
                "tokens": baseline.percentiles([r["size"]["actual_tokens"] for r in selected]),
                "seconds": baseline.percentiles([r["seconds"] for r in selected]),
                "negative_tokens": sum(r["size"]["actual_tokens"] for r in selected if not r["score"]["expected"]),
                "fallback_cases": [c["id"] for c in subset if traces.get((arm,c["id"]),{}).get("fallback")],
            }
    summary["strict_changes"] = [{"id": r["id"], "lost": sorted(set(r["baseline"]["wire"]["delivered"]) - set(r["rrf"]["wire"]["delivered"])),
                                  "gained": sorted(set(r["rrf"]["wire"]["delivered"]) - set(r["baseline"]["wire"]["delivered"]))}
                                 for r in summary["per_case"] if r["baseline"]["wire"]["delivered"] != r["rrf"]["wire"]["delivered"]]
    e01 = next(r for r in summary["per_case"] if r["id"] == "V40-E01")
    summary["e01_recovered"] = e01["rrf"]["essential"].get("enumeration") is True
    summary["qualification"] = not (summary["errors"] or summary["pool_differences"]
        or summary["wire_mismatches"] or summary["policy_mismatches"]
        or not summary["e01_recovered"] or any(r["lost"] for r in summary["strict_changes"]))
    baseline.save(args.output/"summary.json", summary)
    print("RRF_REVIEW_SUMMARY "+json.dumps({k:v for k,v in summary.items() if k!="per_case"}), flush=True)
    for row in summary["per_case"]:
        if (row["id"] in {"V40-E01","V40-P03","V40-E04","V40-E05","V-M1","V-M2","V-M4","XL04"}
                or row["id"].startswith("H") or any(c["id"]==row["id"] for c in summary["strict_changes"])):
            print("RRF_REVIEW_CASE "+json.dumps(row,ensure_ascii=False),flush=True)
    return 0 if summary["qualification"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.work, args.output = args.work.absolute(), args.output.absolute()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
