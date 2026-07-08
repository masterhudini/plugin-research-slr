#!/usr/bin/env python3
"""Run the static graph_check over the source tree and (if present) both host bundles.

Dev-only regression gate: after any change to the manifest or nodes, run
    python3 scripts/graph-check.py
and, after a build, it also validates dist/claude and dist/codex. Structural rules (1, 3, 4, 5,
6a) always run; contract/tool rules (2, 6b, 7) come online once those registries exist (F2/F4)
and are wired in here as they land. Pure stdlib.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _check_root(root: Path, label: str) -> list[str]:
    scripts = root / "shared" / "scripts"
    graphs_dir = root / "shared" / "graphs"
    if not (graphs_dir / "search.graph.json").is_file():
        print(f"{label}: SKIP (no graph)")
        return []
    sys.path.insert(0, str(scripts))
    try:
        for name in [m for m in sys.modules if m == "core" or m.startswith("core.")]:
            sys.modules.pop(name, None)
        graphs = importlib.import_module("core.graphs")
        graph_check = importlib.import_module("core.graph_check")
        contracts = importlib.import_module("core.contracts")
        # Enable rules 2 + 6b once contracts exist (F2).
        registered = None
        if contracts.load_contracts(root / "shared" / "contracts"):
            registered = contracts.registered_names()
        # Enable rule 7 once the MCP server exists (F4): every node op must map to a tool.
        mcp_tools = None
        sys.path.insert(0, str(scripts / "mcp"))
        try:
            for name in [m for m in sys.modules if m == "mcp" or m.startswith("mcp.")]:
                sys.modules.pop(name, None)
            search_server = importlib.import_module("mcp.search_server")
            mcp_tools = search_server.tool_names()
        except Exception as exc:  # noqa: BLE001 — report, don't crash the gate
            print(f"{label}: WARN could not import search MCP server ({type(exc).__name__}: {exc})")
        finally:
            try:
                sys.path.remove(str(scripts / "mcp"))
            except ValueError:
                pass
        manifest = graphs.load("search", graphs_dir=graphs_dir)
        errors = graph_check.check(manifest, registered_contracts=registered, mcp_tools=mcp_tools,
                                   plugin_root=root)
    finally:
        try:
            sys.path.remove(str(scripts))
        except ValueError:
            pass
    if errors:
        print(f"{label}: {len(errors)} ERROR(S)")
        for err in errors:
            print(f"  - {err}")
    else:
        print(f"{label}: OK")
    return errors


def main() -> int:
    targets = [(REPO_ROOT, "source")]
    for host in ("claude", "codex"):
        bundle = REPO_ROOT / "dist" / host / "plugins" / "slr-search-agents"
        if bundle.exists():
            targets.append((bundle, f"{host}-bundle"))
    all_errors: list[str] = []
    for root, label in targets:
        all_errors.extend(_check_root(root, label))
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
