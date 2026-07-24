"""Static coherence checker for the SLR search graph manifest (single source of truth).

Seven rules (spec §9 / CLAUDE.md graph_check):

  1. Every ``sequence`` entry is a real node; ``sequence`` is a valid serial topological order of
     ``depends_on``; node names are unique and every node appears in ``sequence``.
  2. Every ``input_contract`` / ``output_contract`` / ``produces`` ref is a registered contract.
  3. The PRODUCER of a node's ``input_contract`` is in its ``depends_on`` (or the ref is the graph
     boundary input, or is explicitly loaded via ``gate_report`` / ``loaded``). Regression guard.
  4. Every ``kind:"agent"`` node has a physical ``agents/<name>.md`` file.
  5. Isolation: no ``forbidden_node`` consumes/loads/produces a ``restricted_artifact``.
  6. Every ``route_back`` target exists; every ``via_contract`` is a registered contract.
  7. Every node operation maps to a tool registered in the search MCP server.

Rules 2, 6b and 7 depend on registries that come online in later phases (F2 contracts, F4 MCP
tools): pass ``registered_contracts`` / ``mcp_tools`` to enable them; when ``None`` they are
skipped, so ``check(manifest)`` runs the purely-structural rules (1, 3, 4, 5, 6a) from F1 on.
Pure stdlib, offline, deterministic.
"""
from __future__ import annotations

from pathlib import Path

from . import contracts as contracts_mod

ROOT = Path(__file__).resolve().parents[3]


def _contract_registered(ref: str, registered: set[str] | None) -> bool:
    """A ref is accepted if its bare type name is in the provided registry set."""
    name, _ = contracts_mod.parse_ref(ref)
    return name in registered if registered is not None else True


def _producers(manifest: dict) -> dict[str, set[str]]:
    """Map each produced contract ref -> the set of node names that produce it."""
    out: dict[str, set[str]] = {}
    for node in manifest.get("nodes", []):
        name = node.get("name")
        produced = list(node.get("produces", []))
        if node.get("output_contract"):
            produced.append(node["output_contract"])
        for ref in produced:
            if isinstance(ref, str):
                out.setdefault(ref, set()).add(name)
    return out


def _route_back_edges(entry) -> list[dict]:
    """Normalize a route_back entry (single mapping or per-action map) into a list of mappings."""
    if not isinstance(entry, dict):
        return []
    if "target" in entry:
        return [entry]
    return [v for v in entry.values() if isinstance(v, dict) and "target" in v]


def _check_sequence(manifest: dict, errors: list[str]) -> None:
    nodes = manifest.get("nodes", [])
    names = [n.get("name") for n in nodes]
    name_set = set(names)
    if len(names) != len(name_set):
        dupes = sorted({n for n in names if names.count(n) > 1})
        errors.append(f"rule1: duplicate node names: {dupes}")

    seq = manifest.get("sequence", [])
    position = {name: i for i, name in enumerate(seq)}
    for name in seq:
        if name not in name_set:
            errors.append(f"rule1: sequence entry {name!r} is not a defined node")
    for name in name_set:
        if name not in position:
            errors.append(f"rule1: node {name!r} is missing from sequence")

    for node in nodes:
        name = node.get("name")
        for dep in node.get("depends_on", []):
            if dep not in name_set:
                errors.append(f"rule1: node {name!r} depends_on undefined node {dep!r}")
                continue
            if name in position and dep in position and position[dep] >= position[name]:
                errors.append(
                    f"rule1: sequence not topological — {name!r} precedes its dependency {dep!r}"
                )


def _check_contracts(manifest: dict, registered: set[str] | None, errors: list[str]) -> None:
    if registered is None:
        return
    for field in ("input_contract", "exit_artifact"):
        ref = manifest.get(field)
        if isinstance(ref, str) and ref and not _contract_registered(ref, registered):
            errors.append(f"rule2: graph {field} {ref!r} is not a registered contract")
    for node in manifest.get("nodes", []):
        name = node.get("name")
        refs = [node.get("input_contract"), node.get("output_contract"), *node.get("produces", [])]
        for ref in refs:
            if isinstance(ref, str) and ref and not _contract_registered(ref, registered):
                errors.append(f"rule2: node {name!r} references unregistered contract {ref!r}")


def _check_producer_in_depends(manifest: dict, errors: list[str]) -> None:
    boundary = manifest.get("input_contract")
    producers = _producers(manifest)
    for node in manifest.get("nodes", []):
        ref = node.get("input_contract")
        if not ref:
            continue
        depends_on = set(node.get("depends_on", []))
        loaded = set(node.get("gate_report", [])) | set(node.get("loaded", []))
        producing_nodes = producers.get(ref, set()) - {node.get("name")}
        if not producing_nodes:
            # No in-graph producer: acceptable only if this is the graph boundary input.
            if ref != boundary:
                errors.append(
                    f"rule3: node {node.get('name')!r} input_contract {ref!r} has no producer "
                    f"and is not the graph boundary input"
                )
            continue
        if producing_nodes & depends_on:
            continue
        if ref in loaded:
            continue
        errors.append(
            f"rule3: node {node.get('name')!r} input_contract {ref!r} is produced by "
            f"{sorted(producing_nodes)} but none are in depends_on {sorted(depends_on)} "
            f"(nor loaded via gate_report)"
        )


def _check_agent_files(manifest: dict, plugin_root: Path, errors: list[str]) -> None:
    for node in manifest.get("nodes", []):
        if node.get("kind") != "agent":
            continue
        name = node.get("name")
        if not (plugin_root / "agents" / f"{name}.md").is_file():
            errors.append(f"rule4: agent node {name!r} has no agents/{name}.md file")


def _check_isolation(manifest: dict, errors: list[str]) -> None:
    iso = manifest.get("isolation", {})
    restricted = set(iso.get("restricted_artifacts", []))
    forbidden = set(iso.get("forbidden_nodes", []))
    if not restricted or not forbidden:
        return
    by_name = {n.get("name"): n for n in manifest.get("nodes", [])}
    for name in forbidden:
        node = by_name.get(name)
        if node is None:
            errors.append(f"rule5: forbidden_node {name!r} is not a defined node")
            continue
        touched = set()
        if node.get("input_contract") in restricted:
            touched.add(node["input_contract"])
        touched |= restricted & set(node.get("gate_report", []))
        touched |= restricted & set(node.get("loaded", []))
        touched |= restricted & set(node.get("produces", []))
        if node.get("output_contract") in restricted:
            touched.add(node["output_contract"])
        if touched:
            errors.append(
                f"rule5: forbidden_node {name!r} touches restricted seed artifact(s) "
                f"{sorted(touched)} — seed isolation would leak"
            )


def _check_route_back(manifest: dict, registered: set[str] | None, errors: list[str]) -> None:
    name_set = {n.get("name") for n in manifest.get("nodes", [])}
    for source, entry in manifest.get("route_back", {}).items():
        if source not in name_set:
            errors.append(f"rule6: route_back source {source!r} is not a defined node")
        for mapping in _route_back_edges(entry):
            target = mapping.get("target")
            if target not in name_set:
                errors.append(
                    f"rule6: route_back from {source!r} targets undefined node {target!r}"
                )
            via = mapping.get("via_contract")
            if via and registered is not None and not _contract_registered(via, registered):
                errors.append(
                    f"rule6: route_back from {source!r} via_contract {via!r} is not registered"
                )


def _check_operations(manifest: dict, mcp_tools: set[str] | None, errors: list[str]) -> None:
    if mcp_tools is None:
        return
    for node in manifest.get("nodes", []):
        name = node.get("name")
        ops = node.get("operations", {})
        if not isinstance(ops, dict):
            errors.append(f"rule7: node {name!r} has non-object operations")
            continue
        for op_name, tool in ops.items():
            if not isinstance(tool, str) or not tool.strip():
                errors.append(f"rule7: node {name!r} operation {op_name!r} has invalid tool {tool!r}")
            elif tool not in mcp_tools:
                errors.append(
                    f"rule7: node {name!r} operation {op_name!r} references unknown MCP tool {tool!r}"
                )


def check(manifest: dict, *, registered_contracts: set[str] | None = None,
          mcp_tools: set[str] | None = None, plugin_root: str | Path | None = None) -> list[str]:
    """Run all applicable rules against ``manifest`` and return a flat list of error strings.

    ``registered_contracts`` enables rules 2 and 6b; ``mcp_tools`` enables rule 7. When omitted the
    checker runs the structural rules only (1, 3, 4, 5, 6a).
    """
    root = Path(plugin_root) if plugin_root is not None else ROOT
    errors: list[str] = []
    _check_sequence(manifest, errors)
    _check_contracts(manifest, registered_contracts, errors)
    _check_producer_in_depends(manifest, errors)
    _check_agent_files(manifest, root, errors)
    _check_isolation(manifest, errors)
    _check_route_back(manifest, registered_contracts, errors)
    _check_operations(manifest, mcp_tools, errors)
    return errors
