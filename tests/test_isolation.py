"""F9: seed isolation — forbidden nodes never receive restricted seed artifacts.

Three layers: the ``SearchSpec.isolation_filter`` unit seam, a full flow run recording every
``ctx.upstream`` handed to every node (including the coverage route_back iteration), and a
literal-leak check on what sr-a03 actually sees in the loop.
"""
from __future__ import annotations

import json

import pytest

import test_flow_stub as scenario


@pytest.fixture()
def flow_env(sragents_tmp, monkeypatch):
    monkeypatch.setenv("SRAGENTS_OFFLINE", "1")
    from search import search_flow
    return search_flow


def test_isolation_filter_drops_restricted_for_every_forbidden_node(flow_env):
    refs = {"framed_question@1": "artifact://x", **{k: f"artifact://{k}" for k in flow_env._RESTRICTED}}
    assert flow_env._FORBIDDEN and flow_env._RESTRICTED           # guards wired from the graph
    for name in flow_env._FORBIDDEN:
        filtered = flow_env.SPEC.isolation_filter({"name": name}, refs)
        assert not (set(filtered) & flow_env._RESTRICTED), name
        assert filtered["framed_question@1"] == "artifact://x"    # non-restricted refs survive
    kept = flow_env.SPEC.isolation_filter({"name": "sr-a04-seed-fields"}, refs)
    assert flow_env._RESTRICTED <= set(kept)                      # allowed zone keeps them


def test_no_seed_refs_reach_forbidden_nodes_across_full_run(flow_env, sragents_tmp):
    seen: dict[str, list[set]] = {}
    inner = scenario.make_runner(flow_env, {})

    def recording_runner(node, ctx, log):
        seen.setdefault(node["name"], []).append(set(ctx.get("upstream") or {}))
        return inner(node, ctx, log)

    visits = {}

    def handler(node, report):
        name = node["name"]
        visits[name] = visits.get(name, 0) + 1
        if name == "user-search-gate" and visits[name] == 1:
            return {"coverage_gap_handling": "iterate_synonyms"}  # exercise the loop too
        return dict(scenario.GATE_DECISIONS[name])

    out = flow_env.run(scenario._input_ref(flow_env, sragents_tmp), node_runner=recording_runner,
                       gate_handler=handler, options=scenario.OPTS)
    assert out["status"] == "completed"

    for name, upstream_sets in seen.items():
        if name in flow_env._FORBIDDEN:
            for upstream in upstream_sets:
                assert not (upstream & flow_env._RESTRICTED), \
                    f"seed artifacts leaked into forbidden node {name}: {upstream & flow_env._RESTRICTED}"
    # the loop actually ran a03 twice and the seed mapper exactly once
    assert len(seen["sr-a03-build-synonyms"]) == 2
    assert len(seen["sr-a04-seed-fields"]) == 1


def test_coverage_feedback_carries_no_seed_literals(flow_env, sragents_tmp):
    captured = {}
    inner = scenario.make_runner(flow_env, {})

    def runner(node, ctx, log):
        if node["name"] == "sr-a03-build-synonyms" and (ctx["input"] or {}).get("coverage_feedback"):
            captured["a03_iteration_input"] = ctx["input"]
        return inner(node, ctx, log)

    visits = {}

    def handler(node, report):
        name = node["name"]
        visits[name] = visits.get(name, 0) + 1
        if name == "user-search-gate" and visits[name] == 1:
            return {"coverage_gap_handling": "iterate_synonyms"}
        return dict(scenario.GATE_DECISIONS[name])

    out = flow_env.run(scenario._input_ref(flow_env, sragents_tmp), node_runner=runner,
                       gate_handler=handler, options=scenario.OPTS)
    assert out["status"] == "completed"
    assert "a03_iteration_input" in captured                     # the loop delivered feedback

    blob = json.dumps(captured["a03_iteration_input"]).lower()
    # nothing seed-specific: no filename, no distinctive phrases from the seed's text
    assert scenario.SEED_FILE not in blob
    for literal in ("randomized trial", "stress reduction", "secondary school"):
        assert literal not in blob, f"seed literal {literal!r} leaked into a03 context"
    fb = captured["a03_iteration_input"]["coverage_feedback"]
    assert {g["concept_id"] for g in fb["under_covered_concepts"]} == {"c_pop"}
