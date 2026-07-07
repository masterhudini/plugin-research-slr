---
name: sr-orchestrate-search
description: Run the SLR Search Graph from approved research_questions_input@1 through framework selection, question decomposition, concept consolidation, synonym expansion, deterministic per-database query building, and seed-based coverage validation to an approved_search_strategy@1 plus PRISMA-S trace. Use as the graph's only conversational surface; it never executes the search.
---

# Orchestrate SLR Search

Drive the `search` graph (`shared/graphs/search.graph.json`) without doing hidden producer work in
the orchestrator. Judgment lives in the six agents (`sr-a01`, `sr-a02`, `sr-a05`, `sr-a06`,
`sr-a03`, `sr-a04`); mechanics live behind the deterministic `sr-search` MCP tools.

> F0 skeleton — the full sequencing, gate presentation and seed-isolation rules are authored in F6
> on top of the F5 flow. This file exists so the plugin bundles build. Do not add orchestration
> behaviour here yet.

## Hard rules (already binding)

- **Seed isolation:** never surface `seed_intake@1`, `pdf_extract_result@1`, `seed_terms@1` or
  `coverage_report@1` to any query-designing node. Seeds are requested only at `user-seed-gate`.
- **Gates pause for the user:** `user-framework-gate`, `user-scope-gate`, `user-query-gate`,
  `user-seed-gate`, `user-search-gate` require explicit human decisions.
- **No search execution:** the deliverable is queries + PRISMA-S trace, nothing is run.

{{HOST_ADAPTER}}
