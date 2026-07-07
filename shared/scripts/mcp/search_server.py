#!/usr/bin/env python3
"""MCP stdio entrypoint for the SLR ``sr-search`` server.

F0 skeleton: this is an intentionally empty entrypoint so the plugin bundles build and the
manifest resolves a real file. The tool registry and dispatch (delegating to ``shared/scripts/
search/*`` modules) are wired in F4 on top of ``server_core.py``. Runtime is pure Python stdlib.
"""
from __future__ import annotations

import sys


def main() -> int:
    sys.stderr.write(
        "sr-search MCP server is a skeleton (F0); tools are wired in F4.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
