"""Post-run diagnostic of exact saved public replies and E01 decisions; no MCP."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess

from eval import hash_graph_compare as baseline
from eval.hash_prepared_links_compare import ARMS, GRAPHS, inputs

FILES = tuple("eslint.config." + suffix for suffix in ("js", "mjs", "cjs", "ts", "mts", "cts"))
P03 = ("prefixed by `POETRY_`", "uppercase", "dots and dashes replaced by underscore")
E04_IGNORES = ("**/node_modules/", ".git/")
E04_PATTERNS = ("**/*.js", "**/*.cjs", "**/*.mjs")


def evidence(sources, needles, qualifier):
    return [{"path": p, "text": s} for p, s in sources
            if qualifier in s and all(n in s for n in needles)]


def essential(case_id, sources):
    if case_id == "V40-P03":
        return {"rule": evidence(sources, P03, "environment variables")}
    if case_id == "V40-E04":
        return {"ignored": evidence(sources, E04_IGNORES, "default"),
                "patterns": evidence(sources, E04_PATTERNS, "By default")}
    if case_id == "V40-E01":
        return {"enumeration": evidence(sources, FILES, "configuration file may be named"),
                "literal_names": {n: any(n in text for _, text in sources) for n in FILES}}
    return {}


def decision_audit(root, arm, case, docs):
    family = case["project_group"]
    trace = root / arm / family / "pool.jsonl.gz"
    relevant = []
    with gzip.open(trace, "rt", encoding="utf-8") as f:
        for line in f:
            event = json.loads(line)
            if event.get("original_question") == case["question"]:
                relevant.append(event)
    raw = next(e for e in relevant if e["event"] == "pool_manifest"
               and e["stage"] == "raw_checked" and e.get("graph_mode") == "checked-structure-v2")
    targets = []
    for i, row in enumerate(raw["raw_rows"]):
        if "configuration file may be named" in row["snippet"] and all(n in row["snippet"] for n in FILES):
            targets.append((i, row))
    if not targets:
        raise ValueError(f"{arm}: E01 complete list absent from checked pool")
    results = []
    for i, row in targets:
        path = row["path_or_url"]
        native_ranks = []
        acquired_ranks = []
        for event in relevant:
            if event["event"] != "acquisition_inventory":
                continue
            for stage, ranks in (("native_top", native_ranks), ("acquired", acquired_ranks)):
                for rank, record in enumerate(event[stage], 1):
                    p = record["path"]
                    if (p in docs and (p == path or path.endswith("/" + p))
                            and row["snippet"] in docs[p][record["start"]:record["end"]]):
                        ranks.append(rank)
        decisions = [e for e in relevant if e["event"] == "graph_decision"
                     and e.get("run_id") == raw["run_id"] and i in e.get("indices", [])]
        selected = next(e for e in relevant if e["event"] == "selection_output"
                        and e.get("run_id") == raw["run_id"])
        results.append({"checked_index_zero_based": i, "path": path,
                        "line_start": row.get("line_start"), "line_end": row.get("line_end"),
                        "native_ranks_one_based": native_ranks, "acquired_ranks_one_based": acquired_ranks,
                        "decisions": dict(Counter(e["decision"] for e in decisions)),
                        "examples": [{"phase": e.get("phase"), "decision": e.get("decision"),
                                      "selected_before": e.get("selected_before"),
                                      "trial_indices": e.get("indices")}
                                     for e in decisions[:8]],
                        "selected": i in selected["final_indices"],
                        "selected_count": len(selected["final_indices"])})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = baseline.read(args.comparison / "manifest.json")
    subprocess.run(["git", "diff", "--exit-code", manifest["commit"], "HEAD", "--", "docmancer"],
                   cwd=baseline.REPO, check=True)
    cases, docs = inputs()
    expected_sources = {f: {p: baseline.sha(s.encode()) for p, s in d.items()} for f, d in docs.items()}
    expected_cases = [{"id": c["id"], "question_sha256": baseline.sha(c["question"].encode())} for c in cases]
    if manifest["sources"] != expected_sources or manifest["cases"] != expected_cases or manifest["graphs"] != GRAPHS:
        raise ValueError("saved inputs mismatch")
    receipts = {}
    calls = 0
    for arm in ARMS:
        receipts[arm] = {}
        for case in cases:
            family, ident = case["project_group"], case["id"]
            dest = args.comparison / arm / family
            saved = baseline.read(dest / (ident + ".json"))
            row = baseline.read(dest / (ident + ".score.json"))
            if saved["tool"] != "get_docs_context" or saved["request"]["question"] != case["question"]:
                raise ValueError("request mismatch")
            text = baseline.model_visible_text(saved["wire"], "text")
            sources, errors, _, count = baseline.docatlas_rows(text, args.work / family / "project", docs[family])
            if (errors or row["errors"] or row["score"] != baseline.assess(case, sources)
                    or row["visible_rows"] != count or row["size"] != baseline.cost(text)):
                raise ValueError(f"saved public result mismatch: {arm}/{ident}")
            calls += 1
            if ident in {"V40-P03", "V40-E04", "V40-E01"}:
                result = {"strict": row["score"], "essential": essential(ident, sources),
                          "tokens": row["size"]["actual_tokens"]}
                if ident == "V40-E01":
                    result["decision_audit"] = decision_audit(args.comparison, arm, case, docs[family])
                receipts[arm][ident] = result
    summary = {"saved_calls_verified": calls, "new_product_calls": 0, "cases": receipts,
               "notes": "Post-run literal diagnostic only; strict frozen gold unchanged."}
    baseline.save(args.output, summary)
    print("LOSS_AUDIT " + json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
