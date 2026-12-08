"""Host language protocol for the frozen HASH benchmark, without model inference.

The benchmark owns language declarations (fixture metadata only), calls public
docs_status before retrieval and reuses the first translations recorded in the
historical Step14 live A sessions. No gold, expected answer, or extra lookup
is supplied to the server. Original question bytes are never rewritten.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import yaml

REPO = Path(__file__).resolve().parents[1]
HISTORICAL = REPO / "eval/blind_project_context/step14-host-language-live/attempt-02/A"
TRANSLATIONS = {
    "V-M1": "How can a confirmed night observation be handed over to another observer while a maintenance lockout and weather suspension are active?",
    "V-M4": "What cooling temperature is mandatory for all common-user instruments of the observatory?",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def historical_receipt(case):
    path = HISTORICAL / case["id"] / "stdio-events.jsonl"
    content = path.read_bytes()
    status_id = None
    language = None
    request = None
    for line in content.splitlines():
        event = json.loads(line)
        message = event.get("message", {})
        if event.get("direction") == "request" and message.get("method") == "tools/call":
            params = message["params"]
            if params["name"] == "docs_status" and params["arguments"].get("include_language") is True:
                status_id = message["id"]
            if params["name"] == "get_docs_context":
                request = params["arguments"]
                break
        if status_id is not None and event.get("direction") == "response" and message.get("id") == status_id:
            wire = message["result"]
            result = wire.get("structuredContent") or json.loads(wire["content"][0]["text"])
            language = result["documentation_language"]
    if (language is None or language["status"] != "declared" or language["languages"] != ["en"]
            or not request or request["question"] != case["question"]
            or request.get("search_question") != TRANSLATIONS[case["id"]]
            or request.get("lookup_queries")):
        raise ValueError(f"historical language receipt mismatch: {case['id']}")
    return {"path": str(path.relative_to(REPO)), "sha256": sha(content),
            "historical_language": language, "first_request": request}


def build_protocol(cases, docs):
    """Freeze known fixture languages and original historical translations.

    V40 and the four constructed diagnostic projects are English-language
    fixtures; Meridian's six English documents and declared language are
    checked against the historical corpus hashes and public status receipt.
    This is explicit catalog metadata, not language detection or a new model.
    """
    historical_sources = json.loads((HISTORICAL.parent / "sources.json").read_bytes())
    if set(docs["meridian"]) != {p for p in historical_sources if p.endswith(".md") and p != "AGENTS.md"}:
        raise ValueError("Meridian scope differs from historical language corpus")
    for path, raw in docs["meridian"].items():
        if sha(raw.encode("utf-8")) != historical_sources[path]:
            raise ValueError(f"Meridian source differs: {path}")
    question_languages = {}
    evidence = {}
    translations = {}
    for case in cases:
        ident = case["id"]
        # Explicit language annotation for this closed, known inventory only.
        language = "ru" if ident in TRANSLATIONS else "en"
        if bool(re.search(r"[А-Яа-яЁё]", case["question"])) != (language == "ru"):
            raise ValueError(f"question language inventory changed: {ident}")
        question_languages[ident] = language
        if language != "en":
            evidence[ident] = historical_receipt(case)
            translations[ident] = TRANSLATIONS[ident]
    if set(translations) != set(TRANSLATIONS):
        raise ValueError("expected both historical Russian cases")
    return {"recipe": "skill-language-preflight-v1", "question_languages": question_languages,
            "source_languages": {family: {path: ["en"] for path in documents}
                                 for family, documents in docs.items()},
            "translations": translations, "historical_receipts": evidence,
            "skill_sha256": sha((REPO / "SKILL.md").read_bytes())}


def declare_catalog(catalog, declarations):
    data = yaml.safe_load(catalog.read_text(encoding="utf-8"))
    if set(declarations) != {entry["path"] for entry in data["documents"]}:
        raise ValueError("language declarations must match the prepared catalog")
    data["documentation_languages"] = declarations
    catalog.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


async def preflight(call, session, project, catalog, dest, expected):
    result, wire, elapsed = await call(
        session, "docs_status",
        {"action": "project", "project_path": str(project), "include_language": True},
        dest / "language-status.json",
    )
    payload = wire.get("structuredContent") or json.loads(result.content[0].text)
    language = payload.get("documentation_language") or {}
    if (result.isError or payload.get("error")
            or language.get("status") != "declared" or language.get("languages") != ["en"]
            or language.get("scope") != "project" or language.get("unknown_sources") != 0
            or language.get("source_count") != len(expected)
            or language.get("catalog_sha256") != sha(catalog.read_bytes())):
        raise RuntimeError(f"invalid language preflight for {project}: {language}")
    return {"language": language, "seconds": elapsed}


def request_for(case, project, status, protocol, *, raw_control=False):
    request = {"project_path": str(project), "scope": "project", "question": case["question"]}
    question_language = protocol["question_languages"][case["id"]]
    if question_language not in status["language"]["languages"]:
        translation = protocol["translations"].get(case["id"])
        if not translation:
            raise ValueError(f"missing frozen translation: {case['id']}")
        if not raw_control:
            request["search_question"] = translation
    return request
