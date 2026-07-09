"""sr-s02: provider-neutral boolean plan (deterministic — no judgment).

Three layers: OR within a concept, AND across ``query_block`` concepts, and a final NOT layer
populated only by explicit ``query_edit@1`` ops from the query gate. Decisions are DATA; this node
applies them and invents nothing.
"""
from __future__ import annotations

from search.common import io
from search.common.text import dedup, quote_term


def query_blocks_from_concepts(consolidated: dict) -> dict:
    """Extract ``concept_id -> query_block`` from ``consolidated_concepts@1``."""
    return {c["concept_id"]: bool(c.get("query_block", True))
            for c in consolidated.get("concepts", [])}


def _apply_ops(concept_terms, query_blocks, exclusions, ops):
    for op in ops or []:
        action, cid, term, value = (op.get("action"), op.get("concept_id"),
                                    op.get("term"), op.get("value"))
        if action == "add_term" and cid and term:
            concept_terms.setdefault(cid, []).append(term)
        elif action == "remove_term" and cid and term:
            concept_terms[cid] = [t for t in concept_terms.get(cid, []) if t != term]
        elif action == "add_exclusion":
            excl = term if term else value
            if isinstance(excl, str) and excl:
                exclusions.append(excl)
        elif action == "toggle_query_block" and cid:
            query_blocks[cid] = value if isinstance(value, bool) else not query_blocks.get(cid, True)


def build_boolean(enriched, scope, *, query_blocks=None, query_edit=None) -> dict:
    """Build a ``boolean_plan@1`` payload from an enriched synonym table + scope."""
    task_id = enriched.get("task_id") or scope.get("task_id")
    flags = dict(query_blocks or {})
    concept_terms, order = {}, []
    for concept in enriched.get("concepts", []):
        cid = concept["concept_id"]
        order.append(cid)
        concept_terms[cid] = [t["term"] for t in concept.get("terms", [])]

    exclusions = []
    _apply_ops(concept_terms, flags, exclusions, (query_edit or {}).get("ops", []))

    blocks = []
    for cid in order:
        if not flags.get(cid, True):
            continue
        or_terms = dedup(quote_term(t) for t in concept_terms.get(cid, []) if t and t.strip())
        if or_terms:
            blocks.append({"concept_id": cid, "or_terms": or_terms})

    return {
        "task_id": task_id,
        "blocks": blocks,
        "exclusions": dedup(exclusions),
        "filters": scope.get("filters_for_query", {}),
        "databases": scope.get("databases", []),
        "and_join": True,
    }


def run(args):
    enriched = io.hydrate(args["enriched_ref"])
    scope = io.hydrate(args["scope_ref"])
    query_blocks = None
    if args.get("consolidated_ref"):
        query_blocks = query_blocks_from_concepts(io.hydrate(args["consolidated_ref"]))
    query_edit = io.hydrate(args["query_edit_ref"]) if args.get("query_edit_ref") else None
    payload = build_boolean(enriched, scope, query_blocks=query_blocks, query_edit=query_edit)
    return io.produce("boolean_plan", payload, "boolean_plan@1")
