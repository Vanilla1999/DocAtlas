"""Public context with prepared cross-document link recovery and trust guards."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from eval.evidence_quality_v2.runtime import index_project, isolated_service, write_project
from docmancer.docs.application.context_json import serialize_context_json
from docmancer.docs.application.projection_tokenizer import projection_token_count
from docmancer.mcp.docs_server import call_docs_tool_payload


def _configure(monkeypatch, mode, trace):
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_EVIDENCE_GRAPH", "checked-structure-v2")
    monkeypatch.setenv("DOCATLAS_CONTEXT_COMPRESSION", "off")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_CONTEXT_MAX_TOKENS", "3000")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_DELIVERY_MAX_TOKENS", "3000")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_JOINT_TERMS", "char4")
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_ACQUISITION_GRAPH", mode)
    monkeypatch.setenv("DOCATLAS_EXPERIMENT_PAIRED_TRACE", str(trace))


@pytest.mark.parametrize("reference", [False, True])
def test_prepared_links_public_recovers_unmatched_target(tmp_path, monkeypatch, reference):
    project = tmp_path / "project"
    rule = "Two independent signatures are mandatory."
    link = "[clearance][gate]" if reference else "[clearance](conditions.md#gate)"
    definition = "\n\n[gate]: conditions.md#gate\n" if reference else "\n"
    documents = {
        "ops.md": "# Quasar handoff\n\nQuasar handoff requires " + link + "." + definition,
        "conditions.md": "# Gate\n\n" + rule + "\n",
    }
    write_project(project, documents)
    args = {"project_path": str(project), "scope": "project",
            "question": "Quasar handoff prerequisites?"}
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        for mode, expected in (("parents-v1", False), ("parents-links-v1", True)):
            trace = tmp_path / (mode + ".jsonl")
            _configure(monkeypatch, mode, trace)
            result = call_docs_tool_payload("get_docs_context", args, service)
            assert not result.get("error"), result
            rows = result["sources"]
            assert any(row["path_or_url"] == "ops.md" for row in rows)
            assert all(row["snippet"] in documents[row["path_or_url"]] for row in rows)
            assert any(rule in row["snippet"] for row in rows) == expected, result
            events = [json.loads(line) for line in trace.read_text().splitlines()]
            acq = [e for e in events if e["event"] == "acquisition_inventory"]
            assert acq and not any(r["path"] == "conditions.md" for e in acq for r in e["native_top"]), acq
            raw = [e for e in events if e["event"] == "pool_manifest" and e["stage"] == "raw_checked"]
            assert raw and any(rule in r["snippet"] for e in raw for r in e["raw_rows"]) == expected
            if expected:
                assert any(r["path"] == "conditions.md" and r["expansion"] == "prepared_section_link"
                           for e in acq for r in e["acquired"])
                assert not any(result.get(key) is True for key in ("answer_supported", "answer_available", "edit_ready"))
            wire = serialize_context_json(result).encode("utf-8")
            assert len(wire) <= 12000 and projection_token_count(wire) <= 3000
            assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_prepared_links_public_rejects_disallowed_and_stale_targets(tmp_path, monkeypatch):
    project = tmp_path / "project"
    documents = {
        "ops.md": (
            "# Quasar handoff\n\nQuasar handoff requires [clearance](rules.md#gate). "
            "Never disclose [restricted](modules/private/docs/rules.md#gate). "
            "Ambiguous [target](ambiguous.md#duplicate). "
            "External [target](https://example.invalid/rules.md#gate).\n\n"
            "## Navigation\n\n- [Manual](nav.md#gate)\n\n"
            "## Code\n\n```md\n[example](code.md#gate)\n```\n"
        ),
        "rules.md": "# Gate\n\nTwo signatures are mandatory.\n",
        "modules/private/docs/rules.md": "# Gate\n\nPRIVATE-SENTINEL\n",
        "nav.md": "# Gate\n\nNAVIGATION-SENTINEL\n",
        "code.md": "# Gate\n\nCODE-SENTINEL\n",
        "ambiguous.md": "# A\n\n<a id=\"duplicate\"></a> AMBIGUOUS-ONE\n\n# B\n\n<a id=\"duplicate\"></a> AMBIGUOUS-TWO\n",
    }
    write_project(project, documents)
    catalog = project / "docatlas.project-docs.yaml"
    data = yaml.safe_load(catalog.read_text())
    for entry in data["documents"]:
        if entry["path"].startswith("modules/"):
            entry.update(scope="module", module_path="modules/private")
    catalog.write_text(yaml.safe_dump(data))
    args = {"project_path": str(project), "scope": "project", "question": "Quasar handoff prerequisites?"}
    with isolated_service(tmp_path / "state") as (service, config):
        index_project(service, config, project)
        db = Path(config.index.db_path)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        trace = tmp_path / "links.jsonl"
        _configure(monkeypatch, "parents-links-v1", trace)
        result = call_docs_tool_payload("get_docs_context", args, service)
        assert not result.get("error"), result
        assert {r["path_or_url"] for r in result["sources"]} == {"ops.md", "rules.md"}, result
        inventories = [json.loads(line) for line in trace.read_text().splitlines()]
        assert not any(r["path"] not in {"ops.md", "rules.md"} for e in inventories
                       if e["event"] == "acquisition_inventory" for r in e["acquired"])
        focused = call_docs_tool_payload("get_docs_context", {**args, "source_path": "ops.md"}, service)
        assert all(r["path_or_url"] == "ops.md" for r in focused.get("sources", [])), focused
        (project / "rules.md").write_text("# Gate\n\nUNPREPARED-SENTINEL\n")
        stale = call_docs_tool_payload("get_docs_context", args, service)
        assert all(r["path_or_url"] != "rules.md" for r in stale.get("sources", [])), stale
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before
