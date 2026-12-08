"""Real MCP body/heading RRF study; only greedy priority is changed.

Identical original fit guards, graph, acquisition, pruning, source validation,
exact packet memo and finalizer in both arms. No product file changes.
"""
from __future__ import annotations

import inspect
import json
import sys
from contextvars import ContextVar

from docmancer.docs.application import context_assembly as assembly
from docmancer.docs.application import joint_context_selection as joint
from docmancer.docs.application import model_context_view as model
from docmancer.docs.application import standalone_text_view as standalone

MODE=sys.argv[1]
from docmancer.docs.application import checked_evidence_graph as graph
from docmancer.docs.application.experimental_qwen_checked_pool import PoolTrace
from eval.hash_selector_heading_policy import heading_scores, choose_rrf

if MODE not in {"baseline","rrf-heading"}:
    raise ValueError(MODE)

# A compact trace contract: the original PoolTrace manifest still computes
# the exact normalized checked-row and snapshot digests. Save original rows
# and all decisions, but do not serialize duplicate raw/normalized snapshots
# (the earlier full-corpus run already retains those large source payloads).
emit_original = PoolTrace.emit


def compact_emit(self,event,**fields):
    if event=="pool_manifest":
        fields={k:v for k,v in fields.items()
                if k not in {"raw_snapshots","normalized_snapshots","normalized_rows"}}
        fields["trace_manifest_format"]="rows-and-snapshot-digest-v1"
    return emit_original(self,event,**fields)


PoolTrace.emit=compact_emit


if MODE == "rrf-heading":
    source=inspect.getsource(graph.select_graph_portion)
    def rewrite(old,new):
        global source
        if source.count(old)!=1:
            raise RuntimeError("unexpected checked selector source: "+old[:100])
        source=source.replace(old,new)
    rewrite("    selected = []\n    selected_set = set()",
            """    if not structural or not use_char4:
        raise ValueError("heading study requires checked-structure-v2 + char4")
    heading_values = heading_scores(rows, query_features)
    first_rrf = True
    selected = []
    selected_set = set()""")
    rewrite("        group = max(pending, key=priority)",
            """        group = choose_rrf(pending, priority, heading_values, groups, trace,
                           selected_before=len(selected), first=first_rrf)
        first_rrf = False""")
    namespace=dict(vars(graph),heading_scores=heading_scores,choose_rrf=choose_rrf)
    exec(compile(source,inspect.getsourcefile(graph),"exec"),namespace)
    graph.select_graph_portion=namespace["select_graph_portion"]

# Pure rendering memo: enabled equally in every arm, scoped to one selector
# invocation. Cache exact canonical packet bytes plus limit, not a relevance
# approximation, and never cache a source check or an entire response.
cache_state=ContextVar("selector_price_cache",default=None)
original_fit=joint._delivery_fits
original_select=graph.select_graph_portion


def memo_fit(packet,limit):
    state=cache_state.get()
    if state is None:
        return original_fit(packet,limit)
    cache,stats=state
    key=(limit,model.canonical(packet))
    stats["calls"]+=1
    if key in cache:
        stats["hits"]+=1
        return cache[key]
    result=original_fit(packet,limit)
    if len(cache)<2048:
        cache[key]=result
    return result


def memo_select(payload,snapshot,retrieval,**kwargs):
    stats={"calls":0,"hits":0}
    token=cache_state.set(({},stats))
    try:
        return original_select(payload,snapshot,retrieval,**kwargs)
    finally:
        cache_state.reset(token)
        trace=PoolTrace(retrieval,kwargs["cap"],kwargs["limit"],
                        kwargs["max_source_references"],(payload.get("more_context") or {}).get("portion",1))
        trace.emit("selector_fit_memo",research_mode=MODE,**stats)


joint._delivery_fits=memo_fit
graph.select_graph_portion=memo_select

# Bind research mode to continuation, even though the comparison uses portion 1.
original_settings=joint._continuation_settings


def settings():
    return {**original_settings(),"research_selector_ablation":MODE}


joint._continuation_settings=settings
from docmancer.cli.__main__ import cli
sys.argv=["doc-atlas","mcp","docs-serve"]
cli()
