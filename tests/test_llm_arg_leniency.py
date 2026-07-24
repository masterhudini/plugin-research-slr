"""Regressions from the first live run: LLM callers stringify JSON args and guess shapes.

Observed 2026-07-16: front_door got the bundle as a JSON STRING in ``payload`` (treated as a file
path -> OSError), and an agent finalize was retried for 33 minutes with ``[]`` / ``payload`` /
bare-fields / ``envelope`` argument shapes. The seams must absorb all of these.
"""
from __future__ import annotations

import json

import pytest

from search.common import io

BUNDLE = {"task_id": "t-lenient", "questions": [{"id": "q1", "text": "does X work?"}]}
ANALYSIS = {"task_id": "t-lenient", "overall_verdict": "ok", "per_question": [
    {"question_id": "q1", "atomic": True, "answerable": True, "recommendations": []}]}


def test_front_door_accepts_stringified_payload(sragents_tmp):
    out = io.front_door(json.dumps(BUNDLE))            # the exact failure mode from the run
    assert out == {"ref": "artifact://input/research_questions_input.json",
                   "task_id": "t-lenient", "search_scope_ref": None,
                   "execution_profile": "search_v1"}


def test_front_door_still_treats_plain_string_as_path(sragents_tmp):
    src = sragents_tmp / "bundle.json"
    src.write_text(json.dumps(BUNDLE), encoding="utf-8")
    assert io.front_door(str(src))["task_id"] == "t-lenient"


def test_artifact_from_decodes_stringified_artifact():
    assert io.artifact_from({"artifact": json.dumps(ANALYSIS)}) == ANALYSIS
    assert io.artifact_from({"payload": json.dumps(ANALYSIS)}) == ANALYSIS


def test_artifact_from_accepts_bare_contract_fields():
    assert io.artifact_from(dict(ANALYSIS)) == ANALYSIS


def test_artifact_from_empty_args_error_names_the_fix():
    with pytest.raises(ValueError, match="artifact"):
        io.artifact_from({})


def test_generic_finalize_tool_survives_stringified_artifact(sragents_tmp):
    from mcp import search_server
    out = search_server.DISPATCH["search_analyze_questions_finalize"](
        {"artifact": json.dumps(ANALYSIS)})
    assert out["schema_version"] == "question_analysis@1"


def test_finalize_tools_advertise_real_input_schema():
    from mcp import search_server
    tool = next(t for t in search_server.TOOLS
                if t["name"] == "search_analyze_questions_finalize")
    assert tool["inputSchema"]["required"] == ["artifact"]
    assert "question_analysis@1" in tool["inputSchema"]["properties"]["artifact"]["description"]
    front = next(t for t in search_server.TOOLS if t["name"] == "search_front_door")
    assert "payload" in front["inputSchema"]["properties"]
