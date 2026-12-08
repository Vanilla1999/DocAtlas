"""Forensic analysis of existing language-corrected HASH selector traces.

Read only the saved public-call evidence; no product calls and no alternative
selection presented as a measured result. Reconstruct the E01 priority
exactly for its single authoritative query and verify every greedy seed choice.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
import math
from pathlib import Path
import statistics
import subprocess

from eval import hash_graph_compare as baseline
from eval.hash_prepared_links_compare import inputs
from docmancer.retrieval.lexical_terms import character_ngrams, lexical_terms, explicit_source_locators
from docmancer.docs.application.projection_tokenizer import projection_token_count

ARM = "parents-links"
FILES = tuple("eslint.config." + s for s in ("js", "mjs", "cjs", "ts", "mts", "cts"))


def exact_overlap(rows, docs):
    """Repeated source bytes, not inferred semantic duplication."""
    spans = defaultdict(list)
    total = unique = ambiguous = 0
    for row in rows:
        path = row["path_or_url"]
        raw = docs[path]
        lines = raw.splitlines(keepends=True)
        a = sum(len(s) for s in lines[:row["line_start"]-1])
        b = sum(len(s) for s in lines[:row["line_end"]])
        snippet = row["snippet"]
        start = raw.find(snippet, a, b)
        if start < 0:
            raise ValueError(f"source mismatch {path}")
        total += len(snippet.encode())
        if raw.find(snippet, start + 1, b) >= 0:
            ambiguous += 1
            continue
        spans[path].append((start, start+len(snippet)))
    for path, intervals in spans.items():
        merged = []
        for a,b in sorted(intervals):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(b,merged[-1][1]))
            else:
                merged.append((a,b))
        unique += sum(len(docs[path][a:b].encode()) for a,b in merged)
    return {"body_bytes": total, "unique_source_bytes": unique if not ambiguous else None,
            "repeated_source_bytes": total-unique if not ambiguous else None,
            "ambiguous_rows": ambiguous}


def feature_math(rows, question, tokenize):
    features = [frozenset(tokenize(row["snippet"])) for row in rows]
    frequency = Counter(t for terms in features for t in terms)
    query = frozenset(tokenize(question))
    weights = {t: math.log1p((len(rows)-frequency[t]+.5)/(frequency[t]+.5)) for t in query}
    total = sum(weights[t] for t in sorted(query))
    matched = [f & query for f in features]
    def score(i, covered=frozenset()):
        return sum(weights[t] for t in sorted(matched[i]-covered))/total if total else 0.
    return query, weights, total, matched, score, frequency


def audit_e01(case, item):
    raw, eligible, out = item["raw"], item["eligible"], item["out"]
    rows = raw["raw_rows"]
    question = case["question"]
    if explicit_source_locators(question) or eligible["seed_terms"] != "char4":
        raise ValueError("unexpected E01 scoring contract")
    query, weights, total, matched, score, freq = feature_math(rows, question, character_ngrams)
    costs = [max(1,len(json.dumps(row,ensure_ascii=False).encode("utf-8"))) for row in rows]
    target, = [i for i,r in enumerate(rows) if "configuration file may be named" in r["snippet"]
               and all(n in r["snippet"] for n in FILES)]
    pending = set(eligible["seed_groups"])
    if target not in pending:
        raise ValueError("E01 target is not a lexical seed")
    def priority(i, covered):
        return ((score(i)+score(i,covered))/math.sqrt(costs[i]), score(i), -i)
    initial = sorted(pending,key=lambda i:priority(i,set()),reverse=True)
    selected, selected_set, covered = [], set(), set()
    order, accepted, target_decisions = [], [], []
    target_at = None
    repeats = Counter()
    budget = reference = False
    edges = defaultdict(set)
    for edge in item["edges"]:
        if edge["kind"] == "section_reference":
            edges[edge["origin"]].add(edge["target"])
    for event in item["decisions"]:
        indices = tuple(event["indices"])
        if event["selected_before"] != len(selected):
            raise ValueError("selection trace prefix mismatch")
        if event["phase"] == "explicit_bundle":
            pending -= selected_set
            seed = max(pending,key=lambda i:priority(i,covered))
            if indices[0] != seed:
                raise ValueError(f"priority replay mismatch at seed {len(order)+1}: {seed} != {indices[0]}")
            pending.remove(seed)
            order.append(seed)
            if seed == target:
                target_at = {"greedy_seed_ordinal":len(order), "rows_already_selected":len(selected),
                             "relevance":score(target), "new_coverage":score(target,covered),
                             "priority":priority(target,covered)[0],
                             "covered_query_features":len(covered),
                             "query_feature_mass_already_covered":sum(weights[t] for t in sorted(covered))/total}
        # Only count identical observable trial input state, not byte-identical
        # packet hashes. Exact payload hashes are measured by the live audit.
        repeats[(tuple(selected),indices,budget,reference)] += 1
        decision = event["decision"]
        if target in indices:
            target_decisions.append({"phase":event["phase"], "decision":decision,
                                     "selected_before":len(selected),"indices":list(indices)})
        if decision in {"wire_budget","text_lower_bound"}:
            budget = True
        if decision == "reference_limit":
            reference = True
        if decision == "selected":
            for i in indices:
                row = rows[i]
                accepted.append({"index":i,"section":row.get("section"),"path":row["path_or_url"],
                                 "lines":[row["line_start"],row["line_end"]],
                                 "snippet_preview":row["snippet"][:160],
                                 "relevance":score(i),"new_coverage":score(i,covered),
                                 "new_features":len(matched[i]-covered),
                                 "raw_json_bytes":costs[i],
                                 "snippet_tokens":projection_token_count(row["snippet"].encode()),
                                 "explicit_bundle":event["phase"]=="explicit_bundle" and len(indices)>1,
                                 "accepted_batch_size":len(indices)})
                selected.append(i)
                selected_set.add(i)
                covered.update(matched[i])
    if selected != out["greedy_indices"] or target_at is None:
        raise ValueError("complete greedy replay mismatch")
    wquery, ww, wtotal, wm, ws, wf = feature_math(rows,question,lexical_terms)
    word_ranks = sorted(eligible["seed_groups"],key=lambda i:(2*ws(i)/math.sqrt(costs[i]),ws(i),-i),reverse=True)
    return {
        "checked_rows":len(rows),"seed_groups":len(eligible["seed_groups"]),
        "eligible_rows":eligible["row_count"],"target_index":target,
        "target_snippet":rows[target]["snippet"],"target_path":rows[target]["path_or_url"],
        "char4_score":score(target),"char4_initial_priority_rank":initial.index(target)+1,
        "word_score_same_seed_pool":ws(target),"word_initial_priority_rank_same_seed_pool":word_ranks.index(target)+1,
        "query_words":[{"word":w,"idf":ww[w],"df":wf[w],"target_matches":w in wm[target]} for w in sorted(wquery)],
        "char4_features":len(query),"target_char4_features":len(matched[target]),
        "target_char4_matched":sorted(matched[target]),
        "target_raw_json_bytes":costs[target],
        "target_snippet_tokens":projection_token_count(rows[target]["snippet"].encode()),
        "target_at_rejection":target_at,"target_decisions":target_decisions,
        "target_explicit_neighbors":sorted(edges[target]),
        "verified_seed_choices":len(order),"accepted":accepted,
        "zero_new_feature_selected_rows":sum(r["new_features"]==0 for r in accepted),
        "final_feature_mass":sum(weights[t] for t in sorted(covered))/total,
        "greedy_rows":len(selected),"final_rows":len(out["final_indices"]),
        "attempts":len(item["decisions"]),
        "repeated_trial_states":sum(n-1 for n in repeats.values()),
        "decisions":dict(Counter(e["decision"] for e in item["decisions"])),
    }


def audit_family(root,family,documents,cases):
    saved = root / ARM / family
    by_question = {c["question"]:c for c in cases}
    active = {}
    finished = {}
    with gzip.open(saved/"pool.jsonl.gz","rt",encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            event=e["event"]
            if e.get("original_question") not in by_question:
                continue
            key=e["run_id"]
            if event=="pool_manifest" and e.get("stage")=="raw_checked" and e.get("graph_mode")=="checked-structure-v2":
                active[key]={"raw":{k:e[k] for k in ("raw_rows","row_count","original_question")},
                             "decisions":[],"edges":[]}
            if key not in active:
                continue
            item=active[key]
            if event=="graph_fallback":
                active.pop(key)
            elif event=="graph_edges":
                item["edges"]=e["edges"]
            elif event=="pool_manifest" and e.get("stage")=="eligible":
                item["eligible"]={k:e[k] for k in ("raw_indices","seed_groups","row_count","seed_terms")}
            elif event=="graph_decision":
                item["decisions"].append(e)
            elif event=="selection_output":
                item["out"]=e
                ident=by_question[e["original_question"]]["id"]
                if ident in finished:
                    raise ValueError(f"multiple graph selections for {ident}")
                finished[ident]=active.pop(key)
    records=[]
    e01=None
    for case in cases:
        ident=case["id"]
        score=baseline.read(saved/(ident+".score.json"))
        if ident not in finished:
            records.append({"id":ident,"graph_selected":False,"expected":score["score"]["expected"],
                            "tokens":score["size"]["actual_tokens"]})
            continue
        item=finished[ident]
        rows=item["raw"]["raw_rows"]
        final=item["out"]["final_indices"]
        final_rows=[rows[i] for i in final]
        # Verify the graph's final selected rows against the actual wire outcome.
        wire=baseline.read(saved/(ident+".json"))
        text=baseline.model_visible_text(wire["wire"],"text")
        sources, errors, _, count=baseline.docatlas_rows(text,Path(wire["request"]["project_path"]),documents)
        if errors or count!=len(final) or baseline.assess(case,sources)!=score["score"]:
            raise ValueError(f"wire score/selection mismatch {ident}: {errors}")
        decisions=item["decisions"]
        selected=[]
        repeated=Counter()
        budget=reference=False
        for e in decisions:
            indices=tuple(e["indices"])
            repeated[(tuple(selected),indices,budget,reference)]+=1
            if e["decision"]=="selected":
                selected.extend(indices)
            if e["decision"] in {"wire_budget","text_lower_bound"}:
                budget=True
            if e["decision"]=="reference_limit":
                reference=True
        if selected!=item["out"]["greedy_indices"]:
            raise ValueError(f"greedy decision replay mismatch {ident}")
        record={"id":ident,"graph_selected":True,"expected":score["score"]["expected"],
                "tokens":score["size"]["actual_tokens"],"rows":len(final),
                "attempts":len(decisions),"repeated_trial_states":sum(n-1 for n in repeated.values()),
                "decisions":dict(Counter(e["decision"] for e in decisions)),
                "retracted_rows":len(selected)-len(final),
                "body_overlap":exact_overlap(final_rows,documents)}
        # Single-query lexical feature accounting only. Translated cases
        # have a separate query lane and are not flattened into one query.
        if (score["selection"]["query_count"]==1 and item["eligible"]["seed_terms"]=="char4"
                and not explicit_source_locators(case["question"])):
            query,weights,total,matched,rel,_=feature_math(rows,case["question"],character_ngrams)
            covered=set()
            zero=0
            for i in final:
                zero+=int(not (matched[i]-covered))
                covered.update(matched[i])
            record["features"]={"query_features":len(query),"covered":len(covered),
                                "mass":sum(weights[t] for t in sorted(covered))/total if total else 0.,
                                "zero_new_rows":zero}
        records.append(record)
        if ident=="V40-E01":
            e01=audit_e01(case,item)
    return records,e01


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    manifest=baseline.read(args.comparison/"manifest.json")
    subprocess.run(["git","diff","--exit-code",manifest["commit"],"HEAD","--","docmancer"],cwd=baseline.REPO,check=True)
    cases,docs=inputs()
    if not manifest.get("language_protocol"):
        raise ValueError("corrected language protocol required")
    if manifest["sources"]!={f:{p:baseline.sha(s.encode()) for p,s in d.items()} for f,d in docs.items()}:
        raise ValueError("frozen sources mismatch")
    records=[]; e01=None
    for family,documents in docs.items():
        subset=[c for c in cases if c["project_group"]==family]
        part,target=audit_family(args.comparison,family,documents,subset)
        records.extend(part)
        if target is not None:e01=target
    if len(records)!=48 or e01 is None:
        raise ValueError("incomplete forensics")
    graphs=[r for r in records if r["graph_selected"]]
    features=[r for r in graphs if "features" in r]
    overlap=[r for r in graphs if r["body_overlap"]["repeated_source_bytes"] is not None]
    summary={"cases":len(records),"graph_selected_cases":len(graphs),
             "fallback_cases":[r["id"] for r in records if not r["graph_selected"]],
             "attempts":sum(r["attempts"] for r in graphs),
             "repeated_trial_states":sum(r["repeated_trial_states"] for r in graphs),
             "decision_counts":dict(sum((Counter(r["decisions"]) for r in graphs),Counter())),
             "retracted_rows":sum(r["retracted_rows"] for r in graphs),
             "single_query_feature_cases":len(features),
             "selected_rows_feature_cases":sum(r["rows"] for r in features),
             "zero_new_query_feature_rows":sum(r["features"]["zero_new_rows"] for r in features),
             "source_overlap_cases":len(overlap),
             "body_bytes":sum(r["body_overlap"]["body_bytes"] for r in overlap),
             "repeated_source_bytes":sum(r["body_overlap"]["repeated_source_bytes"] for r in overlap),
             "e01":e01,"new_product_calls":0,"new_generator_calls":0}
    baseline.save(args.output,{"summary":summary,"cases":records})
    print("SELECTOR_FORENSICS "+json.dumps(summary,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
