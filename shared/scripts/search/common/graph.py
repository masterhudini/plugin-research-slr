"""Read-only access to the search graph manifest for node handlers (route_back lookups)."""
from __future__ import annotations

from core import graphs

_MANIFEST = graphs.load("search")


def manifest() -> dict:
    return _MANIFEST


def route_back(node: str, action: str | None = None):
    """The route_back mapping for ``node`` (whole entry, or the edge for ``action``)."""
    entry = _MANIFEST.get("route_back", {}).get(node)
    if action is None or entry is None:
        return entry
    if "target" in entry:               # single mapping (not per-action)
        return entry
    return entry.get(action)
