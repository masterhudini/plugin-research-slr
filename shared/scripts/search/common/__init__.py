"""Cross-node helpers shared by more than one search-graph node.

Anything used by a single node lives in ``search/nodes/<node>/``; anything shared (the OpenAlex
client, the framework registry, the PRISMA-S/audit trace, term quoting, the validate+store seam)
lives here. Pure stdlib.
"""
