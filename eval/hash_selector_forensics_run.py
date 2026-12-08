"""Two targeted E01 installed public MCP calls, same prepared store.

Use the corrected SKILL language protocol, unchanged question/source bytes,
and identical graph and scoring settings. Only the guard-order ablation
differs. Reprice the captured real target trials offline; no gold used by
retrieval or selection, no additional context calls.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from eval import hash_graph_compare as baseline
from eval.hash_prepared_links_compare import inputs
from eval.hash_language_preflight import build_protocol,declare_catalog,preflight,request_for
from eval.evidence_quality_v2.runtime import write_project
from docmancer.docs.application.project_docs_member_transaction import catalog_entry_hash
from docmancer.docs.project_docs_catalog import read_project_docs_catalog

FILES=tuple("eslint.config."+s for s in ("js","mjs","cjs","ts","mts","cts"))


def trace_digest(path):
    raw=None
    with gzip.open(path,"rt",encoding="utf-8") as f:
        for line in f:
            e=json.loads(line)
            if e["event"]=="pool_manifest" and e.get("stage")=="raw_checked" and e.get("graph_mode")=="checked-structure-v2":
                if raw is not None:raise ValueError("multiple raw checked pools")
                raw=e
    if raw is None:raise ValueError("missing graph pool")
    return {"rows":raw["row_count"],"rows_sha256":raw["normalized_rows_sha256"],
            "snapshots_sha256":raw["normalized_snapshots_sha256"]}


def price_trials(dest):
    from docmancer.docs.application import standalone_text_view as standalone
    from docmancer.docs.application import context_assembly as assembly
    from docmancer.docs.application import model_context_view as model
    with gzip.open(dest/"fit-ledger.jsonl.gz","rt",encoding="utf-8") as f:
        ledger=[json.loads(line) for line in f]
    hashes=Counter(r["packet_sha256"] for r in ledger)
    prices=[]
    trials=dest/"target-trials.jsonl.gz"
    if trials.exists():
        with gzip.open(trials,"rt",encoding="utf-8") as f:
            for line in f:
                captured=json.loads(line)
                packet=captured["packet"]
                receipt=captured["receipt"]
                if baseline.sha(model.canonical(packet).encode())!=receipt["packet_sha256"]:
                    raise ValueError("trial packet hash mismatch")
                # Diagnostic rendering at a larger ceiling only to expose the
                # actual intermediate representations. Compare their sizes
                # against 3000, never deliver a larger packet to the caller.
                with patch.dict(os.environ,{"DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS":"12000",
                    "DOCATLAS_CONTEXT_ASSEMBLY":"literal","DOCATLAS_CONTEXT_COMPRESSION":"off",
                    "DOCATLAS_EXPERIMENT_MINIMAL_CONTEXT":"0"}):
                    literal=standalone.render_standalone_text(packet)
                    view=model.encode_model_result(packet)
                    if literal.text is None or view is None:
                        raise ValueError(f"cannot price captured trial: {literal.reason_code}")
                    assembled=assembly.assemble_context(literal.text,policy="adaptive")
                    decoded=assembly.decode_context(json.loads(assembled))
                    original=json.loads(literal.text)
                    if json.loads(assembled)["context_format"]=="docatlas.assembled-compact.v1":
                        for row in original["sources"]:row.pop("source_uri",None)
                    if model.canonical(decoded)!=model.canonical(original):
                        raise ValueError("assembly changed evidence")
                    prices.append({**receipt,"model_view":baseline.cost(model.canonical(view[0])),
                                   "standalone_literal":baseline.cost(literal.text),
                                   "assembled":baseline.cost(assembled),
                                   "assembled_format":json.loads(assembled)["context_format"],
                                   "preserves_all_non_uri_fields":True,
                                   "fits_3000_after_assembly":baseline.cost(assembled)["conservative_tokens"]<=3000})
    return {"fit_calls":len(ledger),"distinct_packet_hashes":len(hashes),
            "repeated_exact_packet_calls":len(ledger)-len(hashes),
            "accepted_fit_calls":sum(r["fit"] for r in ledger),
            "target_trials":prices}


async def run(args):
    cases,docs=inputs()
    protocol=build_protocol(cases,docs)
    case=next(c for c in cases if c["id"]=="V40-E01")
    documents=docs[case["project_group"]]
    args.work.mkdir(mode=0o700,parents=True)
    args.output.mkdir(parents=True)
    project=args.work/"project"
    write_project(project,documents)
    catalog=project/"docatlas.project-docs.yaml"
    declare_catalog(catalog,protocol["source_languages"]["eslint"])
    env=baseline.host_env(args.work)
    env.update(PYTHONNOUSERSITE="1",DOCATLAS_OFFLINE="1",DOCATLAS_AUTO_VECTORS="0",
               DOCATLAS_MCP_ADMIN_TOOLS="0",DOCATLAS_MCP_ADVANCED_TOOLS="0",
               DOCATLAS_REGISTRY_API_URL="http://127.0.0.1:1",NO_PROXY="*",
               DOCATLAS_CONTEXT_COMPRESSION="off",DOCATLAS_MCP_TEXT_FALLBACK="1",
               DOCATLAS_MCP_COMPACT_TEXT="1",DOCATLAS_TRACE="0",
               DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS="3000",DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS="3000",
               DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH="checked-structure-v2",
               DOCATLAS_EXPERIMENT_JOINT_TERMS="char4",DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH="parents-links-v1")
    storage=Path(env["DOCATLAS_HOME"])/"mcp-members/members.db"
    mutation=dict(operation="sync_project_docs",confirm=True,storage_path=str(storage),
                  expected_generation_id=None,catalog_sha256=baseline.sha(catalog.read_bytes()),
                  documents=[dict(path=e.path,content_sha256=baseline.sha((project/e.path).read_bytes()),
                                  catalog_entry_hash=catalog_entry_hash(e))
                             for e in read_project_docs_catalog(project).entries])
    before=before_files=None
    results={}
    for mode in ("baseline","late-cost"):
        dest=args.output/mode
        dest.mkdir()
        server_env=dict(env,SELECTOR_FORENSICS_OUTPUT=str(dest),
                        DOCATLAS_EXPERIMENT_PAIRED_TRACE=str(dest/"pool.jsonl.gz"))
        baseline.save(dest/"profile.json",{k:v for k,v in server_env.items() if k.startswith("DOCATLAS_")})
        params=StdioServerParameters(command=sys.executable,
                    args=[str(Path(__file__).with_name("hash_selector_forensics_server.py")),mode],
                    env=server_env,cwd=str(args.work))
        with (dest/"stderr.log").open("w") as stderr:
            async with stdio_client(params,errlog=stderr) as streams:
                async with ClientSession(*streams) as session:
                    await asyncio.wait_for(session.initialize(),60)
                    if before is None:
                        prepared,wire,_=await baseline.call(session,"prepare_docs",
                            dict(action="sync_project_docs",project_path=str(project),mutation=mutation),
                            dest/"prepare.json")
                        payload=wire.get("structuredContent") or json.loads(prepared.content[0].text)
                        if prepared.isError or payload.get("status")!="success":
                            raise RuntimeError(payload)
                        baseline.save(args.output/"snapshots.json",baseline.snapshots(
                            {"storage_path":str(storage),"generation_id":payload["metrics"]["generation_id"]},
                            project,documents))
                        before,before_files=baseline.database(storage),baseline.files(project)
                    status=await preflight(baseline.call,session,project,catalog,dest,protocol["source_languages"]["eslint"])
                    req=request_for(case,project,status,protocol)
                    result,wire,seconds=await baseline.call(session,"get_docs_context",req,dest/"E01.json")
                    text=baseline.model_visible_text(wire,"text")
                    sources,errors,selection,count=baseline.docatlas_rows(text,project,documents)
                    size=baseline.cost(text)
                    if errors or result.isError or size["conservative_tokens"]>3000:
                        raise ValueError(f"invalid public reply: {mode}: {errors}")
                    results[mode]={"score":baseline.assess(case,sources),"visible_rows":count,"tokens":size,
                                   "selection":selection,"literal_names":{n:any(n in s for _,s in sources) for n in FILES},
                                   "enumeration":any("configuration file may be named" in s and all(n in s for n in FILES) for _,s in sources),
                                   "seconds_instrumented":seconds}
        if baseline.database(storage)!=before or baseline.files(project)!=before_files:
            raise ValueError("read mutated source or store")
        results[mode]["pool"]=trace_digest(dest/"pool.jsonl.gz")
        results[mode]["pricing"]=price_trials(dest)
    if results["baseline"]["pool"]!=results["late-cost"]["pool"]:
        raise ValueError("guard-only intervention changed checked pool")
    summary={"public_context_calls":2,"public_status_calls":2,"public_prepare_calls":1,
             "same_raw_checked_pool_and_snapshot":True,"read_only":True,"generator_calls":0,
             "results":results}
    baseline.save(args.output/"summary.json",summary)
    print("SELECTOR_PRICE_ABLATION "+json.dumps(summary,ensure_ascii=False),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    args.work,args.output=args.work.absolute(),args.output.absolute()
    return asyncio.run(run(args))


if __name__=="__main__":
    main()
