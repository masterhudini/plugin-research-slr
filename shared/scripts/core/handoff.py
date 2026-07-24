"""Typed exit-bundle emit (◑ trimmed subset of the inspiration handoff seam).

The search graph ends by freezing its result into a product dict; ``emit_handoff`` validates that
dict against its declared contract (e.g. ``approved_search_strategy@1``), stores it in the artifact
store and returns a typed descriptor ``{type, schema_version, ref}`` for a future screening graph.
We keep only emit (+ a light loader for symmetry); the reviewer/revision machinery is not ported.
Pure stdlib.
"""
from __future__ import annotations

from pathlib import Path

from . import artifacts, contracts

HANDOFF_SUBDIR = "handoffs"


def _full_ref(contract_ref: str) -> tuple[str, int]:
    name, major = contracts.parse_ref(contract_ref)
    if major is None:
        major = contracts.schema_major(contracts._resolve_schema(contract_ref), contract_ref)
    return name, major


def emit_handoff(bundle: dict, contract_ref: str, name: str, *,
                 base: str | Path | None = None) -> dict:
    """Validate ``bundle`` against ``contract_ref``, store it, return a typed descriptor.

    Raises ``ValueError`` if the bundle does not satisfy its contract — the graph never hands off a
    shape the next graph cannot consume.
    """
    res = contracts.validate(bundle, contract_ref)
    if not res["ok"]:
        raise ValueError(f"handoff {name!r} fails {contract_ref}: " + "; ".join(res["errors"]))
    type_, major = _full_ref(contract_ref)
    ref = artifacts.store(f"{HANDOFF_SUBDIR}/{name}.json", bundle, base=base)
    return {"type": type_, "schema_version": f"{type_}@{major}", "ref": ref}


def load_handoff(ref_or_descriptor, *, contract_ref: str | None = None,
                 base: str | Path | None = None) -> dict:
    """Hydrate a handoff bundle from a ref or descriptor; re-validate if ``contract_ref`` given."""
    ref = ref_or_descriptor["ref"] if isinstance(ref_or_descriptor, dict) else ref_or_descriptor
    bundle = artifacts.hydrate(ref, base=base)
    if contract_ref:
        res = contracts.validate(bundle, contract_ref)
        if not res["ok"]:
            raise ValueError(f"incoming handoff fails {contract_ref}: " + "; ".join(res["errors"]))
    return bundle
