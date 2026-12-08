"""Frozen V40 + Meridian retrieval comparison, real MCP stdio only.

No generator, no model inference, no gold passed to either server. Raw results,
stderr, checked-pool traces, source hashes and per-claim scores are preserved.
Grounded native and a separate whole-result 3000-token prefix are both scored.
The frozen gold is a witness diagnostic, not generated-answer accuracy.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import unquote, urlparse

from eval.evidence_quality_v2.cost import count_input, model_visible_text, percentiles
from eval.evidence_quality_v2.grounded import inspect_ingest, rendered_normalization
from eval.heuristic_removal.receipts import database, files, relative_path, save, sha, snapshots

REPO = Path(__file__).resolve().parents[1]
V40 = REPO / "eval/prepared_model_comparison40"
MERIDIAN = REPO / "eval/blind_project_context"
CAP = 3000
ARMS = {
    "native": ("off", "word"),
    "links-v1": ("checked-links-v1", "word"),
    "structure-v2": ("checked-structure-v2", "word"),
    "structure-v2-char4": ("checked-structure-v2", "char4"),
}
GROUND_VERSION = "3.2.1"


def read(path):
    return json.loads(path.read_bytes())


def checked(path, expected):
    data = path.read_bytes()
    if sha(data) != expected:
        raise ValueError(f"frozen input mismatch: {path}")
    return data


def inputs():
    manifest = read(V40 / "source-manifest.json")
    for item in manifest["copied_inputs"]:
        checked(REPO / item["path"], item["sha256"])
    docs = defaultdict(dict)
    for item in manifest["downloads"]:
        if item["kind"] == "source":
            docs[item["family"]][item["upstream_path"]] = checked(
                REPO / item["local_path"], item["sha256"]).decode()
    for family in read(V40 / "source_plan.json")["families"]:
        assert set(docs[family["id"]]) == set(family["paths"])
    cases = read(V40 / "questions.json")["cases"]
    gold = {item["id"]: item for item in read(V40 / "gold_spans.json")["cases"]}
    # Only documented witness alternatives are scored. Missing claims stay missing.
    for case in cases:
        claims = []
        for claim in gold[case["id"]]["required_claims"]:
            alternatives = []
            for group in claim["witness_sets"]:
                parts = []
                for part in group["parts"]:
                    raw = docs[case["project_group"]][part["path"]].splitlines(keepends=True)
                    first, last = part["line_start"], part["line_end"]
                    if not 1 <= first <= last <= len(raw):
                        raise ValueError("invalid frozen witness")
                    parts.append((part["path"], "".join(raw[first - 1:last])))
                alternatives.append(parts)
            if alternatives:
                claims.append((claim["id"], alternatives))
        case["claims"] = claims
    review = read(MERIDIAN / "step15-grounded-live/semantic-review.json")
    for name, digest in review["source_verification"]["sha256"].items():
        docs["meridian"][name] = checked(
            MERIDIAN / "step15-grounded-live/source-bytes" / name, digest).decode()
    tasks = json.loads(checked(MERIDIAN / "step14-host-language-live/tasks.json",
                               review["basis"]["tasks_sha256"]))
    for task in tasks:
        claims = [(str(i), [[(path.split("#", 1)[0], quote)]])
                  for i, (path, quote) in enumerate(task.get("facts", []))]
        cases.append(dict(id=task["id"], project_group="meridian", question=task["question"],
                          answerability="within_budget" if claims else "unanswerable", claims=claims))
    if len(cases) != 44 or len({c["id"] for c in cases}) != 44:
        raise ValueError("expected unchanged 40+4 case inventory")
    return cases, dict(docs)


def norm(text):
    # Markdown escapes are formatting, not changed words. Apply identically
    # to the frozen witness and both returned text channels.
    text = re.sub(r"\\([\\!\"#$%&'()*+,\-./:;<=>?@\[\]^_{}|~])", r"\1", text)
    return rendered_normalization(text)


def assess(case, sources):
    visible = defaultdict(list)
    for path, snippet in sources:
        visible[path].append(norm(snippet))
    delivered, missing = [], []
    for name, alternatives in case["claims"]:
        present = any(all(norm(quote) and any(norm(quote) in fragment
                          for fragment in visible[path]) for path, quote in parts)
                      for parts in alternatives)
        (delivered if present else missing).append(name)
    return dict(delivered=delivered, missing=missing, expected=len(delivered) + len(missing),
                complete=not missing if delivered or missing else None,
                source_count=len(sources))


def cost(text):
    size = count_input(text)
    size["conservative_tokens"] = max(size["actual_tokens"], (size["utf8_bytes"] + 3) // 4)
    return size


def host_env(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TIKTOKEN_CACHE_DIR")
           if key in os.environ}
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "DOCATLAS_HOME"):
        target = root / key.lower()
        target.mkdir(mode=0o700, exist_ok=True)
        env[key] = str(target)
    return env


def docatlas_rows(text, root, docs):
    from docmancer.docs.application.context_assembly import decode_context
    payload = json.loads(text)
    if str(payload.get("context_format", "")).startswith("docatlas."):
        payload = decode_context(payload)
    common = payload.get("source_context") or {}
    rows, errors, spans = [], [], defaultdict(list)
    for row in payload.get("sources") or []:
        row = {**common, **row}
        name = relative_path(row.get("path_or_url", row.get("path")), root)
        snippet = row.get("snippet", row.get("text"))
        first, last = row.get("line_start"), row.get("line_end")
        if name not in docs or not isinstance(snippet, str) or not snippet:
            errors.append("invalid source or text")
            continue
        lines = docs[name].splitlines(keepends=True)
        if not (type(first) is int and type(last) is int and 1 <= first <= last <= len(lines)):
            errors.append(f"{name}: invalid line range")
            continue
        window = "".join(lines[first - 1:last])
        start = window.find(snippet)
        if start < 0:
            errors.append(f"{name}: source bytes differ")
            continue
        if row.get("scope") != "project" or row.get("authority") != "source_of_truth":
            errors.append(f"{name}: wrong scope or authority")
            continue
        rows.append((name, snippet))
        if window.find(snippet, start + 1) == -1:
            offset = sum(map(len, lines[:first - 1])) + start
            spans[name].append((offset, offset + len(snippet)))
    # Combine only exact overlapping/adjacent delivered bytes, never gaps.
    for name, intervals in spans.items():
        merged = []
        for first, last in sorted(intervals):
            if merged and first <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(last, merged[-1][1]))
            else:
                merged.append((first, last))
        rows.extend((name, docs[name][first:last]) for first, last in merged
                    if docs[name][first:last] not in [s for p, s in rows if p == name])
    if any(payload.get(k) is True for k in ("answer_supported", "answer_available", "edit_ready")):
        errors.append("unexpected authority")
    return rows, errors, payload.get("source_selection"), len(payload.get("sources") or [])


async def call(session, tool, args, destination):
    start = time.perf_counter()
    result = await asyncio.wait_for(session.call_tool(tool, args), 120)
    elapsed = time.perf_counter() - start
    wire = result.model_dump(mode="json", by_alias=True)
    save(destination, dict(request=args, tool=tool, seconds=elapsed, wire=wire))
    return result, wire, elapsed


async def run_docatlas(args, cases, docs):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from eval.evidence_quality_v2.runtime import write_project
    from docmancer.docs.application.project_docs_member_transaction import catalog_entry_hash
    from docmancer.docs.project_docs_catalog import read_project_docs_catalog

    results = []
    language_protocol = getattr(args, "language_protocol", None)
    if language_protocol is not None:
        from eval.hash_language_preflight import declare_catalog, preflight, request_for
    for family, documents in docs.items():
        home = args.work / family
        home.mkdir(mode=0o700)
        project = home / "project"
        write_project(project, documents)
        catalog = project / "docatlas.project-docs.yaml"
        if language_protocol is not None:
            declare_catalog(catalog, language_protocol["source_languages"][family])
        env = host_env(home)
        env.update(PYTHONNOUSERSITE="1", DOCATLAS_OFFLINE="1", DOCATLAS_AUTO_VECTORS="0",
                   DOCATLAS_MCP_ADMIN_TOOLS="0", DOCATLAS_MCP_ADVANCED_TOOLS="0",
                   DOCATLAS_REGISTRY_API_URL="http://127.0.0.1:1", NO_PROXY="*",
                   DOCATLAS_CONTEXT_COMPRESSION="off", DOCATLAS_MCP_TEXT_FALLBACK="1",
                   DOCATLAS_MCP_COMPACT_TEXT="1", DOCATLAS_TRACE="1",
                   DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS=str(CAP),
                   DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS=str(CAP))
        storage = Path(env["DOCATLAS_HOME"]) / "mcp-members/members.db"
        mutation = dict(operation="sync_project_docs", confirm=True, storage_path=str(storage),
                        expected_generation_id=None, catalog_sha256=sha(catalog.read_bytes()),
                        documents=[dict(path=e.path, content_sha256=sha((project / e.path).read_bytes()),
                                        catalog_entry_hash=catalog_entry_hash(e))
                                   for e in read_project_docs_catalog(project).entries])
        before, before_files = None, None
        for arm, (mode, terms) in getattr(args, "arms", ARMS).items():
            dest = args.output / arm / family
            dest.mkdir(parents=True)
            server_env = dict(env, DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH=mode,
                              DOCATLAS_EXPERIMENT_JOINT_TERMS=terms,
                              DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH=getattr(args, "acquisition_graphs", {}).get(arm, "off"),
                              DOCATLAS_EXPERIMENT_PAIRED_TRACE=str(dest / getattr(args, "trace_filename", "pool.jsonl")))
            save(dest / "profile.json", {k: v for k, v in server_env.items() if k.startswith("DOCATLAS_")})
            launcher = getattr(args, "server_launcher", None)
            params = StdioServerParameters(
                command=sys.executable if launcher else str(Path(sys.prefix) / "bin/doc-atlas"),
                args=[str(launcher), arm] if launcher else ["mcp", "docs-serve"],
                env=server_env, cwd=str(home),
            )
            with (dest / "stderr.log").open("w") as stderr:
                async with stdio_client(params, errlog=stderr) as streams:
                    async with ClientSession(*streams) as session:
                        await asyncio.wait_for(session.initialize(), 60)
                        if before is None:
                            result, wire, _ = await call(session, "prepare_docs",
                                dict(action="sync_project_docs", project_path=str(project), mutation=mutation),
                                dest / "prepare.json")
                            prepared = wire.get("structuredContent") or json.loads(result.content[0].text)
                            if prepared.get("status") != "success":
                                raise RuntimeError(f"prepare failed for {family}: {prepared}")
                            inv = dict(storage_path=str(storage), generation_id=prepared["metrics"]["generation_id"])
                            save(dest / "snapshots.json", snapshots(inv, project, documents))
                            before, before_files = database(storage), files(project)
                        language_status = None
                        if language_protocol is not None:
                            language_status = await preflight(
                                call, session, project, catalog, dest,
                                language_protocol["source_languages"][family],
                            )
                        for case in cases:
                            if case["project_group"] != family:
                                continue
                            req = (request_for(case, project, language_status, language_protocol,
                                               raw_control=getattr(args, "raw_language_control", False))
                                   if language_protocol is not None else
                                   dict(project_path=str(project), scope="project", question=case["question"]))
                            result, wire, seconds = await call(session, "get_docs_context", req, dest / (case["id"] + ".json"))
                            text = model_visible_text(wire, "text")
                            sources, errors, selection, count = docatlas_rows(text, project, documents)
                            if result.isError:
                                errors.append("MCP error")
                            size = cost(text)
                            if size["conservative_tokens"] > CAP:
                                errors.append("over budget")
                            row = dict(id=case["id"], arm=arm, kind=case["answerability"], seconds=seconds,
                                       size=size, errors=errors, selection=selection, visible_rows=count,
                                       score=assess(case, sources))
                            if language_status is not None:
                                row["language_protocol"] = {
                                    "question_language": language_protocol["question_languages"][case["id"]],
                                    "declared_languages": language_status["language"]["languages"],
                                    "search_question_sha256": sha(req["search_question"].encode()) if "search_question" in req else None,
                                    "raw_control": getattr(args, "raw_language_control", False),
                                }
                            save(dest / (case["id"] + ".score.json"), row)
                            results.append(row)
                            print(json.dumps(row, ensure_ascii=False), flush=True)
            if database(storage) != before or files(project) != before_files:
                raise RuntimeError(f"query mutated storage or source: {arm}/{family}")
    return results


def ground_blocks(text, root, documents):
    matches = list(re.finditer(r"(?m)^Result \d+: (file://[^\n]+)\n", text))
    blocks, errors = [], []
    for i, match in enumerate(matches):
        path = Path(unquote(urlparse(match[1]).path)).resolve()
        name = relative_path(str(path), root)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        if name not in documents:
            errors.append(f"foreign Grounded source: {match[1]}")
            continue
        blocks.append((name, text[match.end():end], match.start(), end))
    if not matches and not re.search(r"no (?:relevant |matching )?(?:results|documents|matches|documentation)", text, re.I):
        errors.append("unrecognized Grounded response; no scored source blocks")
    return blocks, errors


async def run_grounded(args, cases, docs):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    dest = args.output / "grounded"
    dest.mkdir()
    root = args.work / "grounded"
    env = host_env(root)
    env.update(DOCS_MCP_APP_TELEMETRY_ENABLED="false", DO_NOT_TRACK="1",
               PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1")
    corpus, store = root / "corpus", root / "store"
    config = root / "config.json"
    config.write_text(json.dumps(dict(
        # Grounded 3.2.1 requires a string. Null discards the entire config,
        # including allowedRoots. No provider credentials are passed, and the
        # actual SQLite audit below requires zero non-null embeddings.
        app=dict(storePath=str(store), telemetryEnabled=False, embeddingModel="text-embedding-3-small"),
        scraper=dict(maxPages=80, maxDepth=12, security=dict(fileAccess=dict(
            mode="allowedRoots", allowedRoots=[str(corpus)], followSymlinks=False, includeHidden=False))))))
    common = ["--config", str(config), "--store-path", str(store), "--no-telemetry", "--no-logo"]
    for family, documents in docs.items():
        for name, content in documents.items():
            target = corpus / family / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode())
        cmd = [str(args.grounded_cli), "scrape", family, (corpus / family).as_uri(),
               "--max-pages", "80", "--max-depth", "12", *common]
        proc = subprocess.run(cmd, env=env, cwd=root, capture_output=True, text=True, timeout=240)
        save(dest / (family + ".ingest.json"), dict(argv=cmd, exit=proc.returncode, stdout=proc.stdout, stderr=proc.stderr))
        if proc.returncode:
            raise RuntimeError(f"Grounded preparation failed: {family}; stderr={proc.stderr[-4000:]}")
        audit = inspect_ingest(store, corpus / family, family, documents)
        save(dest / (family + ".audit.json"), audit)
        if audit["missing"] or audit["unexpected"] or audit["non_null_embeddings"]:
            raise RuntimeError(f"Grounded corpus or embedding mismatch: {audit}")
    params = StdioServerParameters(command=str(args.grounded_cli),
                                  args=["mcp", "--protocol", "stdio", "--read-only", *common], env=env, cwd=str(root))
    results = []
    with (dest / "stderr.log").open("w") as stderr:
        async with stdio_client(params, errlog=stderr) as streams:
            async with ClientSession(*streams) as session:
                await asyncio.wait_for(session.initialize(), 60)
                for case in cases:
                    family = case["project_group"]
                    req = dict(library=family, query=case["question"], limit=5)
                    result, wire, seconds = await call(session, "search_docs", req, dest / (case["id"] + ".json"))
                    text = model_visible_text(wire, "text")
                    blocks, errors = ground_blocks(text, corpus / family, docs[family])
                    if result.isError:
                        errors.append("MCP error")
                    native_size = cost(text)
                    prefix = text
                    if native_size["conservative_tokens"] > CAP:
                        prefix = ""
                        for _, _, _, end in blocks:
                            if cost(text[:end])["conservative_tokens"] > CAP:
                                break
                            prefix = text[:end]
                    kept = [(p, s) for p, s, _, end in blocks if end <= len(prefix)]
                    row = dict(id=case["id"], arm="grounded", kind=case["answerability"], seconds=seconds,
                               size=native_size, errors=errors, visible_rows=len(blocks), prefix_visible_rows=len(kept),
                               score=assess(case, [(p, s) for p, s, _, _ in blocks]),
                               prefix_size=cost(prefix), prefix_score=assess(case, kept))
                    save(dest / (case["id"] + ".score.json"), row)
                    results.append(row)
                    print(json.dumps(row, ensure_ascii=False), flush=True)
    return results


def summarize(rows, cases):
    report = {}
    for arm in [*ARMS, "grounded", "grounded-prefix"]:
        subset = [r for r in rows if r["arm"] == ("grounded" if arm == "grounded-prefix" else arm)]
        score = "prefix_score" if arm == "grounded-prefix" else "score"
        size = "prefix_size" if arm == "grounded-prefix" else "size"
        positive = [r for r in subset if r[score]["expected"]]
        report[arm] = dict(calls=len(subset), errors=sum(bool(r["errors"]) for r in subset),
                           complete=sum(r[score]["complete"] is True for r in positive),
                           scored_cases=len(positive),
                           claims_delivered=sum(len(r[score]["delivered"]) for r in positive),
                           claims_expected=sum(r[score]["expected"] for r in positive),
                           empty_negative_cases=sum(r["prefix_visible_rows" if arm == "grounded-prefix" else "visible_rows"] == 0
                                                    for r in subset if not r[score]["expected"]),
                           tokens=percentiles([r[size]["actual_tokens"] for r in subset]),
                           seconds=percentiles([r["seconds"] for r in subset]))
    expected = {(arm, case["id"]) for arm in [*ARMS, "grounded"] for case in cases}
    observed = {(row["arm"], row["id"]) for row in rows}
    return dict(complete_inventory=expected == observed and len(rows) == len(expected),
                comparison=report, generator_calls=0,
                notes=["Frozen witness coverage is not answer correctness.",
                       "Grounded native limit=5; prefix is a separate no-gold whole-result cap.",
                       "Negative retrieval hits are not equivalent to invented answers.",
                       "Previously examined corpus: not independent held-out evidence."])


async def run(args):
    if args.work.exists() or args.output.exists():
        raise ValueError("fresh work and output required")
    args.work.mkdir(mode=0o700, parents=True)
    args.output.mkdir(parents=True)
    cases, docs = inputs()
    save(args.output / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
        grounded=GROUND_VERSION, cap=CAP, arms=ARMS,
        cases=[dict(id=c["id"], question_sha256=sha(c["question"].encode())) for c in cases],
        sources={f: {p: sha(s.encode()) for p, s in d.items()} for f, d in docs.items()}))
    rows = await run_docatlas(args, cases, docs)
    rows += await run_grounded(args, cases, docs)
    summary = summarize(rows, cases)
    save(args.output / "summary.json", summary)
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if summary["complete_inventory"] and not any(r["errors"] for r in rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--grounded-cli", type=Path, required=True)
    args = parser.parse_args()
    args.work, args.output, args.grounded_cli = (p.absolute() for p in (args.work, args.output, args.grounded_cli))
    package = args.grounded_cli.parent.parent / "@arabold/docs-mcp-server/package.json"
    if read(package)["version"] != GROUND_VERSION:
        raise ValueError("Grounded version mismatch")
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
