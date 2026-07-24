"""User-gate present / resolve (minimal).

A user-gate pauses the run: ``present`` builds the host-facing payload (the report + the decisions
the user must make); ``resolve`` interprets the user's decisions into an ``action`` and, when the
action names a route_back edge, the route_back mapping to follow. Freeze/validation of the produced
artifact stays with the node's ``*_finalize`` MCP tool. The full sequencing (checkpoint, downstream
re-run, isolation-safe feedback injection) lives in the consuming plugin's own flow module.
Pure stdlib.
"""
from __future__ import annotations


def present(gate_node: dict, report: dict) -> dict:
    """Build the host pause payload for a user-gate node."""
    return {
        "status": "awaiting_user",
        "node": gate_node.get("name"),
        "report": report,
        "required_decisions": gate_node.get("required_decisions", []),
    }


def _primary_action(gate_node: dict, decisions: dict):
    """The chosen action from the gate's choice/approve decisions, if any."""
    for decision in gate_node.get("required_decisions", []):
        did = decision.get("id")
        if did in decisions and decision.get("type") in ("choice", "approve"):
            return decisions[did]
    return None


def resolve(gate_node: dict, decisions: dict, *, route_back: dict | None = None) -> dict:
    """Interpret user ``decisions`` -> ``{action, route_back, decisions}``.

    ``route_back`` is this gate's manifest route_back entry (a per-action map). When the chosen
    action names an edge, its target/via_contract mapping is returned; otherwise ``route_back`` is
    ``None`` (the run proceeds and the gate's artifact is frozen).
    """
    action = _primary_action(gate_node, decisions)
    mapping = None
    if route_back and isinstance(route_back, dict) and action in route_back:
        mapping = route_back[action]
    return {"action": action, "route_back": mapping, "decisions": decisions}
