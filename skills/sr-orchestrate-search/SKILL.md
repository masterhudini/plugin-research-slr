---
name: sr-orchestrate-search
description: Run the SLR Search Graph from approved research_questions_input@1 through framework selection, question decomposition, concept consolidation, synonym expansion, deterministic per-database query building, and seed-based coverage validation to an approved_search_strategy@1 plus PRISMA-S trace. Use as the graph's only conversational surface; it never executes the search.
---

# Orchestrate SLR Search

Drive the `search` graph (`shared/graphs/search.graph.json`) without doing hidden producer work in
the orchestrator. Judgment lives in the six agents (`agents/sr-a0*.md`); mechanics live behind the
deterministic `sr-search` MCP tools. You sequence, present gates, and carry `artifact://` refs —
you never invent artifact content yourself.

## Semantic entry

- Trigger on `/search ...` or any request to build an SLR search strategy from approved research
  questions.
- The user rarely has a ready bundle — **assemble it yourself** from whatever they gave:
  - **Questions in prose / a list / pasted text:** structure them into a
    `research_questions_input@1` payload — `{task_id, questions: [{id, text}]}`. Keep each
    question's wording VERBATIM (no rephrasing — that is a gate decision, not yours), assign ids
    `q1..qN` in the given order, and derive a short kebab-case `task_id` from the topic (e.g.
    `slr-mindfulness-adolescents`). Show the structured questions in one short block, then proceed.
  - **A file path or `artifact://` ref:** pass it through as-is.
  - Nothing resembling research questions at all → ask for the questions and nothing else.
- Call `search_front_door` with `{"payload": {...}}` for an assembled bundle (no temp file needed)
  or `{"path"/"ref": ...}` for one that already exists. It returns `{ref, task_id, search_scope_ref,
  execution_profile}`. A validation error means the bundle is malformed — show the errors and stop.
- **Already ran sr-protocol?** If the user hands you its output — `research_questions@1` (adds
  `question_type` per question) + `search_scope@1` — pass BOTH to `search_front_door` instead:
  `{"research_questions"/"research_questions_ref": ..., "search_scope"/"search_scope_ref": ...}`.
  It normalizes the questions into the same internal shape and returns
  `execution_profile: "search_v1_protocol_fed"` with a `search_scope_ref` already set — that scope
  is pre-approved, so **skip node 6 (`user-scope-gate`) entirely** and feed the returned
  `search_scope_ref` straight to `sr-s02-build-boolean`'s `scope_ref`. Standalone bundles (no
  sr-protocol run) get `execution_profile: "search_v1"` back and go through every gate as below,
  `user-scope-gate` included.
- **OpenAlex credentials — ask ONCE, right after the front door:** a contact e-mail (polite pool)
  and the FREE OpenAlex API token (https://openalex.org — account settings). Both are optional and
  never block the run: without them enrichment/count degrade fail-open (keyless requests may be
  rate-limited; the artifacts carry a warning). Skip the question when the env vars
  `SRAGENTS_CONTACT_EMAIL` / `OPENALEX_API_KEY` are already set — the tools read them as
  fallbacks. Pass explicit values as `mailto` / `api_key` on `search_openalex_enrich` and
  `search_openalex_count` (codex path: `options={"mailto": ..., "openalex_api_key": ...}`).

## Hard rules

- **Seed isolation (critical):** `seed_intake@1`, `pdf_extract_result@1`, `seed_terms@1` and
  `coverage_report@1` NEVER reach the query-designing nodes (`sr-a01`, `sr-a02`, `sr-a05`,
  `sr-a06`, `sr-a03`, `sr-s01`–`sr-s03`) — not as refs, not paraphrased in their prompts, not in
  gate reports shown before `user-seed-gate`. Seeds enter the system only at `user-seed-gate`,
  AFTER queries are built. The coverage loop feeds `sr-a03` only the sanitized
  `coverage_feedback@1` (concept ids, no seed literals).
- **Gates pause for the user:** all five gates require an explicit human decision. Never
  auto-approve, never guess a decision, never skip a gate.
- **No search execution:** the deliverable is reproducible queries + a PRISMA-S trace. Do not run
  queries against any database. OpenAlex is used only for synonym enrichment and hit-count
  estimates.
- **Every artifact goes through its node's finalize tool** (validation + store). Carry refs, not
  payloads, between nodes.

## Sequence

Run nodes in graph order. `script` nodes = direct MCP tool calls. `agent` nodes = prepare (MCP) →
run the agent per the host adapter below → finalize (MCP). Agent workers return
`{status, artifact, summary, issues}`; pass `artifact` to the finalize tool and keep the returned
ref.

Finalize calls always take `{"artifact": <object>}` — a JSON object, never a stringified JSON.
When a tool returns `error: <contract> invalid: ...`, the listed violations are in the ARTIFACT
CONTENT: fix those fields and retry the same call shape. Do not start guessing other argument
shapes, and do not bypass the tool by writing artifacts yourself.

| # | Node | Kind | Drive it with |
|---|------|------|---------------|
| 1 | `sr-a01-select-framework` | agent | `search_framework_select_prepare(input_ref)` → agent → `search_framework_select_finalize` |
| 2 | `sr-a02-decompose-questions` | agent, fan-out | `search_decompose_tasks_prepare(framework_choice_ref, questions_ref)` → one agent per task → `search_decompose_partial_finalize(question_id, artifact)` each → `search_decompose_aggregate(refs, framework, task_id)` |
| 3 | `sr-a05-analyze-questions` | agent | `search_analyze_questions_prepare(framed_question_ref)` → agent → `search_analyze_questions_finalize` |
| 4 | `user-framework-gate` | gate | see Gates |
| 5 | `sr-a06-consolidate-concepts` | agent | `search_consolidate_prepare(framed_question_ref)` → agent → `search_consolidate_finalize` |
| 6 | `user-scope-gate` | gate | see Gates — **skip if the front door returned `execution_profile: "search_v1_protocol_fed"`** (scope pre-approved by sr-protocol) |
| 7 | `sr-a03-build-synonyms` | agent | `search_synonyms_prepare(consolidated_ref[, coverage_feedback_ref])` → agent → `search_synonyms_finalize` |
| 8 | `sr-s01-openalex-enrich` | script | `search_openalex_enrich(synonym_table_ref)` — fail-open offline |
| 9 | `sr-s02-build-boolean` | script | `search_build_boolean(enriched_ref, scope_ref, consolidated_ref[, query_edit_ref])` |
| 10 | `sr-s03-build-queries` | script | `search_query_build_{scopus,wos,gscholar,openalex}(boolean_ref)` per database from `search_scope`, `search_query_audit(event: systemCreated)` each, then `search_queries_aggregate(query_refs, task_id)` |
| 11 | `user-query-gate` | gate | see Gates |
| 12 | `user-seed-gate` | gate | see Gates (isolation boundary) |
| 13 | `sr-s04-seed-extract` | script | `search_seed_extract(seed_intake_ref)` — degrades on scans, never crashes |
| 14 | `sr-a04-seed-fields` | agent, fan-out per seed | `search_seed_fields_prepare(pdf_extract_ref)` per extract → agent per seed → assemble `{task_id, seeds:[...]}` → `search_seed_fields_finalize` once |
| 15 | `sr-s05-coverage-check` | script | `search_coverage_check(seed_terms_ref, boolean_ref)` → report + sanitized feedback |
| 16 | `user-search-gate` | gate | see Gates (exit) |

**Not part of the run above** — `sr-x0-external-feedback-intake` (`search_external_feedback_intake`)
is an external route-back entry point for other SR plugins (`sr-corpus`'s `hit_feedback@1`,
`sr-screen`'s `term_feedback@1`, neither built yet), not something you call while orchestrating a
run yourself. It normalizes either into `coverage_feedback@1` and re-enters at
`sr-a03-build-synonyms`, same as node 15's own route_back. `hit_feedback@1` rows signalling
`too_many` are silently dropped (broadening synonyms doesn't help a query with too many hits, and
`coverage_feedback@1` has no "narrow" slot) — only `too_few` rows turn into a broaden-synonyms hint.

## Gates — presentation and decisions

At every gate: call its prepare tool, print its report, collect ONE explicit decision, call its
finalize tool, then `search_trace` with `{node, action, task_id}`.

**Every gate prepare returns `report_markdown` — print it VERBATIM, in full, as normal message
text, BEFORE any decision prompt.** It is pre-rendered and complete (decompositions, query
strings, coverage rows); do not summarize, truncate or replace it with your own wording — you may
only add a one-line intro or translation notes around it. A structured question's option labels
are NOT the report; asking for a decision before `report_markdown` has been shown is a gate
violation.

1. **user-framework-gate** (`search_framework_gate_prepare` → 3-part report). Show: chosen
   framework + rationale + heterogeneity flag; the per-question slot decompositions; the question
   analysis with its recommendations verbatim. Decision `framing_decision`:
   `approve` | `revise_questions` (user edits the input; rerun from `sr-a01`) | `revise_framework`
   (rerun `sr-a01`) | `revise_decomposition` (rerun `sr-a02`). Route-backs come from the graph's
   `route_back` map — re-run from the target node onward.
2. **user-scope-gate** (`search_scope_gate_prepare`). Show the consolidated concepts, then collect:
   `select_databases` (subset of scopus/wos/gscholar/openalex), `set_eligibility_filters`
   (dates/languages/doc types — these go INTO the query) and `criteria_for_screening` (population
   or context criteria that stay OUT of the query). Do NOT collect seeds or NOT-exclusions here.
3. **user-query-gate** (`search_query_gate_prepare`; optionally `search_openalex_count` for an
   "OpenAlex ~N" hit estimate — label it as an OpenAlex-corpus proxy, not Scopus/WoS numbers).
   Show: the per-database query strings (copyable), the concept→terms breakdown with `query_block`
   marking, warnings (Google Scholar 256-char truncation etc.). Decision `refine_query`: `approve`,
   or a structural edit (`add_terms` / `remove_terms` / `add_exclusion` / `toggle_query_block`).
   For an edit: record the user's words as `raw_request`, parse them into `ops`, call the gate
   finalize (this stores `query_edit@1`), `search_query_audit` with a `userEdited` event, and
   re-run from `sr-s02-build-boolean` — the user reviews the regenerated query again. NOT
   exclusions enter ONLY here, deliberately, never invented by an agent.
4. **user-seed-gate** (`search_seed_gate_prepare`). Show the approved review query, then ask for
   paths to 3–5 known-relevant PDFs spanning the review's sub-topics. Call `search_seed_scaffold`
   (MOVES the files into `knowledge/seeds/<task_id>/`), then `search_seed_intake_finalize` with
   the mapping. This is the isolation boundary: from here on, seed artifacts exist and must not
   flow backwards.
5. **user-search-gate** (`search_gate_prepare` — exit). Show: final per-database queries, the
   coverage report (per-seed covered/uncovered with concept ids, summary X/Y), the query audit
   trail. Decision `coverage_gap_handling`: `accept_gaps` (approve; conscious acceptance) |
   `iterate_synonyms` (coverage loop below) | `abort`. On approval `search_strategy_finalize`
   emits `approved_search_strategy@1` — report its ref and where the handoff copy lives.

## Coverage loop (route_back)

User-driven, from `user-search-gate` only. On `iterate_synonyms`: re-run from
`sr-a03-build-synonyms`, passing `coverage_feedback_ref` into its prepare. The re-run path is
a03 → s01 → s02 → s03 → **user-query-gate again** (the user must re-approve the changed query).
**Cache-skip** `user-seed-gate`, `sr-s04-seed-extract` and `sr-a04-seed-fields` — seeds and
`seed_terms@1` are unchanged; reuse their refs. `sr-s05-coverage-check` always recomputes. Cap at
5 iterations; after that, offer only `accept_gaps` or `abort`.

## Completion

On `approve` at `user-search-gate`, summarize for the user: framework, databases, the final query
per database, coverage X/Y seeds, and the `approved_search_strategy@1` ref (queries + filters +
coverage report + query audit + PRISMA-S log, `not_executed: true`). Remind them the strategy was
never executed — running the searches is theirs to do.

{{HOST_ADAPTER}}
