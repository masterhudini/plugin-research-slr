"""PRISMA-S trace + per-query audit (append-only artifacts).

``prisma_append`` records reproducibility events (framework choice, scope, approvals) into a single
``prisma_s_log`` artifact. ``query_audit_append`` records the per-database query lifecycle
(systemCreated -> userEdited* -> userAccepted) with raw user requests and diffs. Both are the raw
material for ``approved_search_strategy@1``. These nodes persist, so this module (unlike the pure
builders) uses the artifact store directly. Pure stdlib.
"""
from __future__ import annotations

import time

from core import artifacts, contracts

PRISMA_REL = "produced/prisma_s_log.json"
AUDIT_REL = "produced/query_audit.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load(relpath: str, default):
    try:
        return artifacts.hydrate(artifacts.ref_for(relpath))
    except (FileNotFoundError, ValueError, OSError):
        return default


def prisma_append(entry: dict) -> dict:
    """Append one PRISMA-S trace entry; return ``{ok, ref, count}``."""
    log = _load(PRISMA_REL, {"entries": []})
    record = {"ts": entry.get("ts") or _now(), **entry}
    log.setdefault("entries", []).append(record)
    ref = artifacts.store(PRISMA_REL, log)
    return {"ok": True, "ref": ref, "count": len(log["entries"])}


def query_audit_append(event: dict, *, task_id: str | None = None) -> dict:
    """Append one query-lifecycle event and return ``{ref}`` to the ``query_audit@1`` artifact.

    ``event`` = ``{database, state, ts?, raw_request?, applied_edit_ref?, snapshot?, diff?}``.
    """
    audit = _load(AUDIT_REL, {"task_id": task_id, "per_query": []})
    if task_id and not audit.get("task_id"):
        audit["task_id"] = task_id
    database = event.get("database")
    per_query = audit.setdefault("per_query", [])
    bucket = next((q for q in per_query if q.get("database") == database), None)
    if bucket is None:
        bucket = {"database": database, "events": []}
        per_query.append(bucket)
    record = {"state": event.get("state"), "ts": event.get("ts") or _now()}
    for key in ("raw_request", "applied_edit_ref", "snapshot", "diff"):
        if event.get(key) is not None:
            record[key] = event[key]
    bucket["events"].append(record)

    res = contracts.validate(audit, "query_audit@1")
    if not res["ok"]:
        raise ValueError("query_audit@1 invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store(AUDIT_REL, audit)
    return {"ref": ref, "schema_version": "query_audit@1"}
