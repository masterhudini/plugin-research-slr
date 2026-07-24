"""sr-x0-external-feedback-intake (issue #9): external route-back entry point for hit_feedback@1
(sr-corpus) / term_feedback@1 (sr-screen), normalizing either into coverage_feedback@1 and
re-entering at sr-a03-build-synonyms via the same route_back mechanics sr-s05-coverage-check uses.
"""
from __future__ import annotations

import pytest

from core import artifacts, contracts, graph_check, graphs

TASK = "t-ext"

HIT_FEEDBACK = {"task_id": TASK, "per_query_counts": [
    {"query_id": "scopus-1", "database": "scopus", "hit_count": 3, "signal": "too_few"},
    {"query_id": "wos-1", "database": "wos", "hit_count": 9000, "signal": "too_many"},
]}

TERM_FEEDBACK = {"task_id": TASK, "new_terms": [
    {"concept_id": "c_pop", "term": "young adults", "source_hint": "title"},
    {"concept_id": "c_pop", "term": "emerging adults", "source_hint": "abstract"},
    {"concept_id": "c_int", "term": "MBSR", "source_hint": "keywords"},
]}


# ---- contracts: validate-ok / validate-fail ----------------------------------

def test_hit_feedback_contract_ok_and_fail():
    contracts.load_contracts()
    assert contracts.validate(HIT_FEEDBACK, "hit_feedback@1")["ok"]
    bad = {"task_id": TASK, "per_query_counts": [{"query_id": "q1", "database": "scopus"}]}
    assert not contracts.validate(bad, "hit_feedback@1")["ok"]


def test_term_feedback_contract_ok_and_fail():
    contracts.load_contracts()
    assert contracts.validate(TERM_FEEDBACK, "term_feedback@1")["ok"]
    bad = {"task_id": TASK, "new_terms": [{"concept_id": "c_pop"}]}   # missing term/source_hint
    assert not contracts.validate(bad, "term_feedback@1")["ok"]


# ---- node: normalization into coverage_feedback@1 ----------------------------

@pytest.fixture()
def node(sragents_tmp):
    import importlib
    return importlib.import_module("search.nodes.sr-x0-external-feedback-intake")


def test_hit_feedback_normalizes_too_few_only(node):
    out = node.run({"hit_feedback": HIT_FEEDBACK})
    feedback = artifacts.hydrate(out["ref"])
    assert contracts.validate(feedback, "coverage_feedback@1")["ok"]
    assert feedback["task_id"] == TASK
    concept_ids = {u["concept_id"] for u in feedback["under_covered_concepts"]}
    assert concept_ids == {"query:scopus-1"}          # too_many (wos-1) is dropped, not broadened
    assert out["route_back"]["target"] == "sr-a03-build-synonyms"
    assert out["route_back"]["via_contract"] == "coverage_feedback@1"


def test_term_feedback_normalizes_grouped_by_concept(node):
    out = node.run({"term_feedback": TERM_FEEDBACK})
    feedback = artifacts.hydrate(out["ref"])
    assert contracts.validate(feedback, "coverage_feedback@1")["ok"]
    by_concept = {u["concept_id"]: u["hint"] for u in feedback["under_covered_concepts"]}
    assert set(by_concept) == {"c_pop", "c_int"}
    assert "young adults" in by_concept["c_pop"] and "emerging adults" in by_concept["c_pop"]


def test_hit_feedback_by_ref(node, sragents_tmp):
    ref = artifacts.store("in/hit_feedback.json", HIT_FEEDBACK)
    out = node.run({"hit_feedback_ref": ref})
    assert artifacts.hydrate(out["ref"])["task_id"] == TASK


def test_rejects_invalid_hit_feedback(node):
    with pytest.raises(ValueError):
        node.run({"hit_feedback": {"task_id": TASK, "per_query_counts": [{"query_id": "q1"}]}})


def test_requires_one_feedback_shape(node):
    with pytest.raises(ValueError):
        node.run({})


# ---- graph_check: new node + contracts pass isolation and route_back rules ---

def test_graph_check_isolation_and_route_back_with_new_node():
    contracts.load_contracts()
    m = graphs.load("search")
    errors = graph_check.check(m, registered_contracts=contracts.registered_names())
    assert errors == [], errors

    iso = m["isolation"]
    assert "sr-x0-external-feedback-intake" in iso["forbidden_nodes"]
    node = graphs.node(m, "sr-x0-external-feedback-intake")
    restricted = set(iso["restricted_artifacts"])
    assert node.get("input_contract") not in restricted
    assert not (restricted & set(node.get("produces", [])))

    rb = graphs.route_back(m, "sr-x0-external-feedback-intake")
    assert rb["target"] == "sr-a03-build-synonyms"
    assert rb["via_contract"] == "coverage_feedback@1"


def test_new_node_unreachable_in_a_normal_forward_run():
    """It's positioned after the terminal user-search-gate in sequence (rule1 requires every node
    to appear there), but search_flow.run() always returns at user-search-gate, so a normal run
    never reaches it — it's only entered by calling its own tool directly."""
    m = graphs.load("search")
    assert m["sequence"][-1] == "sr-x0-external-feedback-intake"
    assert m["sequence"][-2] == "user-search-gate"
