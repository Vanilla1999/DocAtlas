"""Offline replay of the corrected SKILL benchmark; no MCP or model calls."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from eval import hash_graph_compare as baseline
from eval.hash_language_preflight import build_protocol
from eval.hash_prepared_links_compare import ARMS, GRAPHS, STAGES, inputs, phase_receipts
from eval.hash_remaining_loss_audit import decision_audit, essential


def verify_status(root, arm, family, docs):
    dest = root / arm / family
    saved = baseline.read(dest / "language-status.json")
    prep = baseline.read(root / next(iter(ARMS)) / family / "prepare.json")
    request = saved["request"]
    wire = saved["wire"]
    payload = wire.get("structuredContent") or json.loads(wire["content"][0]["text"])
    language = payload.get("documentation_language") or {}
    if (saved["tool"] != "docs_status" or request.get("action") != "project"
            or request.get("include_language") is not True
            or request.get("project_path") != prep["request"]["project_path"]
            or wire.get("isError") or language.get("status") != "declared"
            or language.get("languages") != ["en"] or language.get("scope") != "project"
            or language.get("source_count") != len(docs) or language.get("unknown_sources") != 0
            or language.get("catalog_sha256") != prep["request"]["mutation"]["catalog_sha256"]):
        raise ValueError(f"saved language status mismatch: {arm}/{family}")
    return request["project_path"], language


def replay(root, work, cases, docs, protocol, *, raw_control):
    settings = SimpleNamespace(output=root, work=work, language_protocol=protocol,
                               raw_language_control=raw_control)
    phases = phase_receipts(settings, cases, docs)
    rows = {}
    diagnostics = {}
    statuses = 0
    for arm in ARMS:
        diagnostics[arm] = {}
        for family, documents in docs.items():
            dest = root / arm / family
            project_path, language = verify_status(root, arm, family, documents)
            statuses += 1
            for case in cases:
                if case["project_group"] != family:
                    continue
                ident = case["id"]
                saved = baseline.read(dest / (ident + ".json"))
                row = baseline.read(dest / (ident + ".score.json"))
                expected = {"project_path": project_path, "scope": "project",
                            "question": case["question"]}
                translation = None if raw_control else protocol["translations"].get(ident)
                if translation:
                    expected["search_question"] = translation
                expected_language = {
                    "question_language": protocol["question_languages"][ident],
                    "declared_languages": language["languages"],
                    "search_question_sha256": baseline.sha(translation.encode()) if translation else None,
                    "raw_control": raw_control,
                }
                if (saved["tool"] != "get_docs_context" or saved["request"] != expected
                        or saved["wire"].get("isError") or row["arm"] != arm or row["id"] != ident
                        or row.get("language_protocol") != expected_language):
                    raise ValueError(f"saved query protocol mismatch: {arm}/{ident}")
                text = baseline.model_visible_text(saved["wire"], "text")
                sources, errors, _, count = baseline.docatlas_rows(
                    text, work / family / "project", documents)
                score = baseline.assess(case, sources)
                size = baseline.cost(text)
                if (errors or row["errors"] or row["score"] != score
                        or row["visible_rows"] != count or row["size"] != size
                        or size["conservative_tokens"] > baseline.CAP):
                    raise ValueError(f"saved public result mismatch: {arm}/{ident}")
                observed = phases[(arm, ident)]
                if any(stage not in observed for stage in ("native_top", "acquired")):
                    raise ValueError(f"missing acquisition receipt: {arm}/{ident}")
                if count and any(stage not in observed for stage in STAGES[:-1]):
                    raise ValueError(f"missing nonempty phase receipt: {arm}/{ident}")
                rows[(arm, ident)] = {"wire": score, "phases": observed, "tokens": size["actual_tokens"]}
                if ident in {"V40-P03", "V40-E04", "V40-E01"}:
                    receipt = {"strict": score, "essential": essential(ident, sources),
                               "tokens": size["actual_tokens"]}
                    if ident == "V40-E01":
                        receipt["decision_audit"] = decision_audit(root, arm, case, documents)
                    diagnostics[arm][ident] = receipt
                if ident in {"V-M1", "V-M4"}:
                    diagnostics[arm][ident] = {
                        "score": score, "visible_rows": count, "tokens": size["actual_tokens"],
                        "native_top": observed["native_top"], "acquired": observed["acquired"],
                        "answerability_claim": None,
                    }
    return rows, diagnostics, statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = baseline.read(args.comparison / "manifest.json")
    saved_summary = baseline.read(args.comparison / "summary.json")
    subprocess.run(["git", "diff", "--exit-code", manifest["commit"], "HEAD", "--", "docmancer"],
                   cwd=baseline.REPO, check=True)
    cases, docs = inputs()
    protocol = build_protocol(cases, docs)
    source_hashes = {family: {path: baseline.sha(s.encode()) for path, s in sources.items()}
                     for family, sources in docs.items()}
    case_hashes = [{"id": c["id"], "question_sha256": baseline.sha(c["question"].encode())} for c in cases]
    if (manifest["sources"] != source_hashes or manifest["cases"] != case_hashes
            or manifest["graphs"] != GRAPHS or manifest["cap"] != baseline.CAP
            or manifest["language_protocol"] != protocol
            or manifest["arms"] != {arm: list(v) for arm, v in ARMS.items()}):
        raise ValueError("saved comparison manifest mismatch")
    rows, diagnostics, statuses = replay(args.comparison, args.work, cases, docs, protocol, raw_control=False)
    if len(rows) != len(ARMS)*len(cases):
        raise ValueError("incomplete corrected comparison")
    for case in saved_summary["per_case"]:
        for arm in ARMS:
            key = arm, case["id"]
            expected = {k: case[arm][k] for k in ("wire", "phases", "tokens")}
            if rows[key] != expected:
                raise ValueError(f"phase/wire replay mismatch: {key}")
    control_cases = [case for case in cases if case["id"] in protocol["translations"]]
    raw, raw_diagnostics, raw_statuses = replay(
        args.comparison / "raw-control", args.work / "raw-control", control_cases,
        {"meridian": docs["meridian"]}, protocol, raw_control=True)
    if len(raw) != len(ARMS)*len(control_cases):
        raise ValueError("incomplete untranslated control")
    for case in saved_summary["raw_language_control"]["cases"]:
        key = case["arm"], case["id"]
        if raw[key] != {k: case[k] for k in ("wire", "phases", "tokens")}:
            raise ValueError(f"control replay mismatch: {key}")
    totals = {}
    for arm in ARMS:
        frozen = [c for c in cases if not c["id"].startswith("XL")]
        subset = [rows[(arm, c["id"])] for c in frozen]
        strict = sum(len(r["wire"]["delivered"]) for r in subset)
        complete = sum(r["wire"]["complete"] is True for r in subset)
        count = sum(r["wire"]["expected"] for r in subset)
        reviewed = diagnostics[arm]
        p03 = bool(reviewed["V40-P03"]["essential"]["rule"])
        e04 = all(bool(reviewed["V40-E04"]["essential"][k]) for k in ("ignored", "patterns"))
        adjustments = [ident for ident, present in (("V40-P03", p03), ("V40-E04", e04))
                       if present and not reviewed[ident]["strict"]["complete"]]
        totals[arm] = {"strict_positions": strict, "expected_positions": count,
                       "strict_complete_cases": complete,
                       "diagnostic_positions": strict + len(adjustments),
                       "diagnostic_complete_cases": complete + len(adjustments),
                       "post_run_adjustments": adjustments,
                       "phase_totals": {stage: sum(len(r["phases"][stage]["score"]["delivered"])
                                                   for r in subset if stage in r["phases"])
                                        for stage in STAGES[:-1]}}
        # Never count the no-answer case as a successful answer merely because
        # context is nonempty or empty. No generator participated.
    receipt = {"corrected_replies_verified": len(rows), "raw_controls_verified": len(raw),
               "status_replies_verified": statuses + raw_statuses, "new_product_calls": 0,
               "new_generator_calls": 0, "totals": totals, "diagnostics": diagnostics,
               "raw_diagnostics": raw_diagnostics,
               "notes": "Frozen strict evaluator unchanged; supplementary known-case literal audit."}
    baseline.save(args.output, receipt)
    print("LANGUAGE_LOSS_AUDIT " + json.dumps(receipt, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
