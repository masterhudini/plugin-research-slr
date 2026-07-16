"""user-query-gate: build query_review@1, then approve or emit query_edit@1 route_back.

``estimate`` (OpenAlex count), ``audit_edit`` (query_audit) and ``trace`` are served by the generic
handlers.
"""
from __future__ import annotations

from search.common import graph, io, reports


def prepare(args):
    dq = io.hydrate(args["database_queries_ref"])
    review = {
        "task_id": dq.get("task_id"),
        "queries": dq.get("queries", []),
        "hit_counts": args.get("hit_counts") or {"openalex_total": None, "per_concept": {}},
        "warnings": [w for q in dq.get("queries", []) for w in q.get("warnings", [])],
    }
    if args.get("term_provenance"):
        review["term_provenance"] = args["term_provenance"]
    produced = io.produce("query_review", review, "query_review@1")
    return reports.gate_payload(reports.query_gate(review, args.get("term_provenance")),
                                ref=produced["ref"], review=review)


def finalize(args):
    decisions = args.get("decisions", {})
    action = decisions.get("refine_query", "approve")
    if action == "approve":
        return {"approved_ref": args.get("database_queries_ref"), "action": "approve"}
    edit = {
        "task_id": args.get("task_id") or decisions.get("task_id"),
        "raw_request": decisions.get("raw_request", ""),
        "ops": decisions.get("ops", []),
    }
    produced = io.produce("query_edit", edit, "query_edit@1")
    return {"route_back": graph.route_back("user-query-gate", action),
            "ref": produced["ref"], "action": action}
