"""Graph manifest loading + read helpers.

``shared/graphs/search.graph.json`` is the single source of truth for the SLR search graph. These
helpers load it and read its structure (nodes, operations -> MCP tool names, route_back edges,
isolation block). They impose no behaviour — orchestration lives in ``search/search_flow.py``.
Pure stdlib.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GRAPHS_DIR = ROOT / "shared" / "graphs"
_SUFFIX = ".graph.json"


def manifest_path(graph_id: str = "search", graphs_dir: Path | None = None) -> Path:
    return (graphs_dir or GRAPHS_DIR) / f"{graph_id}{_SUFFIX}"


def load(graph_id: str = "search", graphs_dir: Path | None = None) -> dict:
    return json.loads(manifest_path(graph_id, graphs_dir).read_text(encoding="utf-8"))


def all_graph_ids(graphs_dir: Path | None = None) -> list[str]:
    gdir = graphs_dir or GRAPHS_DIR
    if not gdir.exists():
        return []
    return sorted(p.name[: -len(_SUFFIX)] for p in gdir.glob(f"*{_SUFFIX}"))


def nodes(manifest: dict) -> list[dict]:
    return manifest.get("nodes", [])


def node(manifest: dict, name: str) -> dict:
    """Return the node dict named ``name``. Raises ``KeyError`` if absent."""
    for n in nodes(manifest):
        if n.get("name") == name:
            return n
    raise KeyError(f"no node named {name!r} in graph {manifest.get('graph_id')!r}")


def node_names(manifest: dict) -> list[str]:
    return [n.get("name") for n in nodes(manifest)]


def sequence(manifest: dict) -> list[str]:
    return manifest.get("sequence", [])


def op(manifest: dict, node_name: str, op_name: str) -> str:
    """The MCP tool bound to operation ``op_name`` on node ``node_name``.

    Raises ``KeyError`` if the node has no such operation."""
    ops = node(manifest, node_name).get("operations", {})
    if op_name not in ops:
        raise KeyError(f"node {node_name!r} has no operation {op_name!r}")
    return ops[op_name]


def operations(manifest: dict, node_name: str) -> dict:
    return dict(node(manifest, node_name).get("operations", {}))


def route_back(manifest: dict, node_name: str) -> dict | None:
    """The route_back entry for ``node_name`` (a per-action map or a single ``{target,...}``)."""
    return manifest.get("route_back", {}).get(node_name)


def isolation(manifest: dict) -> dict:
    return manifest.get("isolation", {})


def entry_node(manifest: dict):
    return manifest.get("entry_node")


def input_contract(manifest: dict):
    return manifest.get("input_contract")


def exit_artifact(manifest: dict):
    return manifest.get("exit_artifact")
