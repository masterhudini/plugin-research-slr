"""F1 graph_check tests — real graph passes structural rules; each rule catches a real break.

Rule 3 (producer of input_contract in depends_on) is the regression guard called out in the spec
(§8a G2b): it would have caught the historical s02/a03 depends_on bugs."""
from __future__ import annotations

import copy

from core import graph_check, graphs


def _graph():
    return graphs.load("search")


def test_real_graph_passes_structural_rules():
    errors = graph_check.check(_graph())
    assert errors == [], errors


def test_rule1_breaks_on_non_topological_sequence():
    m = _graph()
    # Move the entry node to the end so a02 precedes its dependency a01.
    seq = [n for n in m["sequence"] if n != "sr-a01-select-framework"]
    seq.append("sr-a01-select-framework")
    m["sequence"] = seq
    errors = graph_check.check(m)
    assert any(e.startswith("rule1:") for e in errors), errors


def test_rule3_regression_producer_not_in_depends_on():
    m = _graph()
    # Break a03: point its input at consolidated_concepts but drop the producer from depends_on
    # (this is exactly the historical a03 depends_on bug).
    node = graphs.node(m, "sr-a03-build-synonyms")
    node["depends_on"] = ["user-scope-gate"]  # producer sr-a06 removed
    errors = graph_check.check(m)
    assert any(e.startswith("rule3:") and "sr-a03-build-synonyms" in e for e in errors), errors


def test_rule4_missing_agent_file(tmp_path):
    m = _graph()
    # Point plugin_root at an empty tree: no agents/*.md exist -> every agent node flagged.
    errors = graph_check.check(m, plugin_root=tmp_path)
    assert any(e.startswith("rule4:") for e in errors)


def test_rule5_isolation_leak_detected():
    m = _graph()
    # Force a forbidden query-design node to consume a restricted seed artifact.
    graphs.node(m, "sr-a03-build-synonyms")["input_contract"] = "seed_terms@1"
    errors = graph_check.check(m)
    assert any(e.startswith("rule5:") and "sr-a03-build-synonyms" in e for e in errors), errors


def test_rule6_route_back_target_must_exist():
    m = _graph()
    m["route_back"]["sr-s05-coverage-check"]["target"] = "no-such-node"
    errors = graph_check.check(m)
    assert any(e.startswith("rule6:") for e in errors), errors


def test_rule2_enabled_only_with_registry():
    m = _graph()
    # Registry missing 'framework_choice' -> rule2 fires; without a registry it is skipped.
    partial = {"research_questions_input", "approved_search_strategy"}
    errors = graph_check.check(m, registered_contracts=partial)
    assert any(e.startswith("rule2:") for e in errors)
    assert graph_check.check(m, registered_contracts=None) == []


def test_rule7_operations_map_to_tools():
    m = _graph()
    # A registry that omits a needed tool -> rule7 fires.
    tools = {"search_framework_select_prepare"}
    errors = graph_check.check(m, mcp_tools=tools)
    assert any(e.startswith("rule7:") for e in errors)


def test_isolation_forbidden_nodes_never_touch_restricted_in_real_graph():
    """Positive isolation assertion on the shipped graph (spec DoD)."""
    m = _graph()
    iso = m["isolation"]
    restricted = set(iso["restricted_artifacts"])
    for name in iso["forbidden_nodes"]:
        node = graphs.node(m, name)
        assert node.get("input_contract") not in restricted
        assert not (restricted & set(node.get("produces", [])))
        assert not (restricted & set(node.get("gate_report", [])))
