"""user-framework-gate: 3-part report, then approve or 3-way route_back. trace is generic."""
from __future__ import annotations

from search.common import framing, graph, io, reports


def prepare(args):
    fc = io.hydrate(args["framework_choice_ref"])
    fq = io.hydrate(args["framed_question_ref"])
    qa = io.hydrate(args["question_analysis_ref"])
    return reports.gate_payload(reports.framework_gate(fc, fq, qa),
                                report=framing.framework_gate_report(fc, fq, qa))


def finalize(args):
    decisions = args.get("decisions", {})
    action = decisions.get("framing_decision")
    if action and action != "approve":
        return {"route_back": graph.route_back("user-framework-gate", action), "action": action}
    framed = io.hydrate(args["framed_question_ref"])
    approved = io.produce("framed_question.approved", framed, "framed_question@1")
    return {"approved_ref": approved["ref"], "action": "approve"}
