"""sr-s01: enrich the synonym table with OpenAlex topic terms (fail-open / offline)."""
from __future__ import annotations

from search.common import io, openalex


def run(args):
    table = io.hydrate(args["synonym_table_ref"])
    payload = openalex.enrich(table, mailto=args.get("mailto"), api_key=args.get("api_key"),
                              mock=args.get("mock"))
    return io.produce("enriched_synonym_table", payload, "enriched_synonym_table@1")
