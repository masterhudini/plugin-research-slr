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


def front_door(path_or_ref_or_payload) -> dict:
    """Graph boundary: validate a research_questions_input bundle, store it, return ``{ref, task_id}``.

    Accepts the payload dict itself (also as a JSON string), an ``artifact://`` ref, or a JSON
    file path.
    """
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
    return {"ref": ref, "task_id": payload.get("task_id")}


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
