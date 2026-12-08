"""Research stdio launcher. Real MCP, baseline or isolated guard-order ablation.

Only the standalone text lane moves size checks to the end of reversible
assembly. No change to retrieval, scoring, pruning, source validation, graph
edges, reference limits, final delivery ceiling or product files.
"""
from __future__ import annotations

import gzip
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys

from docmancer.docs.application import context_assembly as assembly
from docmancer.docs.application import joint_context_selection as joint
from docmancer.docs.application import model_context_view as model
from docmancer.docs.application import standalone_text_view as standalone

MODE=sys.argv[1]
OUT=Path(os.environ["SELECTOR_FORENSICS_OUTPUT"])
FILES=tuple("eslint.config."+s for s in ("js","mjs","cjs","ts","mts","cts"))


def append(path,record):
    data=(json.dumps(record,ensure_ascii=False,sort_keys=True)+"\n").encode()
    with path.open("ab") as f:
        f.write(gzip.compress(data,compresslevel=1,mtime=0))


def replace_function(module,name,old,new,*,namespace=None):
    original=inspect.getsource(getattr(module,name))
    if original.count(old)!=1:
        raise RuntimeError(f"unexpected source: {module.__name__}.{name}")
    space=dict(vars(module)) if namespace is None else namespace
    exec(compile(original.replace(old,new),inspect.getsourcefile(module),"exec"),space)
    return space[name]


if MODE=="late-cost":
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

original_fit=joint._delivery_fits
sequence=0


def observe_fit(packet,limit):
    global sequence
    sequence+=1
    fits=original_fit(packet,limit)
    rows=packet.get("sources") or []
    target=any("configuration file may be named" in r["snippet"] and all(n in r["snippet"] for n in FILES) for r in rows)
    receipt={"sequence":sequence,"caller":sys._getframe(1).f_code.co_name,
             "fit":fits,"limit":limit,"rows":len(rows),
             "target_present":target,
             "packet_sha256":hashlib.sha256(model.canonical(packet).encode()).hexdigest()}
    if target:
        receipt["renderer_reason"]=standalone.render_standalone_text(packet).reason_code
        append(OUT/"target-trials.jsonl.gz",{"receipt":receipt,"packet":packet})
    append(OUT/"fit-ledger.jsonl.gz",receipt)
    return fits


joint._delivery_fits=observe_fit
from docmancer.cli.__main__ import cli
sys.argv=["doc-atlas","mcp","docs-serve"]
cli()
