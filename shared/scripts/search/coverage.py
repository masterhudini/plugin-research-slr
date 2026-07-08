"""Static seed coverage check — the v1 recall test (FR-7).

A seed would be caught by the unified query iff, for EVERY AND-joined concept block, at least one of
that block's terms appears in the seed's text (title + abstract + keywords). Uncovered concepts are
the blocks with no hit. The route_back signal to build-synonyms is SANITIZED: ``coverage_feedback@1``
names only the under-covered CONCEPT buckets — never seed literals — so the synonym agent widens the
concept blind (seed isolation holds even inside the iteration loop). Pure stdlib.
"""
from __future__ import annotations


def _seed_text(seed: dict) -> str:
    parts = [seed.get("title") or "", seed.get("abstract") or ""]
    parts.extend(seed.get("keywords") or [])
    return " ".join(parts).lower()


def _strip(term: str) -> str:
    return term.strip().strip('"').rstrip("*").lower()


def _block_hits(text: str, or_terms: list[str]) -> list[str]:
    return [t for t in or_terms if _strip(t) and _strip(t) in text]


def coverage_check(seed_terms: dict, boolean_plan: dict) -> tuple[dict, dict]:
    """Return ``(coverage_report@1, coverage_feedback@1)`` payloads.

    Only ``query_block`` concepts are in ``boolean_plan.blocks`` already, so every block must be
    matched for a seed to be considered covered.
    """
    task_id = seed_terms.get("task_id") or boolean_plan.get("task_id")
    blocks = boolean_plan.get("blocks", [])
    per_seed = []
    under_covered: dict[str, int] = {}
    covered_count = 0

    for seed in seed_terms.get("seeds", []):
        text = _seed_text(seed)
        matched_terms: list[str] = []
        uncovered_concepts: list[str] = []
        for block in blocks:
            hits = _block_hits(text, block.get("or_terms", []))
            if hits:
                matched_terms.extend(hits)
            else:
                uncovered_concepts.append(block["concept_id"])
                under_covered[block["concept_id"]] = under_covered.get(block["concept_id"], 0) + 1
        covered = not uncovered_concepts and bool(blocks)
        covered_count += 1 if covered else 0
        per_seed.append({
            "seed_id": seed.get("seed_id"),
            "covered": covered,
            "uncovered_concepts": uncovered_concepts,
            "matched_terms": sorted(set(matched_terms)),
        })

    report = {
        "task_id": task_id,
        "per_seed": per_seed,
        "summary": {"covered": covered_count, "total": len(per_seed)},
    }
    feedback = {
        "task_id": task_id,
        "under_covered_concepts": [
            {"concept_id": cid, "hint": "under-covered across seeds; broaden synonyms/variants"}
            for cid in sorted(under_covered, key=lambda c: (-under_covered[c], c))
        ],
    }
    return report, feedback
