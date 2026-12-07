"""Real preparation + public MCP: a parent outside the lexical pool."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from eval.evidence_quality_v2.runtime import index_project, isolated_service, write_project
from docmancer.docs.application.context_json import serialize_context_json
from docmancer.docs.application.projection_tokenizer import projection_token_count
from docmancer.mcp.docs_server import call_docs_tool_payload


def test_prepared_parent_acquisition_recovers_unmatched_ancestor(tmp_path, monkeypatch):
    project = tmp_path / "project"
    rule = "Preserve original reservation identifiers."
    documents = {
        "docs/charter.md": (
            "# Charter\n\n" + rule + "\n\n"
            "## Accounting\n\nLedger entries remain append-only.\n\n"
            "## Wind suspension\n\n"
            "Wind observations resume only after the interlock closes.\n"
        ),
        "modules/private/docs/rules.md": (
            "# Private charter\n\nPRIVATE-SENTINEL\n\n"
            "## Wind suspension\n\nWind observations resume on an internal signal.\n"
        ),
    }
    write_project(project, documents)
    catalog = project / "docatlas.project-docs.yaml"
    data = yaml.safe_load(catalog.read_text())
    for entry in data["documents"]:
        if entry["path"].startswith("modules/"):
            entry.update(scope="module", module_path="modules/private")
    catalog.write_text(yaml.safe_dump(data))
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "checked-structure-v2")
        monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS", "3000")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS", "3000")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_JOINT_TERMS", "char4")
        args = {"project_path": str(project), "scope": "project",
                "question": "When should wind observations resume?"}
        results = {}
        for arm, value in (("old", "off"), ("new", "parents-v1")):
            trace = tmp_path / (arm + ".jsonl")
            monkeypatch.setenv("DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH", value)
            monkeypatch.setenv("DOCATLAS_EXPERIMENT_PAIRED_TRACE", str(trace))
            result = call_docs_tool_payload("get_docs_context", args, service)
            assert not result.get("error"), result
            rows = result["sources"]
            assert any("interlock closes" in row["snippet"] for row in rows), result
            assert all(row["path_or_url"] == "docs/charter.md" for row in rows)
            assert all(row["snippet"] in documents[row["path_or_url"]] for row in rows)
            assert not any(result.get(key) is True for key in
                           ("answer_supported", "answer_available", "edit_ready"))
            wire = serialize_context_json(result).encode("utf-8")
            assert len(wire) <= 12000 and projection_token_count(wire) <= 3000
            events = [json.loads(line) for line in trace.read_text().splitlines()]
            raw = [event for event in events if event["event"] == "pool_manifest"
                   and event["stage"] == "raw_checked"]
            assert raw, events
            in_pool = any(rule in row["snippet"] for event in raw for row in event["raw_rows"])
            in_wire = any(rule in row["snippet"] for row in rows)
            results[arm] = (in_pool, in_wire)
            assert hashlib.sha256(db.read_bytes()).hexdigest() == before
        assert results == {"old": (False, False), "new": (True, True)}, results

        empty = call_docs_tool_payload("get_docs_context", {
            **args, "question": "zzqxvjk blmfwq",
        }, service)
        assert not empty.get("sources"), empty
        # A newly edited source cannot be materialized from a stale parent row.
        (project / "docs/charter.md").write_text("# Charter\n\nUNPREPARED-SENTINEL\n")
        stale = call_docs_tool_payload("get_docs_context", args, service)
        assert all(row["path_or_url"] != "docs/charter.md" for row in stale.get("sources", []))
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before
