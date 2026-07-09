"""sr-s05: static seed coverage check + sanitized concept-level feedback.

A seed is covered iff every AND-joined block has at least one matching term in its text. The
``coverage_feedback@1`` route_back signal names only under-covered CONCEPT buckets — never seed
literals — so seed isolation holds even inside the iteration loop.
"""
from __future__ import annotations

from search.common import io


def _seed_text(seed):
    parts = [seed.get("title") or "", seed.get("abstract") or ""]
    parts.extend(seed.get("keywords") or [])
    return " ".join(parts).lower()


def _strip(term):
    return term.strip().strip('"').rstrip("*").lower()


def _block_hits(text, or_terms):
    return [t for t in or_terms if _strip(t) and _strip(t) in text]


def coverage_check(seed_terms, boolean_plan):
    """Return ``(coverage_report@1, coverage_feedback@1)`` payloads."""
    task_id = seed_terms.get("task_id") or boolean_plan.get("task_id")
    blocks = boolean_plan.get("blocks", [])
    per_seed, under_covered, covered_count = [], {}, 0

    for seed in seed_terms.get("seeds", []):
        text = _seed_text(seed)
        matched, uncovered = [], []
        for block in blocks:
            hits = _block_hits(text, block.get("or_terms", []))
            if hits:
                matched.extend(hits)
            else:
                uncovered.append(block["concept_id"])
                under_covered[block["concept_id"]] = under_covered.get(block["concept_id"], 0) + 1
        covered = not uncovered and bool(blocks)
        covered_count += 1 if covered else 0
        per_seed.append({"seed_id": seed.get("seed_id"), "covered": covered,
                         "uncovered_concepts": uncovered, "matched_terms": sorted(set(matched))})

    report = {"task_id": task_id, "per_seed": per_seed,
              "summary": {"covered": covered_count, "total": len(per_seed)}}
    feedback = {"task_id": task_id, "under_covered_concepts": [
        {"concept_id": cid, "hint": "under-covered across seeds; broaden synonyms/variants"}
        for cid in sorted(under_covered, key=lambda c: (-under_covered[c], c))]}
    return report, feedback


def run(args):
    seed_terms = io.hydrate(args["seed_terms_ref"])
    plan = io.hydrate(args["boolean_ref"])
    report, feedback = coverage_check(seed_terms, plan)
    return {
        "coverage_report": io.produce("coverage_report", report, "coverage_report@1"),
        "coverage_feedback": io.produce("coverage_feedback", feedback, "coverage_feedback@1"),
    }
