"""user-scope-gate: eligibility filters + database selection (NO seeds). Builds search_scope@1."""
from __future__ import annotations

from search.common import io, reports


def prepare(args):
    consolidated = io.hydrate(args.get("consolidated_ref"))
    return reports.gate_payload(reports.scope_gate(consolidated),
                                context={"consolidated_concepts": consolidated})


def finalize(args):
    decisions = args.get("decisions", {})
    payload = {
        "task_id": args.get("task_id") or decisions.get("task_id"),
        "databases": decisions.get("select_databases", decisions.get("databases", [])),
        "filters_for_query": decisions.get("set_eligibility_filters",
                                           decisions.get("filters_for_query", {})),
        "criteria_for_screening": decisions.get("criteria_for_screening", []),
    }
    return io.produce("search_scope", payload, "search_scope@1")
