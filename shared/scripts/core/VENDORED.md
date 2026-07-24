# Vendored from sr-core

This directory (`shared/scripts/core/`) — except `state.py`, which is
`plugin-research-slr`-owned — plus `shared/scripts/mcp/server_core.py` are a **vendored, not
owned**, copy of [`sr-core`](https://github.com/masterhudini/sr-core)'s `shared/scripts/core/` and
`shared/scripts/mcp/server_core.py`.

- **Source**: `sr-core`
- **Vendored at commit**: `25d8545837640faa8757c15d3263d2a3ec0d91de`
- **Vendored on**: 2026-07-24

## Do not hand-edit in place

Fixes and improvements go upstream into `sr-core`, then get re-vendored here. A local edit to any
file in this directory (other than `state.py`) will be silently lost on the next re-vendor.

## Re-vendoring procedure

1. Copy `sr-core`'s `shared/scripts/core/` contents over this directory, **excluding**
   `state.py` and this `VENDORED.md` file (both are `plugin-research-slr`-owned, not vendored).
2. Copy `sr-core`'s `shared/scripts/mcp/server_core.py` over
   `shared/scripts/mcp/server_core.py` (`search_server.py` in the same directory is
   `plugin-research-slr`-owned and is never touched by a re-vendor).
3. Update the "Vendored at commit" / "Vendored on" lines above.
4. Re-run the full test suite (`python -m pytest`) and `graph_check` against the source tree and
   both built bundles (`dist/claude`, `dist/codex`).
