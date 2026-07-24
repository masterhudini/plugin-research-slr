"""SLR search-graph flow — orchestration on the core primitives (NOT the generic engine).

Drives ``search.graph.json`` node by node: builds each node's scoped context via its ``prepare``
tool, runs agents through an injected ``node_runner`` (stub / codex / Claude Task), finalizes every
artifact through the node's MCP tool, and pauses/resumes at user-gates. It enforces seed isolation
when threading ``ctx.upstream``, handles ``route_back`` (framework revise, query edit, coverage
iterate) and CACHE-SKIPS the seed nodes on a coverage re-run (their inputs are unchanged). Deterministic
mechanics live in ``search/nodes/*`` behind the MCP tools; this module only sequences them. Pure stdlib.
"""
from __future__ import annotations

import json
import pathlib as _pl
import sys as _sys
from dataclasses import dataclass, field
from typing import Callable

_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))  # -> shared/scripts

from core import artifacts, contracts, event_log, graphs, handoff, state as state_mod  # noqa: E402
from mcp import search_server  # noqa: E402

GRAPH_ID = "search"
INPUT_CONTRACT = "research_questions_input@1"
OUTPUT_CONTRACT = "approved_search_strategy@1"

contracts.load_contracts()
_GRAPH = graphs.load(GRAPH_ID)
_DISPATCH = search_server.DISPATCH
_SEQUENCE = _GRAPH["sequence"]
_ISOLATION = _GRAPH.get("isolation", {})
_RESTRICTED = set(_ISOLATION.get("restricted_artifacts", []))
_FORBIDDEN = set(_ISOLATION.get("forbidden_nodes", []))

# Seed nodes reuse their cached artifacts on a coverage re-run (projekt-techniczny §8c).
SEED_CACHE_NODES = {"user-seed-gate", "sr-s04-seed-extract", "sr-a04-seed-fields"}


# ---- spec ---------------------------------------------------------------

@dataclass
class SearchSpec:
    graph_id: str = GRAPH_ID
    input_contract: str = INPUT_CONTRACT
    output_contract: str = OUTPUT_CONTRACT

    def isolation_filter(self, node: dict, refs: dict) -> dict:
        """Drop restricted seed artifacts from a forbidden (query-designing) node's upstream."""
        if node.get("name") in _FORBIDDEN:
            return {k: v for k, v in refs.items() if k not in _RESTRICTED}
        return dict(refs)


SPEC = SearchSpec()


# ---- helpers ------------------------------------------------------------

def _node(name: str) -> dict:
    return graphs.node(_GRAPH, name)


def _op(node: dict, role: str) -> str:
    return node["operations"][role]


def _call(node: dict, role: str, args: dict):
    return _DISPATCH[_op(node, role)](args)


def _artifact_from_result(result: dict):
    if result.get("artifact") is not None:
        return result["artifact"]
    for item in result.get("produced", []) or []:
        if isinstance(item, dict) and isinstance(item.get("payload"), dict):
            return item["payload"]
    return None


def _framework_name(st) -> str | None:
    ref = st.get("framework_choice@1")
    return artifacts.hydrate(ref).get("framework") if ref else None


# ---- context assembly (which refs each node's prepare/run needs) --------

def _prepare_args(name: str, st) -> dict:
    R = st.get
    if name == "sr-a01-select-framework":
        return {"input_ref": R(INPUT_CONTRACT)}
    if name == "sr-a05-analyze-questions":
        return {"framed_question_ref": R("framed_question@1")}
    if name == "sr-a06-consolidate-concepts":
        return {"framed_question_ref": R("framed_question@1")}
    if name == "sr-a03-build-synonyms":
        args = {"consolidated_ref": R("consolidated_concepts@1")}
        if R("coverage_feedback@1"):
            args["coverage_feedback_ref"] = R("coverage_feedback@1")
        return args
    raise KeyError(f"no prepare args wiring for {name!r}")


def _run_args(name: str, st, opts: dict) -> dict:
    R = st.get
    if name == "sr-s01-openalex-enrich":
        return {"synonym_table_ref": R("synonym_table@1"), "mock": opts.get("openalex_enrich_mock"),
                "mailto": opts.get("mailto"), "api_key": opts.get("openalex_api_key")}
    if name == "sr-s02-build-boolean":
        args = {"enriched_ref": R("enriched_synonym_table@1"), "scope_ref": R("search_scope@1"),
                "consolidated_ref": R("consolidated_concepts@1")}
        if R("query_edit@1"):
            args["query_edit_ref"] = R("query_edit@1")
        return args
    if name == "sr-s05-coverage-check":
        return {"seed_terms_ref": R("seed_terms@1"), "boolean_ref": R("boolean_plan@1")}
    raise KeyError(f"no run args wiring for {name!r}")


# ---- node drivers -------------------------------------------------------

def _drive_agent(node: dict, st, node_runner: Callable, log, opts: dict) -> None:
    name = node["name"]
    if node.get("fanout") == "per_research_question":
        return _drive_fanout_questions(node, st, node_runner, log)
    if node.get("fanout") == "per_seed_document":
        return _drive_fanout_seeds(node, st, node_runner, log)
    ctx_result = _call(node, "prepare", _prepare_args(name, st))
    scoped = ctx_result.get("context", ctx_result)
    upstream = SPEC.isolation_filter(node, dict(st.refs))
    result = node_runner(node, {"input": scoped, "upstream": upstream, "run_id": st.resume_token}, log)
    artifact = _artifact_from_result(result)
    if artifact is None:
        raise ValueError(f"agent node {name!r} produced no artifact (runner returned {result.get('status')})")
    fin = _call(node, "finalize", {"artifact": artifact})
    st.put(node["output_contract"], fin["ref"])


def _drive_fanout_questions(node: dict, st, node_runner: Callable, log) -> None:
    tasks = _call(node, "prepare_tasks", {
        "framework_choice_ref": st.get("framework_choice@1"),
        "questions_ref": st.get(INPUT_CONTRACT),
    })["tasks"]
    upstream = SPEC.isolation_filter(node, dict(st.refs))
    partial_refs = []
    for task in tasks:
        result = node_runner(node, {"input": task["context"], "upstream": upstream,
                                    "run_id": st.resume_token, "fanout": True}, log)
        artifact = _artifact_from_result(result)
        if artifact is None:
            raise ValueError(f"fanout node {node['name']!r} produced no artifact for {task['question_id']!r}")
        fin = _call(node, "partial_finalize", {"question_id": task["question_id"], "artifact": artifact})
        partial_refs.append(fin["ref"])
    agg = _call(node, "aggregate", {"refs": partial_refs, "framework": _framework_name(st),
                                    "task_id": st.task_id})
    st.put(node["output_contract"], agg["ref"])


def _drive_fanout_seeds(node: dict, st, node_runner: Callable, log) -> None:
    """a04: one isolated worker per extracted seed; the flow assembles seed_terms@1."""
    extract_refs = st.get("pdf_extract_result@1") or []
    upstream = SPEC.isolation_filter(node, dict(st.refs))
    seeds = []
    for ref in extract_refs:
        ctx_result = _call(node, "prepare", {"pdf_extract_ref": ref})
        result = node_runner(node, {"input": ctx_result.get("context", ctx_result),
                                    "upstream": upstream, "run_id": st.resume_token,
                                    "fanout": True}, log)
        artifact = _artifact_from_result(result)
        if artifact is None:
            raise ValueError(f"fanout node {node['name']!r} produced no artifact for {ref!r}")
        seeds.append(artifact)
    fin = _call(node, "finalize", {"artifact": {"task_id": st.task_id, "seeds": seeds}})
    st.put(node["output_contract"], fin["ref"])


def _drive_script(node: dict, st, log, opts: dict) -> None:
    name = node["name"]
    if name == "sr-s03-build-queries":
        return _drive_build_queries(node, st, opts)
    if name == "sr-s04-seed-extract":
        produced = _call(node, "run", {"seed_intake_ref": st.get("seed_intake@1"),
                                       "text_overrides": opts.get("seed_texts", {})})["produced"]
        st.put("pdf_extract_result@1", [p["ref"] for p in produced])
        return
    if name == "sr-s05-coverage-check":
        out = _call(node, "run", _run_args(name, st, opts))
        st.put("coverage_report@1", out["coverage_report"]["ref"])
        st.put("coverage_feedback@1", out["coverage_feedback"]["ref"])
        return
    out = _call(node, "run", _run_args(name, st, opts))
    st.put(node["output_contract"], out["ref"])


def _drive_build_queries(node: dict, st, opts: dict) -> None:
    plan_ref = st.get("boolean_plan@1")
    databases = artifacts.hydrate(plan_ref).get("databases") or \
        _GRAPH["execution_profiles"]["search_v1"]["databases_supported"]
    query_refs = []
    for db in databases:
        res = _call(node, f"build_{db}", {"boolean_ref": plan_ref})
        query_refs.append(res["ref"])
        audit = _call(node, "audit_created",
                      {"event": {"database": db, "state": "systemCreated"}, "task_id": st.task_id})
        st.put("query_audit@1", audit["ref"])
    agg = _call(node, "aggregate", {"query_refs": query_refs, "task_id": st.task_id})
    st.put("database_queries@1", agg["ref"])


# ---- gate drivers -------------------------------------------------------

def _gate_prepare(node: dict, st) -> dict:
    name = node["name"]
    R = st.get
    if name == "user-framework-gate":
        return _call(node, "prepare", {"framework_choice_ref": R("framework_choice@1"),
                                       "framed_question_ref": R("framed_question@1"),
                                       "question_analysis_ref": R("question_analysis@1")})
    if name == "user-scope-gate":
        return _call(node, "prepare", {"consolidated_ref": R("consolidated_concepts@1")})
    if name == "user-query-gate":
        return _call(node, "prepare", {"database_queries_ref": R("database_queries@1")})
    if name == "user-seed-gate":
        return _call(node, "prepare", {"database_queries_ref": R("database_queries@1")})
    if name == "user-search-gate":
        return _call(node, "prepare", {"database_queries_ref": R("database_queries@1"),
                                       "coverage_report_ref": R("coverage_report@1"),
                                       "query_audit_ref": R("query_audit@1")})
    raise KeyError(f"no gate prepare wiring for {name!r}")


def _gate_finalize(node: dict, st, decisions: dict) -> dict:
    name = node["name"]
    R = st.get
    if name == "user-framework-gate":
        return _call(node, "finalize", {"decisions": decisions,
                                        "framed_question_ref": R("framed_question@1")})
    if name == "user-scope-gate":
        return _call(node, "finalize", {"decisions": decisions, "task_id": st.task_id})
    if name == "user-query-gate":
        return _call(node, "finalize", {"decisions": decisions, "task_id": st.task_id,
                                        "database_queries_ref": R("database_queries@1")})
    if name == "user-seed-gate":
        moved = decisions.get("moved") or decisions.get("provide_seed_papers") or []
        return _call(node, "finalize", {"mapping": {"moved": moved}, "task_id": st.task_id,
                                        "query_snapshot": R("database_queries@1")})
    if name == "user-search-gate":
        return _call(node, "finalize", {
            "decisions": decisions, "task_id": st.task_id,
            "framework": _framework_name(st),
            "database_queries_ref": R("database_queries@1"),
            "coverage_report_ref": R("coverage_report@1"),
            "query_audit_ref": R("query_audit@1"),
            "prisma_ref": R("prisma_s_log"),
        })
    raise KeyError(f"no gate finalize wiring for {name!r}")


# ---- front door + main loop ---------------------------------------------

def front_door(path_or_ref: str | None = None, **protocol_kwargs) -> dict:
    """Validate a research_questions_input bundle (standalone) or a research_questions@1 +
    search_scope@1 pair (protocol-fed, via ``research_questions``/``research_questions_ref`` +
    ``search_scope``/``search_scope_ref`` kwargs), store it, return ``{ref, task_id,
    search_scope_ref, execution_profile}``. See ``search.common.io.front_door``."""
    from search.common import io
    return io.front_door(path_or_ref, **protocol_kwargs)


def run(input_ref: str | None = None, *, node_runner: Callable, gate_handler: Callable | None = None,
        pause_on_gate: bool = False, resume_token: str | None = None,
        decisions: dict | None = None, options: dict | None = None, max_iterations: int = 5,
        search_scope_ref: str | None = None, execution_profile: str | None = None) -> dict:
    """Drive the search graph. See the module docstring for semantics.

    ``decisions`` is a map ``{gate_node_name: decision_dict}``. ``pause_on_gate`` checkpoints and
    returns ``awaiting_user`` at any gate lacking a decision; resume with ``resume_token`` + the
    gate's ``decisions``. ``options`` carries deterministic mock inputs (OpenAlex mocks, seed text
    overrides). ``search_scope_ref`` + ``execution_profile`` come from a protocol-fed
    ``front_door()`` call: when set, ``search_scope@1`` is pre-populated and
    ``execution_profile``'s ``skip_nodes`` (graph manifest) bypasses the nodes it names — e.g.
    ``user-scope-gate`` on the protocol-fed profile — instead of running them. Returns
    ``{status: completed, output_ref}`` on approval, ``awaiting_user`` on pause, or
    ``{status: aborted}``.
    """
    opts = options or {}
    decisions = dict(decisions or {})

    if resume_token:
        st = state_mod.State.load_checkpoint(resume_token)
    else:
        if input_ref is None:
            raise ValueError("run() needs input_ref for a fresh run (or a resume_token)")
        rqi = artifacts.hydrate(input_ref)
        res = contracts.validate(rqi, INPUT_CONTRACT)
        if not res["ok"]:
            raise ValueError(f"{INPUT_CONTRACT} invalid: " + "; ".join(res["errors"]))
        st = state_mod.State(task_id=rqi.get("task_id", "task"))
        st.put(INPUT_CONTRACT, input_ref)
        st.execution_profile = execution_profile or _GRAPH["default_execution_profile"]
        if search_scope_ref:
            st.put("search_scope@1", search_scope_ref)

    log = event_log.open_log(GRAPH_ID, run_id=st.resume_token)
    skip_nodes = set(_GRAPH["execution_profiles"][st.execution_profile].get("skip_nodes", []))

    while st.cursor < len(_SEQUENCE):
        node = _node(_SEQUENCE[st.cursor])
        name, kind = node["name"], node["kind"]

        if name in SEED_CACHE_NODES and st.get(node.get("output_contract")):
            log.append(name, "cache_skip", detail={"reason": "seed artifact unchanged"})
            st.cursor += 1
            continue

        if name in skip_nodes:
            if not st.get(node.get("output_contract")):
                raise ValueError(
                    f"execution_profile {st.execution_profile!r} skips {name!r} but its output "
                    f"{node.get('output_contract')!r} was never supplied")
            log.append(name, "profile_skip", detail={"profile": st.execution_profile})
            st.cursor += 1
            continue

        if kind == "user-gate":
            report = _gate_prepare(node, st)
            gd = decisions.get(name)
            if gd is None:
                if pause_on_gate:
                    st.save_checkpoint()
                    log.append(name, "pause", detail={"resume_token": st.resume_token})
                    return {"status": "awaiting_user", "node": name, "report": report,
                            "resume_token": st.resume_token}
                if gate_handler is None:
                    raise ValueError(f"no decision or gate_handler for gate {name!r}")
                gd = gate_handler(node, report)
            result = _gate_finalize(node, st, gd)
            decisions.pop(name, None)  # consumed; a re-run must decide again
            traced = _call(node, "trace", {"entry": {
                "node": name, "action": result.get("action", "decide"), "task_id": st.task_id}})
            if traced.get("ref"):
                st.put("prisma_s_log", traced["ref"])

            if result.get("action") == "abort":
                log.append(name, "abort")
                return {"status": "aborted", "node": name}
            if result.get("route_back"):
                mapping = result["route_back"]
                via = mapping.get("via_contract")
                if via and result.get("ref"):
                    st.put(via, result["ref"])          # e.g. query_edit@1
                st.bump_iteration("route_back")
                if st.iterations["route_back"] > max_iterations:
                    raise RuntimeError(f"route_back exceeded {max_iterations} iterations")
                log.append(name, "route_back", detail={"target": mapping["target"], "via": via})
                st.cursor = _SEQUENCE.index(mapping["target"])
                continue

            approved = result.get("approved_ref") or result.get("ref")
            if node.get("output_contract") and approved:
                st.put(node["output_contract"], approved)
            if name == "user-search-gate":
                descriptor = handoff.emit_handoff(artifacts.hydrate(approved), OUTPUT_CONTRACT,
                                                  "approved_search_strategy")
                log.append(name, "completed")
                return {"status": "completed", "output_ref": approved, "handoff": descriptor}
            st.cursor += 1

        elif kind == "agent":
            _drive_agent(node, st, node_runner, log, opts)
            st.cursor += 1

        elif kind == "script":
            _drive_script(node, st, log, opts)
            st.cursor += 1

        else:
            raise ValueError(f"unknown node kind {kind!r} for {name!r}")

    return {"status": "completed", "output_ref": st.get(OUTPUT_CONTRACT)}
