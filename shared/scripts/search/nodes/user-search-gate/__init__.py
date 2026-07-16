"""user-search-gate: the exit. Approve -> approved_search_strategy@1, or iterate/abort route_back."""
from __future__ import annotations

import time

from search.common import graph, io, reports


def prepare(args):
    dq = io.hydrate(args.get("database_queries_ref"))
    cov = io.hydrate(args.get("coverage_report_ref"))
    audit = io.hydrate(args.get("query_audit_ref"))
    return reports.gate_payload(
        reports.search_gate(dq, cov, audit),
        report={"database_queries": dq, "coverage_report": cov, "query_audit": audit})


def finalize(args):
    decisions = args.get("decisions", {})
    gap = decisions.get("coverage_gap_handling", "accept_gaps")
    if gap == "iterate_synonyms":
        return {"route_back": graph.route_back("sr-s05-coverage-check"), "action": "iterate_synonyms"}
    if gap == "abort":
        return {"action": "abort"}
    dq = io.hydrate(args["database_queries_ref"])
    payload = {
        "task_id": args.get("task_id") or dq.get("task_id"),
        "framework": args.get("framework"),
        "consolidated_concepts": io.hydrate(args.get("consolidated_ref")) or {},
        "final_queries": dq,
        "filters": args.get("filters", {}),
        "exclusions": args.get("exclusions", []),
        "coverage_report": io.hydrate(args.get("coverage_report_ref")),
        "query_audit": io.hydrate(args.get("query_audit_ref")),
        "prisma_s_log": io.hydrate(args.get("prisma_ref")) or {"entries": []},
        "not_executed": True,
        "approved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return io.produce("approved_search_strategy", payload, "approved_search_strategy@1")
