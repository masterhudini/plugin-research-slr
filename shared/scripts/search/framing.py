"""Framework registry access for the framing sub-stage.

The framework catalog (``shared/config/frameworks.json``) is DATA, not code: each framework lists
its slots with a ``query_block`` flag (does the slot enter the AND-joined query, or is it only for
screening?) and a fill ``criteria`` string. ``search_framework_select_prepare`` injects all
frameworks so the agent can choose one; ``search_decompose_prepare`` injects the slots/criteria of
the CHOSEN framework. This module only reads and shapes that data — the framing judgment stays in
the agent ``.md`` files. Pure stdlib.
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "frameworks.json"

VALID_FRAMEWORKS = ("pico", "pico_qual", "spider", "spice")


def load_frameworks(path: str | Path | None = None) -> dict:
    """Load the framework registry as ``{framework: {slots, best_for, ...}}``."""
    return json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))


def framework_names(path: str | Path | None = None) -> list[str]:
    return sorted(load_frameworks(path).keys())


def framework(name: str, path: str | Path | None = None) -> dict:
    """Return one framework definition. Raises ``KeyError`` if unknown."""
    frameworks = load_frameworks(path)
    if name not in frameworks:
        raise KeyError(f"unknown framework {name!r}; known: {sorted(frameworks)}")
    return frameworks[name]


def framework_slots(name: str, path: str | Path | None = None) -> dict:
    """The slot map ``{slot: {query_block, criteria}}`` of a chosen framework."""
    return framework(name, path).get("slots", {})


def query_block_slots(name: str, path: str | Path | None = None) -> list[str]:
    """Slots flagged ``query_block: true`` (the ones that become AND-joined query blocks)."""
    return [slot for slot, spec in framework_slots(name, path).items()
            if spec.get("query_block") is True]
