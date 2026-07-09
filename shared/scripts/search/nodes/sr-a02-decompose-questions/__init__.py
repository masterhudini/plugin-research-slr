"""sr-a02: fanout decomposition per research question (isolated context)."""
from __future__ import annotations

from core import artifacts, contracts
from search.common import framing, io


def prepare(args):
    fc = io.hydrate(args["framework_choice_ref"])
    rq = io.hydrate(args.get("questions_ref")) or {"questions": []}
    return {"context": framing.decompose_context(fc, rq)}


def prepare_tasks(args):
    fc = io.hydrate(args["framework_choice_ref"])
    rq = io.hydrate(args.get("questions_ref")) or {"questions": []}
    return framing.decompose_tasks(fc, rq)


def partial_finalize(args):
    payload = io.artifact_from(args)
    qid = args.get("question_id") or payload.get("question_id")
    res = contracts.validate(payload, "question_decomposition@1")
    if not res["ok"]:
        raise ValueError("question_decomposition@1 invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store(f"produced/question_decomposition.{qid}.json", payload)
    return {"ref": ref, "schema_version": "question_decomposition@1"}


def aggregate(args):
    decomps = [io.hydrate(r) for r in args["refs"]]
    framework = args.get("framework") or (decomps[0].get("framework") if decomps else None)
    payload = framing.aggregate_decompositions(decomps, framework=framework,
                                               task_id=args.get("task_id"))
    return io.produce("framed_question", payload, "framed_question@1")
