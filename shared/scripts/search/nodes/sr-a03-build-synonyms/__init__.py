"""sr-a03: concepts (+ sanitized coverage feedback on iteration). finalize is generic."""
from __future__ import annotations

from search.common import io


def prepare(args):
    ctx = {"consolidated_concepts": io.hydrate(args["consolidated_ref"])}
    if args.get("coverage_feedback_ref"):
        ctx["coverage_feedback"] = io.hydrate(args["coverage_feedback_ref"])
    return {"context": ctx}
