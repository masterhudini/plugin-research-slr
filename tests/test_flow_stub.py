"""F5 flow harness: full graph on a mock NodeRunner (no LLM, offline).

Covers the F5 Definition of Done: a full run to ``approved_search_strategy@1``, pause/resume at a
user-gate via checkpoint + decisions, and the coverage route_back (search-gate ``iterate_synonyms``)
that re-runs synonyms→queries but CACHE-SKIPS the seed nodes. Also asserts seed isolation on every
``ctx.upstream`` the runner receives.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

TASK = "t-flow"
SEED_FILE = "seed1.pdf"
SEED_TEXT = ("Mindfulness-based stress reduction for teenagers: a randomized trial of "
             "mindfulness training and anxiety outcomes in secondary school students.")

RQI = {
    "task_id": TASK,
    "questions": [{"id": "q1", "text": "Does mindfulness reduce anxiety in adolescents?"}],
}

CONCEPTS = [
    {"concept_id": "c_pop", "label": "adolescents", "query_block": True},
    {"concept_id": "c_int", "label": "mindfulness", "query_block": True},
    {"concept_id": "c_out", "label": "anxiety", "query_block": False},
]

GATE_DECISIONS = {
    "user-framework-gate": {"framing_decision": "approve"},
    "user-scope-gate": {"select_databases": ["scopus", "openalex"],
                        "set_eligibility_filters": {"date_from": "2010", "languages": ["en"]},
                        "criteria_for_screening": ["adolescent population"]},
    "user-query-gate": {"refine_query": "approve"},
    "user-seed-gate": {"moved": [{"original": f"/nowhere/{SEED_FILE}",
                                  "scaffold": f"/isolated/seeds/{TASK}/{SEED_FILE}"}]},
    "user-search-gate": {"coverage_gap_handling": "accept_gaps"},
}


@pytest.fixture()
def flow_env(sragents_tmp, monkeypatch):
    monkeypatch.setenv("SRAGENTS_OFFLINE", "1")
    from search import search_flow
    return search_flow


def _synonym_table(consolidated, coverage_feedback):
    """Mock a03: 1 term per concept; a coverage re-run broadens the under-covered concept."""
    base = {"c_pop": ["adolescents"], "c_int": ["mindfulness"], "c_out": ["anxiety"]}
    if coverage_feedback:
        for gap in coverage_feedback.get("under_covered_concepts", []):
            if gap["concept_id"] == "c_pop":
                base["c_pop"].append("teenagers")
    return {"task_id": consolidated["task_id"], "concepts": [
        {"concept_id": cid, "terms": [{"term": t, "kind": "synonym"} for t in terms]}
        for cid, terms in base.items()
    ]}


def make_runner(search_flow, calls):
    """Artifact-producing NodeRunner + seed-isolation assertion on every ctx.upstream."""
    forbidden = search_flow._FORBIDDEN
    restricted = search_flow._RESTRICTED

    def runner(node, ctx, log):
        name = node["name"]
        calls[name] = calls.get(name, 0) + 1
        if name in forbidden:
            leaked = restricted & set(ctx.get("upstream") or {})
            assert not leaked, f"seed artifacts {leaked} leaked into forbidden node {name}"
        inp = ctx.get("input") or {}

        if name == "sr-a01-select-framework":
            artifact = {"task_id": inp["task_id"], "framework": "pico",
                        "rationale": "intervention/outcome question",
                        "heterogeneity_flag": False,
                        "per_question_fit": [{"question_id": "q1", "fits": True}]}
        elif name == "sr-a02-decompose-questions":
            q = inp["question"]
            artifact = {"task_id": inp["task_id"], "question_id": q["id"], "framework": inp["framework"],
                        "slots": {"population": "adolescents", "intervention": "mindfulness",
                                  "comparison": None, "outcome": "anxiety"}}
        elif name == "sr-a05-analyze-questions":
            artifact = {"task_id": TASK, "overall_verdict": "ok", "per_question": [
                {"question_id": "q1", "atomic": True, "answerable": True, "recommendations": []}]}
        elif name == "sr-a06-consolidate-concepts":
            artifact = {"task_id": TASK, "concepts": CONCEPTS}
        elif name == "sr-a03-build-synonyms":
            artifact = _synonym_table(inp["consolidated_concepts"], inp.get("coverage_feedback"))
        elif name == "sr-a04-seed-fields":
            artifact = {"seed_id": inp["filename"], "title": inp["text"][:60],
                        "abstract": inp["text"], "keywords": []}
        else:
            raise AssertionError(f"unexpected agent node {name!r}")
        return {"status": "ok", "artifact": artifact, "summary": name, "issues": []}

    return runner


def _input_ref(search_flow, tmp_path):
    src = tmp_path / "rqi.json"
    src.write_text(json.dumps(RQI), encoding="utf-8")
    return search_flow.front_door(str(src))["ref"]


OPTS = {"seed_texts": {SEED_FILE: SEED_TEXT}}


def test_full_run_reaches_approved_strategy(flow_env, sragents_tmp):
    from core import artifacts, contracts
    calls = {}
    handler = lambda node, report: dict(GATE_DECISIONS[node["name"]])  # noqa: E731
    out = flow_env.run(_input_ref(flow_env, sragents_tmp), node_runner=make_runner(flow_env, calls),
                       gate_handler=handler, options=OPTS)

    assert out["status"] == "completed"
    strategy = artifacts.hydrate(out["output_ref"])
    assert contracts.validate(strategy, "approved_search_strategy@1")["ok"]
    assert "consolidated_concepts" not in strategy   # boundary output cleanup: dropped, not inlined
    assert strategy["framework"] == "pico"
    assert strategy["not_executed"] is True
    dbs = [q["database"] for q in strategy["final_queries"]["queries"]]
    assert dbs == ["scopus", "openalex"]                    # scope gate limited the databases
    assert "anxiety" not in json.dumps(strategy["final_queries"])   # c_out is screened, not searched
    assert strategy["query_audit"]["per_query"]             # PRISMA-S raw material present
    assert strategy["prisma_s_log"]["entries"]              # gate trace recorded
    assert out["handoff"]["schema_version"] == "approved_search_strategy@1"
    assert artifacts.hydrate(out["handoff"]["ref"]) == strategy   # handoffs/ copy of the approved bundle
    assert calls["sr-a02-decompose-questions"] == 1         # 1 question -> 1 fanout task
    assert calls["sr-a04-seed-fields"] == 1


def test_protocol_fed_run_skips_user_scope_gate(flow_env, sragents_tmp):
    """issue #7: a protocol-fed run (research_questions@1 + search_scope@1 already approved)
    never visits user-scope-gate — execution_profiles.skip_nodes bypasses it — while still
    honoring the pre-supplied search_scope@1 downstream (database selection)."""
    from core import artifacts, contracts
    from search.common import io

    protocol_questions = {"task_id": TASK, "questions": [
        {"id": "q1", "text": "Does mindfulness reduce anxiety in adolescents?",
         "question_type": "causal"}]}
    scope = {"task_id": TASK, "databases": ["scopus", "openalex"],
            "filters_for_query": {"date_from": "2010", "languages": ["en"]},
            "criteria_for_screening": ["adolescent population"]}
    front = io.front_door(research_questions=protocol_questions, search_scope=scope)
    assert front["execution_profile"] == "search_v1_protocol_fed"
    assert front["search_scope_ref"]

    gates_visited = []

    def handler(node, report):
        gates_visited.append(node["name"])
        return dict(GATE_DECISIONS[node["name"]])

    calls = {}
    out = flow_env.run(front["ref"], node_runner=make_runner(flow_env, calls), gate_handler=handler,
                       options=OPTS, search_scope_ref=front["search_scope_ref"],
                       execution_profile=front["execution_profile"])

    assert out["status"] == "completed"
    assert "user-scope-gate" not in gates_visited
    strategy = artifacts.hydrate(out["output_ref"])
    assert contracts.validate(strategy, "approved_search_strategy@1")["ok"]
    dbs = [q["database"] for q in strategy["final_queries"]["queries"]]
    assert dbs == ["scopus", "openalex"]   # pre-supplied search_scope@1 honored downstream


def test_pause_and_resume_at_gates(flow_env, sragents_tmp):
    from core import artifacts
    calls = {}
    runner = make_runner(flow_env, calls)
    ref = _input_ref(flow_env, sragents_tmp)

    paused = flow_env.run(ref, node_runner=runner, pause_on_gate=True, options=OPTS)
    assert paused["status"] == "awaiting_user"
    assert paused["node"] == "user-framework-gate"
    assert paused["report"]["report"]["framework_choice"]["framework"] == "pico"
    token = paused["resume_token"]
    assert token

    # a fresh process would reload the checkpoint the same way
    resumed = flow_env.run(resume_token=token, node_runner=runner, pause_on_gate=True,
                           decisions={"user-framework-gate": GATE_DECISIONS["user-framework-gate"]},
                           options=OPTS)
    assert resumed["status"] == "awaiting_user"
    assert resumed["node"] == "user-scope-gate"
    assert resumed["resume_token"] == token

    done = flow_env.run(resume_token=token, node_runner=runner, pause_on_gate=True,
                        decisions={k: dict(v) for k, v in GATE_DECISIONS.items()}, options=OPTS)
    assert done["status"] == "completed"
    assert artifacts.hydrate(done["output_ref"])["task_id"] == TASK
    assert calls["sr-a01-select-framework"] == 1            # pre-gate nodes never re-ran


def test_coverage_route_back_skips_seed_nodes(flow_env, sragents_tmp):
    from core import artifacts
    calls = {}
    gate_visits = {}

    def handler(node, report):
        name = node["name"]
        gate_visits[name] = gate_visits.get(name, 0) + 1
        if name == "user-search-gate" and gate_visits[name] == 1:
            cov = report["report"]["coverage_report"]["summary"]
            assert cov["covered"] == 0                       # 'adolescents' misses the seed text
            return {"coverage_gap_handling": "iterate_synonyms"}
        return dict(GATE_DECISIONS[name])

    out = flow_env.run(_input_ref(flow_env, sragents_tmp), node_runner=make_runner(flow_env, calls),
                       gate_handler=handler, options=OPTS)

    assert out["status"] == "completed"
    assert gate_visits["user-search-gate"] == 2
    assert gate_visits["user-seed-gate"] == 1               # cache: seeds not re-collected
    assert gate_visits["user-query-gate"] == 2              # rebuilt queries re-approved
    assert calls["sr-a03-build-synonyms"] == 2              # route_back target re-ran
    assert calls["sr-a04-seed-fields"] == 1                 # cache: seed fields not re-extracted

    strategy = artifacts.hydrate(out["output_ref"])
    assert strategy["coverage_report"]["summary"] == {"covered": 1, "total": 1}
    scopus = strategy["final_queries"]["queries"][0]["query_string"]
    assert "teenagers" in scopus                            # broadened by the feedback loop
    assert SEED_TEXT[:30] not in json.dumps(strategy["final_queries"])  # no seed literals in queries
