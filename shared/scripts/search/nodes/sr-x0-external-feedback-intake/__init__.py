"""sr-x0-external-feedback-intake: external route-back entry point (issue #9).

Accepts ``hit_feedback@1`` (sr-corpus: too few/too many hits per query — not built yet) or
``term_feedback@1`` (sr-screen: new terms screening surfaced — not built yet), and normalizes
either into the SAME ``coverage_feedback@1`` shape the internal ``sr-s05-coverage-check``
route_back already produces, so ``sr-a03-build-synonyms`` needs no second revision path.
Deterministic, no seed access — outside the graph's forward-reachable sequence; only ever entered
by a caller invoking this node's own tool directly.
"""
from __future__ import annotations

from core import contracts
from search.common import io

ROUTE_BACK = {"target": "sr-a03-build-synonyms", "via_contract": "coverage_feedback@1"}


def _from_hit_feedback(fb: dict) -> list[dict]:
    # hit_feedback is per-QUERY, not per-concept — no query->concept crosswalk exists yet, so the
    # query is used as a best-effort concept-like bucket, and the hint says so explicitly. Only
    # too_few is a broaden-synonyms signal; too_many has no home in this schema and is dropped.
    return [
        {"concept_id": f"query:{row['query_id']}",
         "hint": f"too few hits ({row.get('hit_count')}) on {row.get('database')}; "
                "broaden synonyms/variants across the review's concepts"}
        for row in fb.get("per_query_counts", []) if row.get("signal") == "too_few"
    ]


def _from_term_feedback(fb: dict) -> list[dict]:
    by_concept: dict[str, list[str]] = {}
    for row in fb.get("new_terms", []):
        by_concept.setdefault(row["concept_id"], []).append(row["term"])
    return [
        {"concept_id": concept_id,
         "hint": f"screening surfaced new terms: {', '.join(sorted(set(terms)))}"}
        for concept_id, terms in by_concept.items()
    ]


def run(args: dict) -> dict:
    hit_ref, hit_inline = args.get("hit_feedback_ref"), args.get("hit_feedback")
    term_ref, term_inline = args.get("term_feedback_ref"), args.get("term_feedback")

    if hit_inline is not None or hit_ref:
        fb = hit_inline if hit_inline is not None else io.hydrate(hit_ref)
        res = contracts.validate(fb, "hit_feedback@1")
        if not res["ok"]:
            raise ValueError("hit_feedback@1 invalid: " + "; ".join(res["errors"]))
        under_covered = _from_hit_feedback(fb)
    elif term_inline is not None or term_ref:
        fb = term_inline if term_inline is not None else io.hydrate(term_ref)
        res = contracts.validate(fb, "term_feedback@1")
        if not res["ok"]:
            raise ValueError("term_feedback@1 invalid: " + "; ".join(res["errors"]))
        under_covered = _from_term_feedback(fb)
    else:
        raise ValueError("search_external_feedback_intake needs hit_feedback[_ref] or "
                         "term_feedback[_ref]")

    produced = io.produce("coverage_feedback", {"task_id": fb.get("task_id"),
                                                "under_covered_concepts": under_covered},
                          "coverage_feedback@1")
    return {"route_back": ROUTE_BACK, "coverage_feedback": produced, "ref": produced["ref"]}
