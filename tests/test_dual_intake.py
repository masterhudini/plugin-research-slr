"""F-search dual intake (issue #7): sr-protocol-fed research_questions@1 + search_scope@1,
alongside the existing standalone research_questions_input@1 front door."""
from __future__ import annotations

import copy

import pytest

from core import artifacts, contracts, graph_check, graphs
from search.common import io

TASK = "t-dual"

STANDALONE = {"task_id": TASK, "questions": [{"id": "q1", "text": "does X work?"}]}

PROTOCOL_QUESTIONS = {"task_id": TASK, "questions": [
    {"id": "q1", "text": "does X work?", "question_type": "causal"}]}

SCOPE = {"task_id": TASK, "databases": ["scopus"],
        "filters_for_query": {"date_from": "2015", "languages": ["en"]},
        "criteria_for_screening": ["adults"]}


# ---- contract ---------------------------------------------------------------

def test_research_questions_contract_is_registered_and_ok_fail():
    contracts.load_contracts()
    assert contracts.is_registered("research_questions@1")
    assert contracts.validate(PROTOCOL_QUESTIONS, "research_questions@1")["ok"]
    missing_type = {"task_id": TASK, "questions": [{"id": "q1", "text": "does X work?"}]}
    assert not contracts.validate(missing_type, "research_questions@1")["ok"]


def test_research_questions_is_superset_of_research_questions_input():
    """Dropping question_type from a valid research_questions@1 instance yields a valid
    research_questions_input@1 instance — the "superset-compatible shape" the ticket asks for."""
    contracts.load_contracts()
    stripped = {"task_id": PROTOCOL_QUESTIONS["task_id"],
                "questions": [{"id": q["id"], "text": q["text"]}
                             for q in PROTOCOL_QUESTIONS["questions"]]}
    assert contracts.validate(stripped, "research_questions_input@1")["ok"]


# ---- front door: standalone path is unchanged --------------------------------

def test_front_door_standalone_unchanged(sragents_tmp):
    out = io.front_door(STANDALONE)
    assert out["search_scope_ref"] is None
    assert out["execution_profile"] == "search_v1"
    assert artifacts.hydrate(out["ref"]) == STANDALONE


# ---- front door: protocol-fed path --------------------------------------------

def test_front_door_protocol_fed_inline(sragents_tmp):
    out = io.front_door(research_questions=PROTOCOL_QUESTIONS, search_scope=SCOPE)
    assert out["execution_profile"] == "search_v1_protocol_fed"
    assert out["search_scope_ref"]
    assert contracts.validate(artifacts.hydrate(out["search_scope_ref"]), "search_scope@1")["ok"]
    normalized = artifacts.hydrate(out["ref"])
    assert contracts.validate(normalized, "research_questions_input@1")["ok"]
    assert normalized == STANDALONE   # question_type dropped, same shape as the standalone bundle


def test_front_door_protocol_fed_by_ref(sragents_tmp):
    rq_ref = artifacts.store("in/rq.json", PROTOCOL_QUESTIONS)
    scope_ref = artifacts.store("in/scope.json", SCOPE)
    out = io.front_door(research_questions_ref=rq_ref, search_scope_ref=scope_ref)
    assert out["search_scope_ref"] == scope_ref
    assert artifacts.hydrate(out["ref"]) == STANDALONE


def test_front_door_protocol_fed_rejects_invalid_questions(sragents_tmp):
    bad = {"task_id": TASK, "questions": [{"id": "q1", "text": "x"}]}  # missing question_type
    with pytest.raises(ValueError):
        io.front_door(research_questions=bad, search_scope=SCOPE)


def test_front_door_protocol_fed_requires_both_halves(sragents_tmp):
    with pytest.raises(ValueError):
        io.front_door(research_questions=PROTOCOL_QUESTIONS)
    with pytest.raises(ValueError):
        io.front_door(search_scope=SCOPE)


# ---- snapshot equality: protocol-fed produces the same internal shape ---------

def test_protocol_fed_matches_standalone_internal_shape(sragents_tmp):
    standalone_ref = io.front_door(STANDALONE)["ref"]
    protocol_ref = io.front_door(research_questions=PROTOCOL_QUESTIONS, search_scope=SCOPE)["ref"]
    assert artifacts.hydrate(standalone_ref) == artifacts.hydrate(protocol_ref)


# ---- graph_check rule 3: two possible boundary inputs, actually exercised ----

def test_manifest_declares_research_questions_as_alternate_boundary_input():
    m = graphs.load("search")
    assert m["alternate_input_contracts"].get("research_questions@1")


def test_rule3_passes_because_sr_a01_input_contract_is_the_single_normalized_boundary():
    """The real graph only ever declares ONE node-level boundary (sr-a01's input_contract stays
    research_questions_input@1, per issue #7's "sr-a01..sr-a06 unchanged" requirement) — both
    front-door shapes are normalized into that one contract before sr-a01 ever runs. Prove rule 3
    is genuinely exercised (not vacuously skipped) by showing it would REJECT sr-a01 if it instead
    declared the un-normalized research_questions@1 as its input_contract directly — i.e.
    normalization, not a graph_check special case, is what makes "two possible boundary inputs"
    safe."""
    m = graphs.load("search")
    contracts.load_contracts()
    assert graph_check.check(m, registered_contracts=contracts.registered_names()) == []

    broken = copy.deepcopy(m)
    graphs.node(broken, "sr-a01-select-framework")["input_contract"] = "research_questions@1"
    errors = graph_check.check(broken, registered_contracts=contracts.registered_names())
    assert any(e.startswith("rule3:") and "sr-a01-select-framework" in e for e in errors), errors
