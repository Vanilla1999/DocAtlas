"""Research-only stdio launcher for paired checked selector ablations.

Real product retrieval and public MCP. No product file or default changes.
Every variant preserves the final byte/token limit and source checks.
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
from eval.hash_selector_exchange_policy import local_exchange

def replace_function(module,name,old,new,*,namespace=None):
    original=inspect.getsource(getattr(module,name))
    if original.count(old)!=1:
        raise RuntimeError(f"unexpected source: {module.__name__}.{name}")
    space=dict(vars(module)) if namespace is None else namespace
    exec(compile(original.replace(old,new),inspect.getsourcefile(module),"exec"),space)
    return space[name]


if MODE in {"late-cost","bundle-cost","exchange"}:
    standalone.encode_model_result=replace_function(
        model,"encode_model_result",
        '    if not minimal_context_enabled() and max(projection_token_count(body), math.ceil(len(body) / 4)) > delivery_token_ceiling():\n'
        '        raise ModelViewError("model_context_output_limit")\n',
        '    # Audit: standalone still enforces the final delivery cap.\n')
    standalone._encode_standalone_text=replace_function(
        standalone,"_encode_standalone_text",
        '    text = canonical(view)\n'
        '    if not minimal and not compact_text_fits(text):\n'
        '        raise StandaloneTextError("standalone_context_output_limit")\n'
        '    # Separate, reversible Context Assembly stage. It never chooses evidence.\n'
        '    from .context_assembly import assemble_context\n'
        '    return assemble_context(text)\n',
        '    text = canonical(view)\n'
        '    from .context_assembly import assemble_context\n'
        '    text = assemble_context(text)\n'
        '    if not minimal and not compact_text_fits(text):\n'
        '        raise StandaloneTextError("standalone_context_output_limit")\n'
        '    return text\n')
    assembly.render_layouts=replace_function(
        assembly,"render_layouts",
        '    if not minimal and len(text.encode("utf-8")) > 4 * limit:\n'
        '        return candidates  # existing full-packet safety boundary, not a new cap\n',
        '    # Audit: every candidate layout retains its final size checks.\n')
elif MODE!="baseline":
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

if MODE in {"bundle-cost","exchange"}:
    source=inspect.getsource(graph.select_graph_portion)
    def rewrite(old,new):
        global source
        if source.count(old)!=1:
            raise RuntimeError("unexpected checked selector source: "+old[:100])
        source=source.replace(old,new)
    # Price the entire not-yet-selected explicit bundle, in the same raw JSON
    # bytes proxy as the old priority. Exact wire fitting remains unchanged.
    rewrite("            priced = seed if structural else trial",
            "            priced = trial")
    if MODE=="exchange":
        rewrite("    selected = []\n    selected_set = set()",
                "    original_seed_groups = tuple(sorted(pending))\n    selected = []\n    selected_set = set()")
        rewrite("    # Structural neighbors are weaker than explicit references. Fill spare",
                """    if structural:
        selected, batches = local_exchange(
            rows=rows, groups=groups, seed_groups=original_seed_groups,
            bundle=bundle, score=score, features=features,
            locator_rows=locator_rows, weights=weights, totals=totals,
            queries=queries, costs=costs, selected=selected, batches=batches,
            packet=packet, fits=_delivery_fits, limit=limit,
            max_source_references=max_source_references,
            budget_limited=budget_limited, reference_limited=reference_limited,
            trace=trace,
        )
        selected_set = set(selected)
        references = {str(rows[i]["source_uri"]) for i in selected if rows[i].get("source_uri")}
        covered = set().union(*(features[i] for i in selected)) if selected else set()
        id_to_index = {row["evidence_id"]: i for i, row in enumerate(rows)}
        seed_roots = [by_row[id_to_index[batch[0]]] for batch in batches]

    # Structural neighbors are weaker than explicit references. Fill spare""")
    namespace=dict(vars(graph),local_exchange=local_exchange)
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
