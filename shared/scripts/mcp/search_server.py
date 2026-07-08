#!/usr/bin/env python3
"""MCP ``sr-search`` server: the deterministic seam behind the SLR search graph.

Every node operation in ``shared/graphs/search.graph.json`` maps to a tool here (graph_check rule
7). Tools hydrate typed ``artifact://`` refs, delegate the math to ``search/*`` pure modules, then
validate every produced artifact against its contract before storing it and returning a ref
("worker computes, tool stores"). Judgment stays in the agent ``.md`` files; this server never
reasons. Pure Python stdlib + the JSON-RPC plumbing in ``server_core``.
"""
from __future__ import annotations

import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parents[1]))  # -> shared/scripts (core, search)
sys.path.insert(0, str(_HERE.parent))      # -> shared/scripts/mcp (server_core), import-safe

from core import artifacts, contracts, graphs  # noqa: E402
from search import (  # noqa: E402
    boolean,
    coverage,
    framing,
    openalex,
    query_builders,
    seed_extract,
    trace,
)
import server_core  # noqa: E402

SERVER_INFO = {"name": "sr-search", "version": "0.1.0"}

# Contracts are registered once at import so every finalize can validate.
contracts.load_contracts()
_GRAPH = graphs.load("search")


# ---- helpers -------------------------------------------------------------

def _hydrate(ref):
    return artifacts.hydrate(ref) if ref else None


def _produce(relname: str, payload: dict, contract_ref: str) -> dict:
    """Validate ``payload`` against its contract, store it, return ``{ref, schema_version}``."""
    res = contracts.validate(payload, contract_ref)
    if not res["ok"]:
        raise ValueError(f"{contract_ref} invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store(f"produced/{relname}.json", payload)
    return {"ref": ref, "schema_version": contract_ref}


def _artifact(args: dict):
    """Extract the produced artifact payload from a finalize call (artifact | payload | envelope)."""
    if "artifact" in args:
        return args["artifact"]
    if "payload" in args:
        return args["payload"]
    env = args.get("envelope")
    if isinstance(env, dict):
        for item in env.get("produced", []):
            if isinstance(item, dict) and isinstance(item.get("payload"), dict):
                return item["payload"]
    raise ValueError("finalize call carries no artifact/payload/envelope produced payload")


def _route_back(node_name: str) -> dict | None:
    return _GRAPH.get("route_back", {}).get(node_name)


# ---- framing / analyze / consolidate (agent seams) -----------------------

def framework_select_prepare(args):
    return {"context": framing.select_context(_hydrate(args["input_ref"]))}


def framework_select_finalize(args):
    return _produce("framework_choice", _artifact(args), "framework_choice@1")


def decompose_prepare(args):
    fc = _hydrate(args["framework_choice_ref"])
    rq = _hydrate(args.get("questions_ref")) or {"questions": []}
    return {"context": framing.decompose_context(fc, rq)}


def decompose_tasks_prepare(args):
    fc = _hydrate(args["framework_choice_ref"])
    rq = _hydrate(args.get("questions_ref")) or {"questions": []}
    return framing.decompose_tasks(fc, rq)


def decompose_partial_finalize(args):
    payload = _artifact(args)
    qid = args.get("question_id") or payload.get("question_id")
    res = contracts.validate(payload, "question_decomposition@1")
    if not res["ok"]:
        raise ValueError("question_decomposition@1 invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store(f"produced/question_decomposition.{qid}.json", payload)
    return {"ref": ref, "schema_version": "question_decomposition@1"}


def decompose_aggregate(args):
    decomps = [_hydrate(r) for r in args["refs"]]
    framework = args.get("framework") or (decomps[0].get("framework") if decomps else None)
    payload = framing.aggregate_decompositions(decomps, framework=framework,
                                               task_id=args.get("task_id"))
    return _produce("framed_question", payload, "framed_question@1")


def analyze_questions_prepare(args):
    return {"context": {"framed_question": _hydrate(args["framed_question_ref"])}}


def analyze_questions_finalize(args):
    return _produce("question_analysis", _artifact(args), "question_analysis@1")


def consolidate_prepare(args):
    return {"context": {"framed_question": _hydrate(args["framed_question_ref"])}}


def consolidate_finalize(args):
    return _produce("consolidated_concepts", _artifact(args), "consolidated_concepts@1")


# ---- framework + scope gates ---------------------------------------------

def framework_gate_prepare(args):
    report = framing.framework_gate_report(
        _hydrate(args["framework_choice_ref"]),
        _hydrate(args["framed_question_ref"]),
        _hydrate(args["question_analysis_ref"]),
    )
    return {"report": report}


def framework_finalize(args):
    decisions = args.get("decisions", {})
    action = decisions.get("framing_decision")
    if action and action != "approve":
        mapping = (_route_back("user-framework-gate") or {}).get(action)
        return {"route_back": mapping, "action": action}
    framed = _hydrate(args["framed_question_ref"])
    return {"approved_ref": _produce("framed_question.approved", framed,
                                     "framed_question@1")["ref"], "action": "approve"}


def scope_gate_prepare(args):
    return {"context": {"consolidated_concepts": _hydrate(args.get("consolidated_ref"))}}


def scope_finalize(args):
    decisions = args.get("decisions", {})
    payload = {
        "task_id": args.get("task_id") or decisions.get("task_id"),
        "databases": decisions.get("select_databases", decisions.get("databases", [])),
        "filters_for_query": decisions.get("set_eligibility_filters",
                                           decisions.get("filters_for_query", {})),
        "criteria_for_screening": decisions.get("criteria_for_screening", []),
    }
    return _produce("search_scope", payload, "search_scope@1")


# ---- synonyms + deterministic query pipeline -----------------------------

def synonyms_prepare(args):
    ctx = {"consolidated_concepts": _hydrate(args["consolidated_ref"])}
    if args.get("coverage_feedback_ref"):
        ctx["coverage_feedback"] = _hydrate(args["coverage_feedback_ref"])
    return {"context": ctx}


def synonyms_finalize(args):
    return _produce("synonym_table", _artifact(args), "synonym_table@1")


def openalex_enrich(args):
    table = _hydrate(args["synonym_table_ref"])
    payload = openalex.enrich(table, mailto=args.get("mailto"), mock=args.get("mock"))
    return _produce("enriched_synonym_table", payload, "enriched_synonym_table@1")


def build_boolean(args):
    enriched = _hydrate(args["enriched_ref"])
    scope = _hydrate(args["scope_ref"])
    query_blocks = None
    if args.get("consolidated_ref"):
        query_blocks = boolean.query_blocks_from_concepts(_hydrate(args["consolidated_ref"]))
    query_edit = _hydrate(args.get("query_edit_ref")) if args.get("query_edit_ref") else None
    payload = boolean.build_boolean(enriched, scope, query_blocks=query_blocks,
                                    query_edit=query_edit)
    return _produce("boolean_plan", payload, "boolean_plan@1")


def _build_query(database, args):
    plan = _hydrate(args["boolean_ref"])
    payload = query_builders.build_for(database, plan)
    return _produce(f"database_query.{database}", payload, "database_query@1")


def query_build_scopus(args):
    return _build_query("scopus", args)


def query_build_wos(args):
    return _build_query("wos", args)


def query_build_gscholar(args):
    return _build_query("gscholar", args)


def query_build_openalex(args):
    return _build_query("openalex", args)


def queries_aggregate(args):
    queries = [_hydrate(r) for r in args["query_refs"]]
    payload = query_builders.aggregate(queries, task_id=args.get("task_id"),
                                        query_mode=args.get("query_mode", "unified"))
    return _produce("database_queries", payload, "database_queries@1")


# ---- query gate ----------------------------------------------------------

def query_gate_prepare(args):
    dq = _hydrate(args["database_queries_ref"])
    hit_counts = args.get("hit_counts") or {"openalex_total": None, "per_concept": {}}
    review = {
        "task_id": dq.get("task_id"),
        "queries": dq.get("queries", []),
        "hit_counts": hit_counts,
        "warnings": [w for q in dq.get("queries", []) for w in q.get("warnings", [])],
    }
    if args.get("term_provenance"):
        review["term_provenance"] = args["term_provenance"]
    produced = _produce("query_review", review, "query_review@1")
    return {"ref": produced["ref"], "review": review}


def openalex_count(args):
    dq = _hydrate(args["database_queries_ref"])
    return openalex.count(dq, mailto=args.get("mailto"), mock=args.get("mock"))


def query_review_finalize(args):
    decisions = args.get("decisions", {})
    action = decisions.get("refine_query", "approve")
    if action == "approve":
        return {"approved_ref": args.get("database_queries_ref"), "action": "approve"}
    edit = {
        "task_id": args.get("task_id") or decisions.get("task_id"),
        "raw_request": decisions.get("raw_request", ""),
        "ops": decisions.get("ops", []),
    }
    produced = _produce("query_edit", edit, "query_edit@1")
    mapping = (_route_back("user-query-gate") or {}).get(action)
    return {"route_back": mapping, "ref": produced["ref"], "action": action}


def query_audit(args):
    return trace.query_audit_append(args.get("event", args), task_id=args.get("task_id"))


# ---- seed gate + isolated seed pipeline ----------------------------------

def seed_gate_prepare(args):
    dq = _hydrate(args["database_queries_ref"])
    return {
        "query_snapshot": dq,
        "prompt": "Provide paths to a handful (3-5) of known-relevant PDFs spanning the review's "
                  "sub-topics; they will be moved into knowledge/seeds/<task_id>/ and kept isolated.",
    }


def seed_scaffold(args):
    return seed_extract.scaffold(args["paths"], task_id=args["task_id"])


def seed_intake_finalize(args):
    mapping = args.get("mapping", {})
    seeds = [{"original_path": m.get("original"), "scaffold_path": m.get("scaffold")}
             for m in mapping.get("moved", args.get("moved", []))]
    payload = {
        "task_id": args.get("task_id"),
        "query_snapshot": args.get("query_snapshot"),
        "scaffold_dir": mapping.get("scaffold_dir", args.get("scaffold_dir", "")),
        "seeds": seeds,
    }
    return _produce("seed_intake", payload, "seed_intake@1")


def seed_extract_run(args):
    intake = _hydrate(args["seed_intake_ref"])
    task_id = intake.get("task_id")
    overrides = args.get("text_overrides", {})
    seeds = intake.get("seeds", [])
    if args.get("seed_index") is not None:
        seeds = [seeds[args["seed_index"]]]
    produced = []
    for i, seed in enumerate(seeds):
        filename = pathlib.Path(seed.get("scaffold_path", "")).name
        payload = seed_extract.extract(seed, task_id=task_id, text_override=overrides.get(filename))
        res = contracts.validate(payload, "pdf_extract_result@1")
        if not res["ok"]:
            raise ValueError("pdf_extract_result@1 invalid: " + "; ".join(res["errors"]))
        ref = artifacts.store(f"produced/pdf_extract_result.{i}.json", payload)
        produced.append({"ref": ref, "schema_version": "pdf_extract_result@1",
                         "status": payload["extraction_status"]})
    return {"produced": produced}


def seed_fields_prepare(args):
    extract_payload = _hydrate(args["pdf_extract_ref"])
    text = " ".join(p.get("text", "") for p in extract_payload.get("pages", []))
    return {"context": {"filename": extract_payload.get("filename"), "text": text}}


def seed_fields_finalize(args):
    return _produce("seed_terms", _artifact(args), "seed_terms@1")


def coverage_check(args):
    seed_terms = _hydrate(args["seed_terms_ref"])
    plan = _hydrate(args["boolean_ref"])
    report, feedback = coverage.coverage_check(seed_terms, plan)
    report_res = _produce("coverage_report", report, "coverage_report@1")
    feedback_res = _produce("coverage_feedback", feedback, "coverage_feedback@1")
    return {"coverage_report": report_res, "coverage_feedback": feedback_res}


# ---- final gate + trace --------------------------------------------------

def gate_prepare(args):
    return {"report": {
        "database_queries": _hydrate(args.get("database_queries_ref")),
        "coverage_report": _hydrate(args.get("coverage_report_ref")),
        "query_audit": _hydrate(args.get("query_audit_ref")),
    }}


def strategy_finalize(args):
    decisions = args.get("decisions", {})
    gap = decisions.get("coverage_gap_handling", "accept_gaps")
    if gap == "iterate_synonyms":
        return {"route_back": _route_back("sr-s05-coverage-check"), "action": "iterate_synonyms"}
    if gap == "abort":
        return {"action": "abort"}
    import time
    dq = _hydrate(args["database_queries_ref"])
    payload = {
        "task_id": args.get("task_id") or dq.get("task_id"),
        "framework": args.get("framework"),
        "consolidated_concepts": _hydrate(args.get("consolidated_ref")) or {},
        "final_queries": dq,
        "filters": args.get("filters", {}),
        "exclusions": args.get("exclusions", []),
        "coverage_report": _hydrate(args.get("coverage_report_ref")),
        "query_audit": _hydrate(args.get("query_audit_ref")),
        "prisma_s_log": _hydrate(args.get("prisma_ref")) or {"entries": []},
        "not_executed": True,
        "approved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return _produce("approved_search_strategy", payload, "approved_search_strategy@1")


def search_trace(args):
    return trace.prisma_append(args.get("entry", args))


# ---- registry ------------------------------------------------------------

def _tool(name, desc, properties=None, required=None):
    schema = {"type": "object", "properties": properties or {}}
    if required:
        schema["required"] = required
    return {"name": name, "description": desc, "inputSchema": schema}


_REF = {"type": "string"}
_OBJ = {"type": "object"}
_ARR = {"type": "array"}

DISPATCH = {
    "search_framework_select_prepare": framework_select_prepare,
    "search_framework_select_finalize": framework_select_finalize,
    "search_decompose_prepare": decompose_prepare,
    "search_decompose_tasks_prepare": decompose_tasks_prepare,
    "search_decompose_partial_finalize": decompose_partial_finalize,
    "search_decompose_aggregate": decompose_aggregate,
    "search_analyze_questions_prepare": analyze_questions_prepare,
    "search_analyze_questions_finalize": analyze_questions_finalize,
    "search_consolidate_prepare": consolidate_prepare,
    "search_consolidate_finalize": consolidate_finalize,
    "search_framework_gate_prepare": framework_gate_prepare,
    "search_framework_finalize": framework_finalize,
    "search_scope_gate_prepare": scope_gate_prepare,
    "search_scope_finalize": scope_finalize,
    "search_synonyms_prepare": synonyms_prepare,
    "search_synonyms_finalize": synonyms_finalize,
    "search_openalex_enrich": openalex_enrich,
    "search_build_boolean": build_boolean,
    "search_query_build_scopus": query_build_scopus,
    "search_query_build_wos": query_build_wos,
    "search_query_build_gscholar": query_build_gscholar,
    "search_query_build_openalex": query_build_openalex,
    "search_queries_aggregate": queries_aggregate,
    "search_query_gate_prepare": query_gate_prepare,
    "search_openalex_count": openalex_count,
    "search_query_review_finalize": query_review_finalize,
    "search_query_audit": query_audit,
    "search_seed_gate_prepare": seed_gate_prepare,
    "search_seed_scaffold": seed_scaffold,
    "search_seed_intake_finalize": seed_intake_finalize,
    "search_seed_extract": seed_extract_run,
    "search_seed_fields_prepare": seed_fields_prepare,
    "search_seed_fields_finalize": seed_fields_finalize,
    "search_coverage_check": coverage_check,
    "search_gate_prepare": gate_prepare,
    "search_strategy_finalize": strategy_finalize,
    "search_trace": search_trace,
}

TOOLS = [
    _tool("search_framework_select_prepare", "sr-a01: inject questions + framework catalog.",
          {"input_ref": _REF}, ["input_ref"]),
    _tool("search_framework_select_finalize", "sr-a01: validate + store framework_choice@1.",
          {"artifact": _OBJ}),
    _tool("search_decompose_prepare", "sr-a02: chosen framework slots + questions.",
          {"framework_choice_ref": _REF, "questions_ref": _REF}, ["framework_choice_ref"]),
    _tool("search_decompose_tasks_prepare", "sr-a02 fanout: one isolated task per question.",
          {"framework_choice_ref": _REF, "questions_ref": _REF}, ["framework_choice_ref"]),
    _tool("search_decompose_partial_finalize", "sr-a02: store one question_decomposition@1.",
          {"question_id": {"type": "string"}, "artifact": _OBJ}),
    _tool("search_decompose_aggregate", "sr-a02: aggregate into framed_question@1.",
          {"refs": _ARR, "framework": {"type": "string"}, "task_id": {"type": "string"}}, ["refs"]),
    _tool("search_analyze_questions_prepare", "sr-a05: context for question analysis.",
          {"framed_question_ref": _REF}, ["framed_question_ref"]),
    _tool("search_analyze_questions_finalize", "sr-a05: store question_analysis@1.", {"artifact": _OBJ}),
    _tool("search_consolidate_prepare", "sr-a06: context for concept consolidation.",
          {"framed_question_ref": _REF}, ["framed_question_ref"]),
    _tool("search_consolidate_finalize", "sr-a06: store consolidated_concepts@1.", {"artifact": _OBJ}),
    _tool("search_framework_gate_prepare", "framework gate: 3-part report.",
          {"framework_choice_ref": _REF, "framed_question_ref": _REF, "question_analysis_ref": _REF},
          ["framework_choice_ref", "framed_question_ref", "question_analysis_ref"]),
    _tool("search_framework_finalize", "framework gate: approve or route_back.",
          {"decisions": _OBJ, "framed_question_ref": _REF}),
    _tool("search_scope_gate_prepare", "scope gate: consolidated concepts context.",
          {"consolidated_ref": _REF}),
    _tool("search_scope_finalize", "scope gate: build search_scope@1 (no seeds).", {"decisions": _OBJ}),
    _tool("search_synonyms_prepare", "sr-a03: concepts (+ sanitized coverage feedback).",
          {"consolidated_ref": _REF, "coverage_feedback_ref": _REF}, ["consolidated_ref"]),
    _tool("search_synonyms_finalize", "sr-a03: store synonym_table@1.", {"artifact": _OBJ}),
    _tool("search_openalex_enrich", "sr-s01: enrich with OpenAlex topics (fail-open/offline).",
          {"synonym_table_ref": _REF, "mailto": {"type": "string"}, "mock": _OBJ},
          ["synonym_table_ref"]),
    _tool("search_build_boolean", "sr-s02: provider-neutral boolean_plan@1.",
          {"enriched_ref": _REF, "scope_ref": _REF, "consolidated_ref": _REF,
           "query_edit_ref": _REF}, ["enriched_ref", "scope_ref"]),
    _tool("search_query_build_scopus", "sr-s03: Scopus TITLE-ABS-KEY query.", {"boolean_ref": _REF},
          ["boolean_ref"]),
    _tool("search_query_build_wos", "sr-s03: Web of Science TS= query.", {"boolean_ref": _REF},
          ["boolean_ref"]),
    _tool("search_query_build_gscholar", "sr-s03: Google Scholar (<=256) query.", {"boolean_ref": _REF},
          ["boolean_ref"]),
    _tool("search_query_build_openalex", "sr-s03: OpenAlex search query.", {"boolean_ref": _REF},
          ["boolean_ref"]),
    _tool("search_queries_aggregate", "sr-s03: aggregate into database_queries@1.",
          {"query_refs": _ARR, "task_id": {"type": "string"}, "query_mode": {"type": "string"}},
          ["query_refs"]),
    _tool("search_query_gate_prepare", "query gate: build query_review@1.",
          {"database_queries_ref": _REF, "hit_counts": _OBJ, "term_provenance": _OBJ},
          ["database_queries_ref"]),
    _tool("search_openalex_count", "query gate: OpenAlex hit-count proxy (fail-open/offline).",
          {"database_queries_ref": _REF, "mailto": {"type": "string"}, "mock": _OBJ},
          ["database_queries_ref"]),
    _tool("search_query_review_finalize", "query gate: approve or query_edit@1 route_back.",
          {"decisions": _OBJ, "database_queries_ref": _REF}),
    _tool("search_query_audit", "append a query lifecycle event to query_audit@1.", {"event": _OBJ}),
    _tool("search_seed_gate_prepare", "seed gate: query snapshot + seed request prompt.",
          {"database_queries_ref": _REF}, ["database_queries_ref"]),
    _tool("search_seed_scaffold", "seed gate: MOVE seed PDFs into knowledge/seeds/<task_id>/.",
          {"paths": _ARR, "task_id": {"type": "string"}}, ["paths", "task_id"]),
    _tool("search_seed_intake_finalize", "seed gate: store seed_intake@1.",
          {"mapping": _OBJ, "task_id": {"type": "string"}}),
    _tool("search_seed_extract", "sr-s04 fanout: pdf_extract_result@1 per seed (vendored pypdf).",
          {"seed_intake_ref": _REF, "seed_index": {"type": "integer"}, "text_overrides": _OBJ},
          ["seed_intake_ref"]),
    _tool("search_seed_fields_prepare", "sr-a04: isolated seed text context.",
          {"pdf_extract_ref": _REF}, ["pdf_extract_ref"]),
    _tool("search_seed_fields_finalize", "sr-a04: store seed_terms@1.", {"artifact": _OBJ}),
    _tool("search_coverage_check", "sr-s05: coverage_report@1 + sanitized coverage_feedback@1.",
          {"seed_terms_ref": _REF, "boolean_ref": _REF}, ["seed_terms_ref", "boolean_ref"]),
    _tool("search_gate_prepare", "final gate: queries + coverage + audit report.",
          {"database_queries_ref": _REF, "coverage_report_ref": _REF, "query_audit_ref": _REF}),
    _tool("search_strategy_finalize", "final gate: approved_search_strategy@1 or route_back.",
          {"decisions": _OBJ, "database_queries_ref": _REF}),
    _tool("search_trace", "append a PRISMA-S trace entry.", {"entry": _OBJ}),
]


def tool_names() -> set[str]:
    return set(DISPATCH)


HANDLE = server_core.make_handle(server_info=SERVER_INFO, tools=TOOLS, dispatch=DISPATCH)


def main() -> None:
    server_core.run_loop(HANDLE)


if __name__ == "__main__":
    main()
