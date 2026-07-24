#!/usr/bin/env python3
"""MCP ``sr-search`` server: a thin, graph-driven dispatcher over per-node handlers.

The registry is BUILT FROM ``search.graph.json``: for every node operation ``{role: tool}`` the
server binds the tool to the node's handler (``search/nodes/<node>/`` function named after the
role), or to a generic default:

  * ``finalize`` (agents) -> validate the node's ``output_contract`` + store  (generic)
  * ``trace`` -> PRISMA-S append; ``estimate`` -> OpenAlex count; ``audit_*`` -> query_audit  (generic)
  * everything else (``prepare``, ``run``, fanout ops, gate ``finalize``) -> the node module

So graph_check rule 7 holds by construction (tool names come from the graph) and adding a node is:
edit the graph + drop a ``nodes/<node>/`` module. Judgment stays in the agent ``.md`` files; this
server never reasons. Pure Python stdlib + the JSON-RPC plumbing in ``server_core``.
"""
from __future__ import annotations

import importlib
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parents[1]))  # -> shared/scripts (core, search)
sys.path.insert(0, str(_HERE.parent))      # -> shared/scripts/mcp (server_core), import-safe

from core import contracts, graphs  # noqa: E402
from search.common import io, openalex, trace  # noqa: E402
import server_core  # noqa: E402

SERVER_INFO = {"name": "sr-search", "version": "0.1.0"}

contracts.load_contracts()          # register contracts so every finalize can validate
_GRAPH = graphs.load("search")


# ---- generic handlers (shared across nodes) ------------------------------

def _generic_finalize(output_contract: str):
    type_name = contracts.parse_ref(output_contract)[0]

    def finalize(args):
        return io.produce(type_name, io.artifact_from(args), output_contract)

    return finalize


def _generic_trace(args):
    return trace.prisma_append(args.get("entry", args))


def _generic_estimate(args):
    dq = io.hydrate(args["database_queries_ref"])
    return openalex.count(dq, mailto=args.get("mailto"), api_key=args.get("api_key"),
                          mock=args.get("mock"))


def _generic_audit(args):
    return trace.query_audit_append(args.get("event", args), task_id=args.get("task_id"))


_GENERIC = {
    "trace": _generic_trace,
    "estimate": _generic_estimate,
    "audit_created": _generic_audit,
    "audit_edit": _generic_audit,
}


# ---- registry built from the graph ---------------------------------------

def _load_node_module(node_name: str):
    try:
        return importlib.import_module(f"search.nodes.{node_name}")
    except ModuleNotFoundError:
        return None


def _resolve(node: dict, role: str, module):
    fn = getattr(module, role, None) if module else None
    if fn is not None:
        return fn
    if role == "finalize" and node.get("output_contract"):
        return _generic_finalize(node["output_contract"])
    return _GENERIC.get(role)


def _front_door(args):
    """Graph boundary (no node): standalone research_questions_input bundle, OR a protocol-fed
    research_questions@1 + search_scope@1 pair — validate + store either, return {ref, task_id,
    search_scope_ref, execution_profile}."""
    protocol_keys = ("research_questions", "research_questions_ref", "search_scope", "search_scope_ref")
    if any(args.get(k) for k in protocol_keys):
        return io.front_door(
            research_questions=args.get("research_questions"),
            research_questions_ref=args.get("research_questions_ref"),
            search_scope=args.get("search_scope"),
            search_scope_ref=args.get("search_scope_ref"))
    return io.front_door(args.get("payload") or args.get("path") or args.get("ref"))


def _finalize_schema(output_contract: str) -> dict:
    return {
        "type": "object",
        "properties": {"artifact": {
            "type": "object",
            "description": f"exactly one {output_contract} payload, as a JSON OBJECT "
                           "(not a stringified JSON)",
        }},
        "required": ["artifact"],
    }


_FRONT_DOOR_SCHEMA = {
    "type": "object",
    "properties": {
        "payload": {"type": "object",
                    "description": "inline research_questions_input@1 bundle "
                                   "{task_id, questions:[{id,text}]} — standalone, preferred"},
        "path": {"type": "string", "description": "filesystem path to a standalone bundle JSON file"},
        "ref": {"type": "string", "description": "artifact:// ref to a stored standalone bundle"},
        "research_questions": {"type": "object",
                               "description": "protocol-fed: inline research_questions@1 bundle "
                                              "{task_id, questions:[{id,text,question_type}]} — "
                                              "pass together with search_scope/search_scope_ref"},
        "research_questions_ref": {"type": "string",
                                   "description": "protocol-fed: artifact:// ref to a stored "
                                                  "research_questions@1 bundle"},
        "search_scope": {"type": "object",
                         "description": "protocol-fed: inline search_scope@1 bundle — pass "
                                        "together with research_questions/research_questions_ref"},
        "search_scope_ref": {"type": "string",
                             "description": "protocol-fed: artifact:// ref to a stored "
                                            "search_scope@1 bundle"},
    },
}


def _build_registry():
    dispatch, tools, problems = {}, [], []
    dispatch["search_front_door"] = _front_door
    tools.append({
        "name": "search_front_door",
        "description": "graph boundary :: standalone (validate and store a "
                       "research_questions_input@1 bundle: inline payload, path or artifact ref) "
                       "OR protocol-fed (research_questions@1 + search_scope@1, inline or by ref); "
                       "returns {ref, task_id, search_scope_ref, execution_profile}",
        "inputSchema": _FRONT_DOOR_SCHEMA,
    })
    for node in graphs.nodes(_GRAPH):
        name = node["name"]
        module = _load_node_module(name)
        for role, tool in (node.get("operations") or {}).items():
            handler = _resolve(node, role, module)
            if handler is None:
                problems.append(f"{name}.{role} -> {tool}")
                continue
            generic_finalize = (role == "finalize" and node.get("kind") == "agent"
                                and node.get("output_contract"))
            dispatch[tool] = handler
            tools.append({
                "name": tool,
                "description": f"{name} :: {role}"
                               + (f" — validate + store the agent's {node['output_contract']}"
                                  if generic_finalize else ""),
                "inputSchema": (_finalize_schema(node["output_contract"])
                                if generic_finalize else {"type": "object"}),
            })
    if problems:
        raise RuntimeError("unresolved node operations (no handler): " + "; ".join(problems))
    # Tools list is de-duplicated (a tool shared by two roles, e.g. query_audit, appears once).
    seen, unique_tools = set(), []
    for tool in tools:
        if tool["name"] not in seen:
            seen.add(tool["name"])
            unique_tools.append(tool)
    return dispatch, unique_tools


DISPATCH, TOOLS = _build_registry()


def tool_names() -> set[str]:
    return set(DISPATCH)


HANDLE = server_core.make_handle(server_info=SERVER_INFO, tools=TOOLS, dispatch=DISPATCH)


def main() -> None:
    server_core.run_loop(HANDLE)


if __name__ == "__main__":
    main()
