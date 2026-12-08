"""Real preparation + public MCP: reviewed heading RRF trust and continuation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from eval.evidence_quality_v2.runtime import index_project, isolated_service, write_project
from docmancer.docs.application.context_json import serialize_context_json
from docmancer.docs.application.projection_tokenizer import projection_token_count
from docmancer.mcp.docs_server import call_docs_tool_payload

FLAG = "DOCATLAS_EXPERIMENT_GRAPH_SCORING"
RRF = "rrf-heading-v1"


def _configure(monkeypatch, trace):
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "checked-structure-v2")
    monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS", "3000")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS", "3000")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_JOINT_TERMS", "char4")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH", "parents-links-v1")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_PAIRED_TRACE", str(trace))


def _assert_public(result, documents):
    assert not result.get("error"), result
    assert result.get("sources"), result
    for row in result["sources"]:
        source = documents[row["path_or_url"]]
        lines = source.splitlines(keepends=True)
        assert row["snippet"] in "".join(lines[row["line_start"]-1:row["line_end"]])
        assert row["scope"] == "project" and row["authority"] == "source_of_truth"
    assert not any(result.get(key) is True for key in ("answer_supported", "answer_available", "edit_ready"))
    wire = serialize_context_json(result).encode("utf-8")
    assert len(wire) <= 12000 and projection_token_count(wire) <= 3000


def test_rrf_public_context_binds_ranking_and_continuation(tmp_path, monkeypatch):
    project = tmp_path / "project"
    documents = {
        "ops.md": "# Transit authorization\n\nTransit requires [clearance](conditions.md#gate).\n",
        "conditions.md": "# Gate\n\nTwo signed records are mandatory.\n",
        "modules/private/docs/rules.md": "# Transit authorization\n\nTransit requires PRIVATE-SENTINEL.\n",
    }
    write_project(project, documents)
    catalog = project / "docatlas.project-docs.yaml"
    data = yaml.safe_load(catalog.read_text())
    for entry in data["documents"]:
        if entry["path"].startswith("modules/"):
            entry.update(scope="module", module_path="modules/private")
    catalog.write_text(yaml.safe_dump(data))
    args = {"project_path": str(project), "scope": "project", "question": "Transit authorization prerequisites?"}
    trace = tmp_path / "rrf.jsonl"
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        _configure(monkeypatch, trace)
        first = call_docs_tool_payload("get_docs_context", args, service)
        _assert_public(first, documents)
        assert first["source_selection"]["policy"] == "checked_evidence_graph_v2"
        monkeypatch.setenv(FLAG, RRF)
        stale = call_docs_tool_payload("get_docs_context", {
            **args, "portion": 2, "continuation_token": first["more_context"]["continuation_token"],
        }, service)
        assert stale["error"]["reason_code"] == "stale_context_continuation", stale
        assert not stale.get("sources"), stale
        ranked = call_docs_tool_payload("get_docs_context", args, service)
        _assert_public(ranked, documents)
        assert ranked["source_selection"]["policy"] == "checked_evidence_graph_v2_rrf_heading"
        assert {r["path_or_url"] for r in ranked["sources"]} == {"ops.md", "conditions.md"}
        assert any("Two signed records are mandatory." in r["snippet"] for r in ranked["sources"])
        token = ranked["more_context"]["continuation_token"]
        assert token != first["more_context"]["continuation_token"]
        monkeypatch.setenv(FLAG, "off")
        stale = call_docs_tool_payload("get_docs_context", {**args, "portion": 2, "continuation_token": token}, service)
        assert stale["error"]["reason_code"] == "stale_context_continuation", stale
        monkeypatch.setenv(FLAG, RRF)
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_JOINT_TERMS", "word")
        denied = call_docs_tool_payload("get_docs_context", args, service)
        assert denied["error"]["reason_code"] == "checked_evidence_graph_config" and not denied.get("sources"), denied
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_JOINT_TERMS", "char4")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "off")
        denied = call_docs_tool_payload("get_docs_context", args, service)
        assert denied["error"]["reason_code"] == "checked_evidence_graph_config" and not denied.get("sources"), denied
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_rrf_public_context_uses_only_author_heading_and_rejects_stale_sources(tmp_path, monkeypatch):
    project = tmp_path / "project"
    source = (
        "Gate review overview.\n\n"
        "# Gate operations\n\nGate operations retain the record identifier.\n\n"
        "## Gate > Exact limits\n\nGate review needs two signatures.\n\n"
        "## Gate > Exact limits\n\nGate review needs a closed interlock.\n"
    )
    documents = {"ops.md": source}
    write_project(project, documents)
    args = {"project_path": str(project), "scope": "project", "question": "What gate review limits apply?"}
    trace = tmp_path / "rrf.jsonl"
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        _configure(monkeypatch, trace)
        monkeypatch.setenv(FLAG, RRF)
        ranked = call_docs_tool_payload("get_docs_context", args, service)
        _assert_public(ranked, documents)
        assert ranked["source_selection"]["policy"] == "checked_evidence_graph_v2_rrf_heading"
        assert any("two signatures" in r["snippet"] for r in ranked["sources"]), ranked
        assert any("closed interlock" in r["snippet"] for r in ranked["sources"]), ranked
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        owners = [owner for event in events if event["event"] == "rrf_heading_owners" for owner in event["owners"]]
        # Supplementary trace checks: literal ' > ' isn't a hierarchy separator,
        # repeated author headings remain separate, no synthetic Introduction.
        assert len({o["char_start"] for o in owners if o["title"] == "Gate > Exact limits"}) == 2, owners
        assert all(o["title"] != "Introduction" for o in owners), owners
        (project / "ops.md").write_text("# Gate > Exact limits\n\nUNPREPARED-SENTINEL\n")
        stale = call_docs_tool_payload("get_docs_context", args, service)
        assert not stale.get("sources"), stale
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before
