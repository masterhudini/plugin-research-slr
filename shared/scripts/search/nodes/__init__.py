"""Per-node mechanics for the search graph — one subdirectory per graph node.

Each ``<node-name>/__init__.py`` exposes callables named after the node's operation ROLES in
``search.graph.json`` (``prepare``, ``run``, ``prepare_tasks``, ``partial_finalize``, ``aggregate``,
gate ``finalize`` ...). The MCP server auto-binds each operation's tool to the matching function, or
to a generic default (``finalize`` = validate node.output_contract + store; ``trace`` / ``estimate``
/ audit are shared). A node may split its operations across several files and re-export them here.
Pure stdlib.
"""
