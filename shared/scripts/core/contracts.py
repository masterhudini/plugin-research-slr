"""Handoff-contract registry: load and validate the typed artifacts exchanged between graph
nodes.

Contracts are versioned JSON-Schema files under ``shared/contracts/<type>.schema.json``. A
reference is ``"<type>@<major>"`` (e.g. ``"envelope@1"``); the bare ``"<type>"`` matches the
current major. A minimal validator (a small JSON-Schema subset: ``type``, ``required``,
``properties``, ``items``, ``enum``) keeps the registry dependency-free and offline-deterministic.

Unlike the inspiration module this keeps an in-memory registry so callers can ``register`` a
schema inline (tests, synthetic contracts) or ``load_contracts`` the whole directory once. Every
artifact is validated on the way into and out of a node. Pure stdlib.
"""
from __future__ import annotations

import json
from pathlib import Path

# core/contracts.py -> core -> scripts -> shared ; schemas live in shared/contracts.
SCHEMA_DIR = Path(__file__).resolve().parents[2] / "contracts"

# name -> {"major": int, "schema": dict}. Keyed by bare type name; one registered major per type.
_REGISTRY: dict[str, dict] = {}


def parse_ref(ref: str) -> tuple[str, int | None]:
    """Split ``"type@major"`` into ``(type, major)``; bare ``"type"`` -> major ``None``."""
    if "@" in ref:
        name, ver = ref.split("@", 1)
        try:
            major = int(str(ver).split(".", 1)[0])
        except ValueError as exc:
            raise ValueError(f"bad version in ref {ref!r}") from exc
        return name, major
    return ref, None


def schema_major(schema: dict, ref: str | None = None) -> int:
    """The major version a schema declares: ``x-major`` wins, else the ``@n`` in ``$id``, else 1."""
    if "x-major" in schema:
        return int(schema["x-major"])
    sid = schema.get("$id")
    if isinstance(sid, str) and "@" in sid:
        _, major = parse_ref(sid)
        if major is not None:
            return major
    if ref is not None:
        _, major = parse_ref(ref)
        if major is not None:
            return major
    return 1


def register(ref: str, schema: dict) -> None:
    """Register ``schema`` under the type name in ``ref`` (or the schema's ``$id``)."""
    name, _ = parse_ref(ref)
    major = schema_major(schema, ref)
    _REGISTRY[name] = {"major": major, "schema": schema}


def load_contracts(directory: str | Path | None = None) -> int:
    """Register every ``*.schema.json`` under ``directory`` (default: ``shared/contracts``).

    Returns the number of contracts registered. Idempotent — re-loading refreshes the registry.
    """
    base = Path(directory) if directory is not None else SCHEMA_DIR
    count = 0
    if not base.exists():
        return 0
    for path in sorted(base.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        name = path.name[: -len(".schema.json")]
        register(name, schema)
        count += 1
    return count


def registered_names() -> set[str]:
    """Type names currently in the registry."""
    return set(_REGISTRY)


def is_registered(ref: str) -> bool:
    """True if the type in ``ref`` is registered and (if a major is given) matches it."""
    name, major = parse_ref(ref)
    entry = _REGISTRY.get(name)
    if entry is None:
        return False
    return major is None or major == entry["major"]


def _resolve_schema(ref: str) -> dict:
    """Look up a schema in the registry, falling back to a lazy file load under ``SCHEMA_DIR``."""
    name, major = parse_ref(ref)
    entry = _REGISTRY.get(name)
    if entry is None:
        path = SCHEMA_DIR / f"{name}.schema.json"
        if not path.exists():
            raise KeyError(f"unknown contract type {name!r} (not registered, no {path.name})")
        register(name, json.loads(path.read_text(encoding="utf-8")))
        entry = _REGISTRY[name]
    if major is not None and major != entry["major"]:
        raise ValueError(f"contract {name!r} is major {entry['major']}, requested @{major}")
    return entry["schema"]


def _type_ok(value: object, t: str) -> bool:
    # bool is a subclass of int — keep numeric/integer checks honest.
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    return {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "null": lambda v: v is None,
    }.get(t, lambda v: False)(value)


def _validate(value: object, schema: dict, path: str, errors: list[str]) -> None:
    here = path or "$"
    declared = schema.get("type")
    if declared is not None:
        types = declared if isinstance(declared, list) else [declared]
        if not any(_type_ok(value, t) for t in types):
            errors.append(f"{here}: expected type {declared}, got {type(value).__name__}")
            return  # wrong container type — deeper checks would be noise
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{here}: {value!r} not in enum {schema['enum']}")
    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{here}: missing required '{req}'")
        for key, subschema in schema.get("properties", {}).items():
            if key in value:
                _validate(value[key], subschema, f"{path}.{key}" if path else key, errors)
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _validate(item, schema["items"], f"{here}[{i}]", errors)


def validate(payload: object, ref: str) -> dict:
    """Validate ``payload`` against contract ``ref`` -> ``{"ok": bool, "errors": [...]}``."""
    schema = _resolve_schema(ref)
    errors: list[str] = []
    _validate(payload, schema, "", errors)
    return {"ok": not errors, "errors": errors}


def validate_envelope(payload: object) -> dict:
    """Validate a universal node return envelope (``envelope@1``)."""
    return validate(payload, "envelope@1")
