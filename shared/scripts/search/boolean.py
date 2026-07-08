"""Provider-neutral boolean plan builder (deterministic — no judgment).

Three layers (projekt-techniczny §sr-s02):
  * OR within a concept — all synonyms of one bucket, phrases quoted, masking preserved.
  * AND across concepts — only those flagged ``query_block: true`` (others stay for screening).
  * NOT as a final layer — populated ONLY by explicit user edits at the query gate, never guessed.

Decisions are DATA: which concepts join (``query_block`` from the registry) and the user's
structural edits (``query_edit@1`` ops). This module applies them; it invents nothing. Pure stdlib.
"""
from __future__ import annotations


def _needs_quotes(term: str) -> bool:
    return any(ch.isspace() for ch in term.strip())


def quote_term(term: str) -> str:
    """Quote a multiword phrase; leave single tokens (incl. masked ``term*``) unquoted."""
    t = term.strip()
    if not t:
        return t
    if _needs_quotes(t) and not (t.startswith('"') and t.endswith('"')):
        return f'"{t}"'
    return t


def _dedup(seq):
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _apply_ops(concept_terms: dict[str, list[str]], query_blocks: dict[str, bool],
               exclusions: list[str], ops: list[dict]) -> None:
    """Mutate the working state in place from parsed query_edit ops."""
    for op in ops or []:
        action = op.get("action")
        cid = op.get("concept_id")
        term = op.get("term")
        value = op.get("value")
        if action == "add_term" and cid and term:
            concept_terms.setdefault(cid, []).append(term)
        elif action == "remove_term" and cid and term:
            concept_terms[cid] = [t for t in concept_terms.get(cid, []) if t != term]
        elif action == "add_exclusion":
            excl = term if term else value
            if isinstance(excl, str) and excl:
                exclusions.append(excl)
        elif action == "toggle_query_block" and cid:
            if isinstance(value, bool):
                query_blocks[cid] = value
            else:
                query_blocks[cid] = not query_blocks.get(cid, True)


def build_boolean(enriched: dict, scope: dict, *, query_blocks: dict | None = None,
                  query_edit: dict | None = None) -> dict:
    """Build a ``boolean_plan@1`` payload from an enriched synonym table + scope.

    ``query_blocks`` maps ``concept_id -> bool`` (from ``consolidated_concepts@1``); concepts default
    to searched when unmapped. ``query_edit`` carries the user's structural ops from the query gate.
    """
    task_id = enriched.get("task_id") or scope.get("task_id")
    blocks_flags = dict(query_blocks or {})
    concept_terms: dict[str, list[str]] = {}
    order: list[str] = []
    for concept in enriched.get("concepts", []):
        cid = concept["concept_id"]
        order.append(cid)
        concept_terms[cid] = [t["term"] for t in concept.get("terms", [])]

    exclusions: list[str] = []
    _apply_ops(concept_terms, blocks_flags, exclusions, (query_edit or {}).get("ops", []))

    blocks = []
    for cid in order:
        if not blocks_flags.get(cid, True):
            continue
        or_terms = _dedup(quote_term(t) for t in concept_terms.get(cid, []) if t and t.strip())
        if or_terms:
            blocks.append({"concept_id": cid, "or_terms": or_terms})

    return {
        "task_id": task_id,
        "blocks": blocks,
        "exclusions": _dedup(exclusions),
        "filters": scope.get("filters_for_query", {}),
        "databases": scope.get("databases", []),
        "and_join": True,
    }


def query_blocks_from_concepts(consolidated: dict) -> dict[str, bool]:
    """Extract the ``concept_id -> query_block`` map from ``consolidated_concepts@1``."""
    return {c["concept_id"]: bool(c.get("query_block", True))
            for c in consolidated.get("concepts", [])}
