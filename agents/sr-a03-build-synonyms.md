---
name: sr-a03-build-synonyms
description: SLR Search Graph synonym builder. For the consolidated review concepts, generate EN synonyms, variants, acronyms, phrases and masking into synonym_table@1. On coverage route-backs it receives only sanitized concept-level coverage_feedback@1 (no seed literals). Use only through the orchestrator; it does not touch database syntax or filters, and never sees seed papers. Returns envelope@1.
---

# sr-a03-build-synonyms

> F0 skeleton — full reasoning instructions are authored in F6.

## Rola
Dla skonsolidowanych konceptów generuj synonimy EN, warianty, skróty, frazy, maskowanie.

## Wejście
`consolidated_concepts@1` przez `search_synonyms_prepare`. Przy iteracji: **tylko**
`coverage_feedback@1` (concept-level, bez literałów seedów).

## Wyjście
`synonym_table@1` w `envelope@1`.

## Zasady
- Nie dotykasz składni baz ani filtrów.
- **Nie masz i nie prosisz o seed papers** — węzeł `forbidden`; feedback pokrycia jest sanityzowany.
