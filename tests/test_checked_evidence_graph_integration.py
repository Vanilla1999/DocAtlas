"""Opt-in HASH-style evidence links through real preparation and public MCP."""
from __future__ import annotations

import hashlib
import json

import pytest
import yaml

from eval.evidence_quality_v2.runtime import index_project, isolated_service, write_project
from docmancer.docs.application.context_json import serialize_context_json
from docmancer.docs.application.projection_tokenizer import projection_token_count
from docmancer.mcp.docs_server import call_docs_tool_payload


@pytest.mark.parametrize(("mode", "policy"), [
    ("checked-links-v1", "checked_evidence_graph_v1"),
    ("checked-structure-v2", "checked_evidence_graph_v2"),
])
def test_checked_graph_public_context_binds_links_budget_and_scope(tmp_path, monkeypatch, mode, policy):
    project = tmp_path / "project"
    documents = {
        "docs/handover.md": (
            "# Archive handover\n\n"
            "Archive handover preserves the original record identifier. "
            "During suspension follow the [hold conditions](weather.md#hold-conditions). "
            "Do not read [private conditions](../modules/private/docs/private.md#hold-conditions).\n"
        ),
        "docs/weather.md": (
            "# Hold conditions\n\n"
            "Archive hold conditions require a signed clearance record and "
            "a closed interlock before resumption.\n"
        ),
        "modules/private/docs/private.md": (
            "# Hold conditions\n\nArchive handover private condition is PRIVATE-SENTINEL.\n"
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
        from pathlib import Path
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", mode)
        monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS", "3000")
        args = {
            "project_path": str(project), "scope": "project",
            "question": "What are the archive handover and hold conditions?",
        }
        result = call_docs_tool_payload("get_docs_context", args, service)
        assert result.get("source_selection", {}).get("policy") == policy, result
        rows = result["sources"]
        assert {row["path_or_url"] for row in rows} == {"docs/handover.md", "docs/weather.md"}
        assert any("original record identifier" in row["snippet"] for row in rows)
        assert any("closed interlock before resumption" in row["snippet"] for row in rows)
        assert all(row["snippet"] in documents[row["path_or_url"]] for row in rows)
        assert all("PRIVATE-SENTINEL" not in row["snippet"] for row in rows)
        assert not any(result.get(key) is True for key in
                       ("answer_supported", "answer_available", "edit_ready"))
        wire = serialize_context_json(result).encode("utf-8")
        assert len(wire) <= 4 * 3000 and projection_token_count(wire) <= 3000
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before

        token = result["more_context"]["continuation_token"]
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "off")
        changed = call_docs_tool_payload("get_docs_context", {
            **args, "portion": 2, "continuation_token": token,
        }, service)
        assert changed["error"]["reason_code"] == "stale_context_continuation", changed

        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", mode)
        (project / "docs/weather.md").write_text("# Hold conditions\n\nUNPREPARED-SENTINEL\n")
        stale = call_docs_tool_payload("get_docs_context", args, service)
        for row in stale.get("sources", []):
            assert row["path_or_url"] != "docs/weather.md"
            assert "UNPREPARED-SENTINEL" not in row["snippet"]
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_checked_graph_public_context_rejects_model_profiles(tmp_path, monkeypatch):
    """No model or alternate selector may start before the public refusal."""
    project = tmp_path / "project"
    write_project(project, {"docs/rules.md": "# Rules\n\nRecords require signed approval.\n"})
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "checked-links-v1")
        monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
        args = {"project_path": str(project), "scope": "project",
                "question": "What approval do records require?"}
        for name, value in (
            ("DOCATLAS_EXPERIMENT_MINIMAL_CONTEXT", "1"),
            ("DOCATLAS_EXPERIMENT_PAIRED_QWEN", "1"),
            ("DOCATLAS_EXPERIMENT_QWEN_STUDY", "1"),
            ("DOCATLAS_EXPERIMENT_JOINT_RELEVANCE", "dense"),
            ("DOCATLAS_EXPERIMENT_SELECTOR", "mini"),
            ("DOCATLAS_EXPERIMENT_ACQUISITION_E5", "1"),
            ("DOCATLAS_CONTEXT_COMPRESSION", "minilm-sections-v1"),
        ):
            with monkeypatch.context() as configured:
                configured.setenv(name, value)
                denied = call_docs_tool_payload("get_docs_context", args, service)
                assert denied.get("error", {}).get("reason_code") == "checked_evidence_graph_config", denied
                assert not denied.get("sources"), denied


def test_checked_graph_structural_context_keeps_checked_source_rows(tmp_path, monkeypatch):
    project = tmp_path / "project"
    documents = {"docs/dispatch.md": (
        "# Dispatch procedure\n\n"
        "The dispatch procedure preserves the original dispatch record.\n\n"
        "## Dispatch release conditions\n\n"
        "Dispatch release requires a signed clearance record and a closed interlock.\n"
    )}
    write_project(project, documents)
    trace = tmp_path / "graph.jsonl"
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "checked-structure-v2")
        monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS", "3000")
        monkeypatch.setenv("DOCATLAS_EXPERIMENT_PAIRED_TRACE", str(trace))
        result = call_docs_tool_payload("get_docs_context", {
            "project_path": str(project), "scope": "project",
            "question": "What dispatch procedure and dispatch release conditions apply?",
        }, service)
        assert not result.get("error"), result
        rows = result["sources"]
        assert any("original dispatch record" in row["snippet"] for row in rows), result
        assert any("closed interlock" in row["snippet"] for row in rows), result
        assert all(row["snippet"] in documents[row["path_or_url"]] for row in rows)
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        graph = [event for event in events if event["arm"] == "checked_evidence_graph_v2"]
        assert any(event["event"] == "graph_edges" for event in graph), events
        assert any(event["event"] in {"selection_output", "graph_fallback"} for event in graph), graph
        for event in graph:
            if event["event"] == "graph_edges":
                for edge in event["edges"]:
                    assert edge["kind"] in {"adjacent_window", "child_section", "parent_section", "sibling_section"}
                    assert 0 <= edge["witness_start"] <= edge["witness_end"] <= len(documents["docs/dispatch.md"])
        wire = serialize_context_json(result).encode("utf-8")
        assert len(wire) <= 4 * 3000 and projection_token_count(wire) <= 3000
