"""Deterministic per-database query builders (syntax adapters).

Translate one provider-neutral ``boolean_plan@1`` into each database's dialect. No judgment — pure
string assembly. SLR-correct default is ONE unified query per database. Warnings flag lossy
approximations (Google Scholar length cap, unsupported masking). Pure stdlib.
"""
from __future__ import annotations

import datetime

from .boolean import quote_term

GSCHOLAR_MAX = 256


def _year(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:4] if len(text) >= 4 and text[:4].isdigit() else None


def _or_group(or_terms: list[str]) -> str:
    if len(or_terms) == 1:
        return or_terms[0]
    return "(" + " OR ".join(or_terms) + ")"


def _core_expression(plan: dict, *, not_op: str = "AND NOT") -> str:
    """The AND-joined OR-groups plus an optional trailing NOT layer (provider-neutral)."""
    groups = [_or_group(b["or_terms"]) for b in plan.get("blocks", []) if b.get("or_terms")]
    core = " AND ".join(groups)
    exclusions = [quote_term(e) for e in plan.get("exclusions", []) if e]
    if exclusions and core:
        core = f"{core} {not_op} (" + " OR ".join(exclusions) + ")"
    return core


def _result(task_id, database, query_string, warnings):
    return {
        "task_id": task_id,
        "database": database,
        "query_string": query_string,
        "char_count": len(query_string),
        "warnings": warnings,
    }


def build_scopus(plan: dict) -> dict:
    warnings: list[str] = []
    core = _core_expression(plan)
    query = f"TITLE-ABS-KEY({core})" if core else ""
    year = _year((plan.get("filters") or {}).get("date_from"))
    if year:
        query += f" AND PUBYEAR > {int(year) - 1}"
    return _result(plan.get("task_id"), "scopus", query, warnings)


def build_wos(plan: dict) -> dict:
    warnings: list[str] = []
    core = _core_expression(plan)
    query = f"TS=({core})" if core else ""
    filters = plan.get("filters") or {}
    y0, y1 = _year(filters.get("date_from")), _year(filters.get("date_to"))
    if y0 or y1:
        span = f"{y0 or '*'}-{y1 or datetime.date.today().year}"
        query += f" AND PY=({span})"
    return _result(plan.get("task_id"), "wos", query, warnings)


def build_gscholar(plan: dict) -> dict:
    """Simplified: no field tags, no NOT layer relied upon, capped at 256 chars."""
    warnings: list[str] = []
    groups = [_or_group(b["or_terms"]) for b in plan.get("blocks", []) if b.get("or_terms")]
    query = " ".join(groups)  # AND is implicit (space) in Scholar
    if plan.get("exclusions"):
        warnings.append("google scholar: NOT/exclusions approximated with leading '-'; verify manually")
        query += " " + " ".join(f"-{quote_term(e)}" for e in plan["exclusions"])
    if len(query) > GSCHOLAR_MAX:
        query = query[:GSCHOLAR_MAX].rstrip()
        warnings.append(f"google scholar: query truncated to {GSCHOLAR_MAX} chars (approximation)")
    return _result(plan.get("task_id"), "gscholar", query, warnings)


def build_openalex(plan: dict) -> dict:
    """OpenAlex search grammar (AND/OR/NOT, quoted phrases) for title_and_abstract.search."""
    warnings: list[str] = []
    core = _core_expression(plan, not_op="AND NOT")
    return _result(plan.get("task_id"), "openalex", core, warnings)


_BUILDERS = {
    "scopus": build_scopus,
    "wos": build_wos,
    "gscholar": build_gscholar,
    "openalex": build_openalex,
}


def build_for(database: str, plan: dict) -> dict:
    if database not in _BUILDERS:
        raise KeyError(f"no query builder for database {database!r}")
    return _BUILDERS[database](plan)


def aggregate(queries: list[dict], *, task_id: str | None = None,
              query_mode: str = "unified") -> dict:
    """Aggregate per-database queries into a ``database_queries@1`` payload."""
    tid = task_id or (queries[0].get("task_id") if queries else None)
    return {"task_id": tid, "query_mode": query_mode, "queries": queries}
