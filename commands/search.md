---
description: Run the SLR Search Graph over approved research questions to produce per-database queries plus a PRISMA-S trace (without executing the search).
argument-hint: "[research questions, or a path / artifact:// ref to a research_questions_input bundle]"
---

# /search

## Usage

```
/search <research questions in plain text>
/search <path-or-artifact-ref-to-research_questions_input>
```

## What it does

Routes into the `sr-orchestrate-search` skill, which runs the **SLR Search Graph**
(`shared/graphs/search.graph.json`): pick one review framework → decompose questions →
analyze questions → *framework gate* → consolidate concepts → *scope gate* → build synonyms →
OpenAlex enrich → boolean plan → per-database queries → *query gate* → *seed gate* (seed
isolation boundary) → seed extract/fields → coverage check → *search gate*.

Research questions given in plain text are structured (verbatim, ids `q1..qN`) into the typed
boundary contract `research_questions_input@1` by the orchestrator — no file needed. The graph
never executes the search — the deliverable is `approved_search_strategy@1` (queries + PRISMA-S
log).

{{HOST_ADAPTER}}
