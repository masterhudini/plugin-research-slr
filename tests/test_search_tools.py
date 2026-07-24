"""F4 MCP tool tests: registry completeness, deterministic pipeline on mocks, OpenAlex offline.

Runs fully offline (SRAGENTS_OFFLINE=1). Every produced artifact is re-validated against its
contract; refs are stored under the tmp SRAGENTS_HOME."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import artifacts, contracts, graphs

MOCKS = Path(__file__).resolve().parents[1] / "mocks" / "search"


def _mock(name: str) -> dict:
    return json.loads((MOCKS / f"{name}.json").read_text())


@pytest.fixture()
def srv(sragents_tmp, monkeypatch):
    monkeypatch.setenv("SRAGENTS_OFFLINE", "1")
    import importlib
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts" / "mcp"))
    for name in [m for m in list(sys.modules) if m.startswith("mcp.") or m == "mcp"]:
        sys.modules.pop(name, None)
    module = importlib.import_module("mcp.search_server")
    contracts.load_contracts()
    return module


def _store(rel, payload):
    return artifacts.store(rel, payload)


def _valid(ref, contract):
    payload = artifacts.hydrate(ref)
    res = contracts.validate(payload, contract)
    assert res["ok"], res["errors"]
    return payload


# ---- registry ------------------------------------------------------------

def test_tools_list_matches_graph_operations(srv):
    names = {t["name"] for t in srv.TOOLS}
    assert names == set(srv.DISPATCH)
    ops = set()
    for node in graphs.nodes(graphs.load("search")):
        ops.update((node.get("operations") or {}).values())
    # every op has a tool; the only non-node tool is the graph boundary front door
    assert names == ops | {"search_front_door"}
    # inputSchema is well-formed
    for tool in srv.TOOLS:
        assert tool["inputSchema"]["type"] == "object"


def test_handle_tools_list_over_jsonrpc(srv):
    resp = srv.HANDLE({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(resp["result"]["tools"]) == 38   # 37 graph ops + search_front_door


# ---- deterministic query pipeline ---------------------------------------

def test_deterministic_pipeline_produces_valid_artifacts(srv):
    syn_ref = _store("in/synonym_table.json", _mock("synonym_table"))
    scope_ref = _store("in/search_scope.json", _mock("search_scope"))
    cons_ref = _store("in/consolidated_concepts.json", _mock("consolidated_concepts"))

    enr = srv.DISPATCH["search_openalex_enrich"]({"synonym_table_ref": syn_ref, "mock": _mock("openalex_topics_mock")})
    enriched = _valid(enr["ref"], "enriched_synonym_table@1")
    provenances = {t["provenance"] for c in enriched["concepts"] for t in c["terms"]}
    assert provenances == {"llm", "openalex"}  # mock injected OpenAlex terms

    plan_res = srv.DISPATCH["search_build_boolean"]({"enriched_ref": enr["ref"], "scope_ref": scope_ref,
                                  "consolidated_ref": cons_ref})
    plan = _valid(plan_res["ref"], "boolean_plan@1")
    block_ids = {b["concept_id"] for b in plan["blocks"]}
    assert block_ids == {"c_pop", "c_int"}  # c_out is query_block:false -> screened, not searched
    assert '"young people"' in plan["blocks"][0]["or_terms"]  # phrase quoted

    query_refs = []
    for db in ("scopus", "wos", "gscholar", "openalex"):
        r = srv.DISPATCH[f"search_query_build_{db}"]({"boolean_ref": plan_res["ref"]})
        dq = _valid(r["ref"], "database_query@1")
        assert dq["database"] == db and dq["char_count"] == len(dq["query_string"])
        query_refs.append(r["ref"])
    assert "TITLE-ABS-KEY(" in artifacts.hydrate(query_refs[0])["query_string"]

    agg = srv.DISPATCH["search_queries_aggregate"]({"query_refs": query_refs})
    queries = _valid(agg["ref"], "database_queries@1")
    assert len(queries["queries"]) == 4


def test_query_edit_toggle_and_exclusion(srv):
    syn_ref = _store("in/synonym_table.json", _mock("synonym_table"))
    scope_ref = _store("in/search_scope.json", _mock("search_scope"))
    cons_ref = _store("in/consolidated_concepts.json", _mock("consolidated_concepts"))
    enr = srv.DISPATCH["search_openalex_enrich"]({"synonym_table_ref": syn_ref})  # offline, no mock
    edit = {"task_id": "t-demo", "raw_request": "drop c_int, exclude reviews",
            "ops": [{"action": "toggle_query_block", "concept_id": "c_int", "value": False},
                    {"action": "add_exclusion", "term": "review"}]}
    edit_ref = _store("in/query_edit.json", edit)
    plan_res = srv.DISPATCH["search_build_boolean"]({"enriched_ref": enr["ref"], "scope_ref": scope_ref,
                                  "consolidated_ref": cons_ref, "query_edit_ref": edit_ref})
    plan = artifacts.hydrate(plan_res["ref"])
    assert {b["concept_id"] for b in plan["blocks"]} == {"c_pop"}  # c_int toggled off
    assert "review" in plan["exclusions"]


# ---- OpenAlex offline / mock --------------------------------------------

def test_openalex_enrich_offline_fails_open(srv):
    syn_ref = _store("in/synonym_table.json", _mock("synonym_table"))
    enr = srv.DISPATCH["search_openalex_enrich"]({"synonym_table_ref": syn_ref})  # offline, no mock
    enriched = _valid(enr["ref"], "enriched_synonym_table@1")
    assert any("offline" in w for w in enriched["warnings"])
    provenances = {t["provenance"] for c in enriched["concepts"] for t in c["terms"]}
    assert provenances == {"llm"}  # no OpenAlex terms added offline


def test_openalex_count_offline_and_mock(srv):
    dq = {"task_id": "t", "query_mode": "unified",
          "queries": [{"database": "openalex", "query_string": "x", "char_count": 1}]}
    dq_ref = _store("in/dq.json", dq)
    offline = srv.DISPATCH["search_openalex_count"]({"database_queries_ref": dq_ref})
    assert offline["hit_counts"]["openalex_total"] is None
    mocked = srv.DISPATCH["search_openalex_count"]({"database_queries_ref": dq_ref, "mock": _mock("openalex_count_mock")})
    assert mocked["hit_counts"]["openalex_total"] == 1234


# ---- coverage (isolation-safe feedback) ---------------------------------

def test_coverage_check_and_sanitized_feedback(srv):
    syn_ref = _store("in/synonym_table.json", _mock("synonym_table"))
    scope_ref = _store("in/search_scope.json", _mock("search_scope"))
    cons_ref = _store("in/consolidated_concepts.json", _mock("consolidated_concepts"))
    enr = srv.DISPATCH["search_openalex_enrich"]({"synonym_table_ref": syn_ref, "mock": _mock("openalex_topics_mock")})
    plan_res = srv.DISPATCH["search_build_boolean"]({"enriched_ref": enr["ref"], "scope_ref": scope_ref,
                                  "consolidated_ref": cons_ref})
    seed_ref = _store("in/seed_terms.json", _mock("seed_terms"))
    out = srv.DISPATCH["search_coverage_check"]({"seed_terms_ref": seed_ref, "boolean_ref": plan_res["ref"]})
    report = _valid(out["coverage_report"]["ref"], "coverage_report@1")
    feedback = _valid(out["coverage_feedback"]["ref"], "coverage_feedback@1")
    assert report["summary"] == {"covered": 1, "total": 2}  # s1 covered, s2 misses c_int
    under = {u["concept_id"] for u in feedback["under_covered_concepts"]}
    assert under == {"c_int"}
    # sanitized: feedback carries no seed literals
    blob = json.dumps(feedback).lower()
    assert "mindfulness" not in blob and "young people" not in blob


# ---- seed extract (degraded / override) + audit + trace ------------------

def test_seed_extract_with_text_override(srv):
    intake = {"task_id": "t", "scaffold_dir": "knowledge/seeds/t",
              "seeds": [{"original_path": "/x/a.pdf", "scaffold_path": "knowledge/seeds/t/a.pdf"}]}
    intake_ref = _store("in/seed_intake.json", intake)
    out = srv.DISPATCH["search_seed_extract"]({"seed_intake_ref": intake_ref,
                                "text_overrides": {"a.pdf": "hello world"}})
    ref = out["produced"][0]["ref"]
    payload = _valid(ref, "pdf_extract_result@1")
    assert payload["extraction_status"] == "ok" and payload["pages"][0]["text"] == "hello world"


def test_query_audit_and_trace(srv):
    a = srv.DISPATCH["search_query_audit"]({"event": {"database": "scopus", "state": "systemCreated"}, "task_id": "t"})
    _valid(a["ref"], "query_audit@1")
    b = srv.DISPATCH["search_query_audit"]({"event": {"database": "scopus", "state": "userAccepted",
                                   "raw_request": "ok"}, "task_id": "t"})
    audit = _valid(b["ref"], "query_audit@1")
    assert len(audit["per_query"][0]["events"]) == 2
    t = srv.DISPATCH["search_trace"]({"entry": {"node": "user-framework-gate", "action": "approve"}})
    assert t["ok"] and t["count"] == 1


# ---- gate finalize route_back semantics ----------------------------------

def test_framework_finalize_approve_and_route_back(srv):
    framed = {"task_id": "t", "framework": "pico", "questions": []}
    framed_ref = _store("in/framed.json", framed)
    approved = srv.DISPATCH["search_framework_finalize"]({"decisions": {"framing_decision": "approve"},
                                       "framed_question_ref": framed_ref})
    assert "approved_ref" in approved
    rb = srv.DISPATCH["search_framework_finalize"]({"decisions": {"framing_decision": "revise_decomposition"},
                                 "framed_question_ref": framed_ref})
    assert rb["route_back"]["target"] == "sr-a02-decompose-questions"


def test_strategy_finalize_iterate_routes_back(srv):
    out = srv.DISPATCH["search_strategy_finalize"]({"decisions": {"coverage_gap_handling": "iterate_synonyms"}})
    assert out["route_back"]["target"] == "sr-a03-build-synonyms"
    assert out["route_back"]["via_contract"] == "coverage_feedback@1"


def test_strategy_finalize_drops_consolidated_concepts(srv):
    dq_ref = _store("in/dq.json", {"task_id": "t", "query_mode": "unified",
                                   "queries": [{"database": "scopus", "query_string": "x",
                                               "char_count": 1}]})
    out = srv.DISPATCH["search_strategy_finalize"]({
        "decisions": {}, "task_id": "t", "framework": "pico",
        "database_queries_ref": dq_ref,
        "consolidated_ref": _store("in/consolidated_concepts.json", _mock("consolidated_concepts")),
    })
    strategy = _valid(out["ref"], "approved_search_strategy@1")
    assert "consolidated_concepts" not in strategy
