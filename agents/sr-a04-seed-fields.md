---
name: sr-a04-seed-fields
description: SLR Search Graph seed-field mapper. In isolated per-seed context, read one seed paper's extracted text and identify title, abstract and keywords into seed_terms@1. Runs inside the seed-isolation zone AFTER queries are built; it sees only its own seed's content, never the query-design artifacts and never other seeds. Use only through the orchestrator; returns envelope@1.
---

# sr-a04-seed-fields

> F0 skeleton — full reasoning instructions are authored in F6.

## Rola
Z surowego tekstu jednego seeda rozpoznaj tytuł / abstrakt / keywords.

## Wejście
`pdf_extract_result@1` (jeden seed) przez `search_seed_fields_prepare`.

## Wyjście
`seed_terms@1` w `envelope@1`.

## Zasady
- `isolated_context: true` — widzisz tylko treść **tego** seeda, nie inne seedy i nie projekt kwerend.
- Jesteś w strefie izolowanej (`allowed_node`), uruchamiany dopiero po zbudowaniu kwerend.
