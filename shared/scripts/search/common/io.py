"""The validate + store seam every node handler shares.

``hydrate`` reads a typed ``artifact://`` ref (optionally a JSON-pointer slice). ``produce``
validates a computed payload against its contract and atomically stores it, returning a typed
descriptor. ``artifact_from`` pulls the produced payload out of a finalize call (accepts
``artifact`` / ``payload`` / an ``envelope`` with inline produced payloads). Pure stdlib.
"""
from __future__ import annotations

from core import artifacts, contracts


def hydrate(ref):
    return artifacts.hydrate(ref) if ref else None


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
    """Extract the produced artifact payload from a finalize call."""
    if "artifact" in args:
        return args["artifact"]
    if "payload" in args:
        return args["payload"]
    env = args.get("envelope")
    if isinstance(env, dict):
        for item in env.get("produced", []):
            if isinstance(item, dict) and isinstance(item.get("payload"), dict):
                return item["payload"]
    raise ValueError("finalize call carries no artifact/payload/envelope produced payload")
