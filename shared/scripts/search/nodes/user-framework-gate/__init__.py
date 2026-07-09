"""user-framework-gate: 3-part report, then approve or 3-way route_back. trace is generic."""
from __future__ import annotations

from search.common import framing, graph, io


def prepare(args):
    return {"report": framing.framework_gate_report(
        io.hydrate(args["framework_choice_ref"]),
        io.hydrate(args["framed_question_ref"]),
        io.hydrate(args["question_analysis_ref"]),
    )}


def finalize(args):
    decisions = args.get("decisions", {})
    action = decisions.get("framing_decision")
    if action and action != "approve":
        return {"route_back": graph.route_back("user-framework-gate", action), "action": action}
    framed = io.hydrate(args["framed_question_ref"])
    approved = io.produce("framed_question.approved", framed, "framed_question@1")
    return {"approved_ref": approved["ref"], "action": "approve"}
