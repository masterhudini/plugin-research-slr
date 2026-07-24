"""The validate + store seam every node handler shares.

``hydrate`` reads a typed ``artifact://`` ref (optionally a JSON-pointer slice). ``produce``
validates a computed payload against its contract and atomically stores it, returning a typed
descriptor. ``artifact_from`` pulls the produced payload out of a finalize call (accepts
``artifact`` / ``payload`` / an ``envelope`` with inline produced payloads). Pure stdlib.
"""
from __future__ import annotations

import json
from pathlib import Path

from core import artifacts, contracts

INPUT_CONTRACT = "research_questions_input@1"
PROTOCOL_QUESTIONS_CONTRACT = "research_questions@1"
PROTOCOL_SCOPE_CONTRACT = "search_scope@1"
STANDALONE_EXECUTION_PROFILE = "search_v1"
PROTOCOL_FED_EXECUTION_PROFILE = "search_v1_protocol_fed"


def hydrate(ref):
    return artifacts.hydrate(ref) if ref else None


def _parse_if_json(value):
    """LLM callers routinely stringify JSON arguments — decode such strings transparently."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                return value
    return value


def _normalize_protocol_questions(rq: dict) -> dict:
    """``research_questions@1`` -> the ``research_questions_input@1`` shape (drop question_type)."""
    normalized = {
        "task_id": rq["task_id"],
        "questions": [{"id": q["id"], "text": q["text"]} for q in rq["questions"]],
    }
    if "meta" in rq:
        normalized["meta"] = rq["meta"]
    return normalized


def _hydrate_or_use(inline, ref):
    return _parse_if_json(inline) if inline is not None else artifacts.hydrate(ref)


def front_door(path_or_ref_or_payload=None, *, research_questions=None, research_questions_ref=None,
              search_scope=None, search_scope_ref=None) -> dict:
    """Graph boundary: accept either the standalone ``research_questions_input@1`` shape or a
    protocol-fed ``research_questions@1`` + ``search_scope@1`` pair; store the normalized bundle,
    return ``{ref, task_id, search_scope_ref, execution_profile}``.

    Standalone: ``path_or_ref_or_payload`` is the payload dict itself (also as a JSON string), an
    ``artifact://`` ref, or a JSON file path. ``search_scope_ref`` is ``None`` and
    ``execution_profile`` is ``"search_v1"`` (``user-scope-gate`` runs unchanged).

    Protocol-fed (sr-protocol already ran): pass ``research_questions``/``research_questions_ref``
    together with ``search_scope``/``search_scope_ref`` (inline payload or stored ref, either
    combination). Both are validated against their own contracts; the questions are normalized
    into the exact ``research_questions_input@1`` shape sr-a01..sr-a06 already consume, unchanged.
    ``execution_profile`` is ``"search_v1_protocol_fed"`` — the scope is pre-approved, so
    ``user-scope-gate`` is skipped (``execution_profiles.skip_nodes`` in the graph manifest).
    """
    protocol_fed = any([research_questions, research_questions_ref, search_scope, search_scope_ref])
    if protocol_fed:
        if not (research_questions or research_questions_ref):
            raise ValueError("protocol-fed front_door needs research_questions or research_questions_ref")
        if not (search_scope or search_scope_ref):
            raise ValueError("protocol-fed front_door needs search_scope or search_scope_ref")

        rq = _hydrate_or_use(research_questions, research_questions_ref)
        rq_res = contracts.validate(rq, PROTOCOL_QUESTIONS_CONTRACT)
        if not rq_res["ok"]:
            raise ValueError(f"{PROTOCOL_QUESTIONS_CONTRACT} invalid: " + "; ".join(rq_res["errors"]))

        scope = _hydrate_or_use(search_scope, search_scope_ref)
        scope_res = contracts.validate(scope, PROTOCOL_SCOPE_CONTRACT)
        if not scope_res["ok"]:
            raise ValueError(f"{PROTOCOL_SCOPE_CONTRACT} invalid: " + "; ".join(scope_res["errors"]))

        payload = _normalize_protocol_questions(rq)
        res = contracts.validate(payload, INPUT_CONTRACT)
        if not res["ok"]:
            raise ValueError(f"{INPUT_CONTRACT} invalid: " + "; ".join(res["errors"]))
        ref = artifacts.store("input/research_questions_input.json", payload)
        scope_ref = search_scope_ref or artifacts.store("input/search_scope.json", scope)
        return {"ref": ref, "task_id": payload["task_id"], "search_scope_ref": scope_ref,
                "execution_profile": PROTOCOL_FED_EXECUTION_PROFILE}

    src = _parse_if_json(path_or_ref_or_payload)
    if isinstance(src, dict):
        payload = src
    elif isinstance(src, str) and src.startswith(artifacts.SCHEME):
        payload = artifacts.hydrate(src)
    else:
        payload = json.loads(Path(src).read_text(encoding="utf-8"))
    res = contracts.validate(payload, INPUT_CONTRACT)
    if not res["ok"]:
        raise ValueError(f"{INPUT_CONTRACT} invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store("input/research_questions_input.json", payload)
    return {"ref": ref, "task_id": payload.get("task_id"), "search_scope_ref": None,
            "execution_profile": STANDALONE_EXECUTION_PROFILE}


def produce(relname: str, payload: dict, contract_ref: str) -> dict:
    """Validate ``payload`` against ``contract_ref``, store it, return ``{ref, schema_version}``."""
    res = contracts.validate(payload, contract_ref)
    if not res["ok"]:
        raise ValueError(f"{contract_ref} invalid: " + "; ".join(res["errors"]))
    ref = artifacts.store(f"produced/{relname}.json", payload)
    return {"ref": ref, "schema_version": contract_ref}


def contract_type(contract_ref: str) -> str:
    """The bare type name of a ref (``framework_choice@1`` -> ``framework_choice``)."""
    return contracts.parse_ref(contract_ref)[0]


def artifact_from(args: dict):
    """Extract the produced artifact payload from a finalize call.

    Lenient towards LLM callers: ``artifact``/``payload`` given as a JSON string is decoded, an
    ``envelope`` with inline produced payloads is unwrapped, and bare contract fields passed as
    top-level arguments are treated as the artifact itself.
    """
    if "artifact" in args:
        return _parse_if_json(args["artifact"])
    if "payload" in args:
        return _parse_if_json(args["payload"])
    env = _parse_if_json(args.get("envelope"))
    if isinstance(env, dict):
        for item in env.get("produced", []):
            if isinstance(item, dict) and isinstance(item.get("payload"), dict):
                return item["payload"]
        raise ValueError("envelope carries no inline produced payload — pass {'artifact': <object>}")
    bare = {k: v for k, v in args.items() if k not in ("artifact", "payload", "envelope")}
    if bare:
        return bare
    raise ValueError("finalize call carries no artifact — pass {'artifact': <contract object>}")
