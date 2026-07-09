"""sr-s03: per-database syntax adapters + aggregation (deterministic string assembly).

One unified query per database (SLR-correct). Warnings flag lossy approximations (Google Scholar
length cap). The ``audit_created`` op is served by the generic query-audit handler.
"""
from __future__ import annotations

import datetime

from search.common import io
from search.common.text import quote_term

GSCHOLAR_MAX = 256


def _year(value):
    if value is None:
        return None
    text = str(value).strip()
    return text[:4] if len(text) >= 4 and text[:4].isdigit() else None


def _or_group(or_terms):
    return or_terms[0] if len(or_terms) == 1 else "(" + " OR ".join(or_terms) + ")"


def _core(plan, *, not_op="AND NOT"):
    groups = [_or_group(b["or_terms"]) for b in plan.get("blocks", []) if b.get("or_terms")]
    core = " AND ".join(groups)
    exclusions = [quote_term(e) for e in plan.get("exclusions", []) if e]
    if exclusions and core:
        core = f"{core} {not_op} (" + " OR ".join(exclusions) + ")"
    return core


def _result(task_id, database, query_string, warnings):
    return {"task_id": task_id, "database": database, "query_string": query_string,
            "char_count": len(query_string), "warnings": warnings}


def render_scopus(plan):
    core = _core(plan)
    query = f"TITLE-ABS-KEY({core})" if core else ""
    year = _year((plan.get("filters") or {}).get("date_from"))
    if year:
        query += f" AND PUBYEAR > {int(year) - 1}"
    return _result(plan.get("task_id"), "scopus", query, [])


def render_wos(plan):
    core = _core(plan)
    query = f"TS=({core})" if core else ""
    filters = plan.get("filters") or {}
    y0, y1 = _year(filters.get("date_from")), _year(filters.get("date_to"))
    if y0 or y1:
        query += f" AND PY=({y0 or '*'}-{y1 or datetime.date.today().year})"
    return _result(plan.get("task_id"), "wos", query, [])


def render_gscholar(plan):
    warnings = []
    groups = [_or_group(b["or_terms"]) for b in plan.get("blocks", []) if b.get("or_terms")]
    query = " ".join(groups)
    if plan.get("exclusions"):
        warnings.append("google scholar: NOT approximated with '-'; verify manually")
        query += " " + " ".join(f"-{quote_term(e)}" for e in plan["exclusions"])
    if len(query) > GSCHOLAR_MAX:
        query = query[:GSCHOLAR_MAX].rstrip()
        warnings.append(f"google scholar: truncated to {GSCHOLAR_MAX} chars (approximation)")
    return _result(plan.get("task_id"), "gscholar", query, warnings)


def render_openalex(plan):
    return _result(plan.get("task_id"), "openalex", _core(plan), [])


_RENDER = {"scopus": render_scopus, "wos": render_wos,
           "gscholar": render_gscholar, "openalex": render_openalex}


def _build(database, args):
    plan = io.hydrate(args["boolean_ref"])
    return io.produce(f"database_query.{database}", _RENDER[database](plan), "database_query@1")


def build_scopus(args):
    return _build("scopus", args)


def build_wos(args):
    return _build("wos", args)


def build_gscholar(args):
    return _build("gscholar", args)


def build_openalex(args):
    return _build("openalex", args)


def aggregate(args):
    queries = [io.hydrate(r) for r in args["query_refs"]]
    tid = args.get("task_id") or (queries[0].get("task_id") if queries else None)
    payload = {"task_id": tid, "query_mode": args.get("query_mode", "unified"), "queries": queries}
    return io.produce("database_queries", payload, "database_queries@1")
