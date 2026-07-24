"""Minimal, plugin-agnostic runtime core for SR-family graph plugins.

Pure stdlib. Contracts, artifacts, paths, graphs, event_log, gate, graph_check, handoff, locators.
No reviewer/revision engine and no plugin state schema — a consuming plugin orchestrates its own
graph and owns its own state module on top of these primitives. See README.md for the vendoring
procedure and the in/out-of-scope boundary.

Imported as ``from core.<module> import ...`` with ``shared/scripts`` on ``sys.path``.
"""
