"""Paired 48-case public MCP experiment: original scoring vs body/heading RRF.

The two arms keep the original budget guards and greedy batch admission.
No product change, no model, no gold passed to ranking.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess

from eval import hash_graph_compare as baseline
from eval import hash_prepared_links_compare as comparison
from eval.hash_language_preflight import build_protocol
from eval.hash_remaining_loss_audit import essential
from docmancer.docs.application.experimental_qwen_checked_pool import digest, normalized

ARMS={name:("checked-structure-v2","char4") for name in
      ("baseline","rrf-heading")}
GRAPHS={name:"parents-links-v1" for name in ARMS}
STAGES=("raw_checked","post_prune","eligible")


def receipts(args,cases,docs):
    records={}
    for arm in ARMS:
        for family,documents in docs.items():
            dest=args.output/arm/family
            questions={c["question"]:c for c in cases if c["project_group"]==family}
            active={}
            with gzip.open(dest/"pool.jsonl.gz","rt",encoding="utf-8") as f:
                for line in f:
                    event=json.loads(line)
                    case=questions.get(event.get("original_question"))
                    if case is None:
                        continue
                    ident=case["id"]
                    event_type=event["event"]
                    if event_type=="pool_manifest" and event.get("stage")=="raw_checked":
                        active[event["run_id"]]=ident
                    if event_type=="graph_fallback":
                        active.pop(event["run_id"],None)
                        continue
                    if event_type=="selector_fit_memo":
                        record=records.setdefault((arm,ident),{"stages":{},"exchanges":[]})
                        if "memo" in record:
                            raise ValueError("multiple memo receipts")
                        record["memo"]={"calls":event["calls"],"hits":event["hits"]}
                    if event["run_id"] not in active:
                        continue
                    record=records.setdefault((arm,ident),{"stages":{},"exchanges":[]})
                    if event_type=="pool_manifest" and event["stage"] in STAGES:
                        stage=event["stage"]
                        if stage in record["stages"]:
                            raise ValueError("duplicate stage")
                        if event["normalized_rows_sha256"]!=digest(normalized(event["raw_rows"])):
                            raise ValueError("row digest mismatch")
                        sources,errors,_,count=baseline.docatlas_rows(
                            json.dumps({"sources":event["raw_rows"]}),
                            args.work/family/"project",documents)
                        if errors:
                            raise ValueError(f"{arm}/{ident}/{stage}: {errors}")
                        record["stages"][stage]={
                            "rows":count,"rows_sha256":event["normalized_rows_sha256"],
                            "snapshots_sha256":event["normalized_snapshots_sha256"],
                            "score":baseline.assess(case,sources)}
                        if stage=="raw_checked" and ident=="V40-E01":
                            targets=[i for i,row in enumerate(event["raw_rows"])
                                     if "configuration file may be named" in row["snippet"]
                                     and all("eslint.config."+s in row["snippet"]
                                             for s in ("js","mjs","cjs","ts","mts","cts"))]
                            record["target_indices"]=targets
                    elif event_type=="graph_edges":
                        record["edge_digest"]=digest(event["edges"])
                    elif event_type=="rrf_initial_ranking":
                        record["rrf_initial_count"]=len(event["ranks"])
                        if ident=="V40-E01":
                            targets=set(record.get("target_indices",[]))
                            record["rrf_target_initial"]=[{"fused_ordinal":j+1,**v}
                                for j,v in enumerate(event["ranks"]) if v["group"] in targets]
                    elif event_type=="rrf_choice":
                        record["rrf_choices"]=record.get("rrf_choices",0)+1
                        if event["group"] in record.get("target_indices",[]):
                            record["rrf_target_choice"]={
                                k:event[k] for k in ("group","selected_before","pending","body_rank","heading_rank","fused")}
                            record["rrf_target_choice"]["ordinal"]=record["rrf_choices"]
                    elif event_type=="graph_decision" and any(i in record.get("target_indices",[]) for i in event["indices"]):
                        record.setdefault("target_decisions",[]).append({
                            k:event[k] for k in ("phase","decision","selected_before","indices")})
                    elif event_type=="graph_exchange_round":
                        targets=set(record.get("target_indices",[]))
                        record["exchanges"].append({
                            k:event[k] for k in ("round","objective_before","objective_after",
                                                "enumerated","positive_proposals","attempted","chosen",
                                                "selected_before","selected_after")
                        } | {"target_best_proposals":{str(i):event["best_by_root"].get(str(i)) for i in targets}})
                    elif event_type=="selection_output":
                        record["selected_indices"]=event["final_indices"]
                        sources,errors,_,count=baseline.docatlas_rows(
                            json.dumps({"sources":event["final_rows"]}),
                            args.work/family/"project",documents)
                        if errors:
                            raise ValueError(f"selection source errors: {arm}/{ident}")
                        record["selected_score"]=baseline.assess(case,sources)
                        active.pop(event["run_id"],None)
    return records


async def run(args):
    if args.work.exists() or args.output.exists():
        raise ValueError("fresh work and output required")
    args.work.mkdir(mode=0o700,parents=True)
    args.output.mkdir(parents=True)
    cases,docs=comparison.inputs()
    args.language_protocol=build_protocol(cases,docs)
    args.arms,args.acquisition_graphs=ARMS,GRAPHS
    args.trace_filename="pool.jsonl.gz"
    args.server_launcher=Path(__file__).with_name("hash_selector_heading_server.py").absolute()
    baseline.save(args.output/"manifest.json",{
        "commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=baseline.REPO,text=True).strip(),
        "arms":ARMS,"graphs":GRAPHS,"cap":baseline.CAP,
        "language_protocol":args.language_protocol,
        "cases":[{"id":c["id"],"question_sha256":baseline.sha(c["question"].encode())} for c in cases],
        "sources":{f:{p:baseline.sha(s.encode()) for p,s in d.items()} for f,d in docs.items()},
        "selector_launcher_sha256":baseline.sha(args.server_launcher.read_bytes()),
        "heading_policy_sha256":baseline.sha(Path(__file__).with_name("hash_selector_heading_policy.py").read_bytes()),
    })
    rows=await baseline.run_docatlas(args,cases,docs)
    rec=receipts(args,cases,docs)
    by_key={(r["arm"],r["id"]):r for r in rows}
    expected={(arm,c["id"]) for arm in ARMS for c in cases}
    if set(by_key)!=expected or len(rows)!=len(expected):
        raise ValueError("incomplete public comparison")
    summary={"calls":len(rows),"errors":sum(bool(r["errors"]) for r in rows),"generator_calls":0,
             "status_calls":len(ARMS)*len(docs),"arms":{},"pool_comparison":{},
             "per_case":[]}
    for arm in ARMS:
        summary["arms"][arm]={}
        for label,subset in (("frozen",[c for c in cases if not c["id"].startswith("XL")]),
                             ("constructed",[c for c in cases if c["id"].startswith("XL")])):
            scores=[by_key[(arm,c["id"])] for c in subset]
            traces=[rec.get((arm,c["id"]),{}) for c in subset]
            summary["arms"][arm][label]={
                "calls":len(scores),"positions":sum(len(r["score"]["delivered"]) for r in scores),
                "expected":sum(r["score"]["expected"] for r in scores),
                "complete":sum(r["score"]["complete"] is True for r in scores),
                "supported_cases":sum(bool(r["score"]["expected"]) for r in scores),
                "tokens":baseline.percentiles([r["size"]["actual_tokens"] for r in scores]),
                "seconds":baseline.percentiles([r["seconds"] for r in scores]),
                "negative_tokens":sum(r["size"]["actual_tokens"] for r in scores if not r["score"]["expected"]),
                "fit_calls":sum(t.get("memo",{}).get("calls",0) for t in traces),
                "fit_cache_hits":sum(t.get("memo",{}).get("hits",0) for t in traces),
                "exchanges_accepted":sum(e["chosen"] is not None for t in traces for e in t.get("exchanges",[])),
                "graph_cases":sum("selected_indices" in t for t in traces),
            }
    for arm in ("rrf-heading",):
        against="baseline"
        equality={stage:[] for stage in STAGES}
        edges=[]
        for c in cases:
            k=c["id"]
            a,b=rec.get((against,k),{}),rec.get((arm,k),{})
            for stage in STAGES:
                left,right=a.get("stages",{}).get(stage),b.get("stages",{}).get(stage)
                if left is None or right is None or left!=right:
                    equality[stage].append(k)
            if a.get("edge_digest")!=b.get("edge_digest") or a.get("edge_digest") is None:
                edges.append(k)
        summary["pool_comparison"][arm]={"against":against,"different_or_unobserved":equality,
                                         "different_or_unobserved_edges":edges}
    for case in cases:
        ident=case["id"]
        pair={}
        for arm in ARMS:
            row=by_key[(arm,ident)]
            trace=rec.get((arm,ident),{})
            if "selected_score" in trace and trace["selected_score"]!=row["score"]:
                raise ValueError(f"selection-to-wire score mismatch: {arm}/{ident}")
            dest=args.output/arm/case["project_group"]
            saved=baseline.read(dest/(ident+".json"))
            text=baseline.model_visible_text(saved["wire"],"text")
            sources,errors,_,count=baseline.docatlas_rows(text,args.work/case["project_group"]/"project",
                                                         docs[case["project_group"]])
            if errors or count!=row["visible_rows"] or baseline.assess(case,sources)!=row["score"]:
                raise ValueError("saved wire replay mismatch")
            reviewed=essential(ident,sources)
            if ident=="V40-E05":
                reviewed["jiti_requirement"] = [s for _,s in sources if "jiti" in s and "2.2.0" in s and "Node.js" in s]
                reviewed["node_native_alternative"] = [s for _,s in sources if "22.13.0" in s and "Node.js" in s]
            # Only compact literal audit indicators in the summary, the
            # original wire and checked rows remain in the artifact.
            essential_receipt={k:bool(v) if isinstance(v,list) else v for k,v in reviewed.items()}
            pair[arm]={"wire":row["score"],"tokens":row["size"]["actual_tokens"],
                       "visible_rows":count,"essential":essential_receipt,
                       "trace":trace}
        record={"id":ident,**pair}
        summary["per_case"].append(record)
    baseline.save(args.output/"summary.json",summary)
    print("HEADING_RRF_SUMMARY "+json.dumps({k:v for k,v in summary.items() if k!="per_case"}),flush=True)
    for case in summary["per_case"]:
        base=case["baseline"]["wire"]["delivered"]
        if (case["id"] in {"V40-E01","V40-P03","V40-E04","V40-E05","V-M1","V-M2","V-M4","XL04"}
                or any(case[a]["wire"]["delivered"]!=base for a in ARMS)):
            print("HEADING_RRF_CASE "+json.dumps(case,ensure_ascii=False),flush=True)
    # Only ranking changed: every pool and edge digest must match.
    isolated=all(not any(summary["pool_comparison"][arm]["different_or_unobserved"].values())
                 and not summary["pool_comparison"][arm]["different_or_unobserved_edges"]
                 for arm in ("rrf-heading",))
    return 0 if not summary["errors"] and isolated else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    args.work,args.output=args.work.absolute(),args.output.absolute()
    return asyncio.run(run(args))


if __name__=="__main__":
    raise SystemExit(main())
