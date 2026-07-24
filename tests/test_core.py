"""F1 core round-trip + API tests (DoD F1)."""
from __future__ import annotations

import pytest

from core import artifacts, contracts, event_log, graphs, paths, state


# ---- contracts -----------------------------------------------------------

def test_validate_ok_and_fail():
    schema = {
        "$id": "demo@1",
        "type": "object",
        "required": ["task_id", "n"],
        "properties": {"task_id": {"type": "string"}, "n": {"type": "integer"},
                       "mode": {"type": "string", "enum": ["a", "b"]}},
    }
    contracts.register("demo@1", schema)
    assert contracts.is_registered("demo@1")
    assert contracts.validate({"task_id": "t", "n": 3}, "demo@1")["ok"]
    bad = contracts.validate({"n": "not-int", "mode": "x"}, "demo@1")
    assert not bad["ok"]
    joined = " ".join(bad["errors"])
    assert "task_id" in joined and "n" in joined and "mode" in joined


def test_validate_major_mismatch():
    contracts.register("demo@1", {"$id": "demo@1", "type": "object"})
    with pytest.raises(ValueError):
        contracts.validate({}, "demo@2")


# ---- artifacts round-trip ------------------------------------------------

def test_store_hydrate_round_trip(sragents_tmp):
    payload = {"task_id": "t1", "questions": [{"id": "q1", "text": "does X work?"}]}
    ref = artifacts.store("drafts/demo.json", payload)
    assert ref == "artifact://drafts/demo.json"
    assert artifacts.hydrate(ref) == payload
    # JSON pointer selects a sub-slice.
    assert artifacts.hydrate(ref + "#/questions/0/id") == "q1"


def test_artifact_ref_escape_rejected(sragents_tmp):
    with pytest.raises(ValueError):
        artifacts.store("../escape.json", {"x": 1})
    with pytest.raises(ValueError):
        artifacts.resolve_path("artifact://../../etc/passwd")


# ---- paths respects SRAGENTS_HOME ---------------------------------------

def test_paths_respects_env(sragents_tmp):
    assert paths.home() == sragents_tmp / ".sragents"
    assert paths.artifacts_dir() == sragents_tmp / ".sragents" / "artifacts"
    seeds = paths.knowledge_seeds_dir("task-42")
    assert seeds == sragents_tmp / "knowledge" / "seeds" / "task-42"
    assert seeds.is_dir()  # created on demand


# ---- graphs loader -------------------------------------------------------

def test_graph_loads_seventeen_nodes():
    m = graphs.load("search")
    assert len(graphs.nodes(m)) == 17
    assert graphs.entry_node(m) == "sr-a01-select-framework"
    assert graphs.input_contract(m) == "research_questions_input@1"
    assert graphs.exit_artifact(m) == "approved_search_strategy@1"


def test_graph_op_and_route_back_and_isolation():
    m = graphs.load("search")
    assert graphs.op(m, "sr-a01-select-framework", "prepare") == "search_framework_select_prepare"
    with pytest.raises(KeyError):
        graphs.op(m, "sr-a01-select-framework", "nonexistent")
    rb = graphs.route_back(m, "sr-s05-coverage-check")
    assert rb["target"] == "sr-a03-build-synonyms"
    assert rb["via_contract"] == "coverage_feedback@1"
    iso = graphs.isolation(m)
    assert "seed_intake@1" in iso["restricted_artifacts"]
    assert "sr-a03-build-synonyms" in iso["forbidden_nodes"]


# ---- state checkpoint ----------------------------------------------------

def test_state_checkpoint_round_trip(sragents_tmp):
    s = state.State(task_id="t1")
    s.put("framework_choice@1", "artifact://drafts/fc.json")
    s.phase = "gated"
    token = s.save_checkpoint()
    assert token
    reloaded = state.State.load_checkpoint(token)
    assert reloaded.task_id == "t1"
    assert reloaded.get("framework_choice@1") == "artifact://drafts/fc.json"
    assert reloaded.phase == "gated"


def test_event_log_appends(sragents_tmp):
    log = event_log.open_log("search")
    log.append("sr-a01-select-framework", "prepare", detail={"ok": True})
    log.span("sr-a01-select-framework", "finalize", kind="tool", duration_ms=1.2)
    entries = log.entries()
    assert len(entries) == 2
    assert entries[0]["node"] == "sr-a01-select-framework"
    assert entries[1]["action"] == "span"
