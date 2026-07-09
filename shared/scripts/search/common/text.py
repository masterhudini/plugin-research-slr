"""Shared query-term text helpers (used by the boolean plan + the per-database builders)."""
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


def dedup(seq):
    """Order-preserving de-duplication."""
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out
