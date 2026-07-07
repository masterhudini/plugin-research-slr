"""Minimal, domain-agnostic runtime core for the SLR search plugin.

Pure stdlib. A deliberately small subset of the inspiration engine (see projekt-techniczny §8d):
contracts, artifacts, paths, graphs, event_log, gate, graph_check, state, handoff, locators.
The generic reviewer/revision engine is NOT ported — the search graph is orchestrated by
``search/search_flow.py`` on top of these primitives.

Imported as ``from core.<module> import ...`` with ``shared/scripts`` on ``sys.path``.
"""
