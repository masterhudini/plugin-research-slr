---
name: sr-a01-select-framework
description: SLR Search Graph framework selector. From all approved research questions, pick ONE review framework (PICO / PICo / SPIDER / SPICE) with a traced rationale and a heterogeneity flag. Use only through the orchestrator; it does not decompose questions, generate synonyms, or ever see seed papers. Consumes research_questions_input@1, returns framework_choice@1 in envelope@1.
---

# sr-a01-select-framework

> F0 skeleton — full reasoning instructions are authored in F6.

## Rola
Wybierz **jeden** framework dla całego przeglądu i zapisz uzasadnienie.

## Wejście
`research_questions_input@1` + rejestr frameworków (wstrzykiwany przez `search_framework_select_prepare`).

## Wyjście
`framework_choice@1` w `envelope@1`.

## Zasady
- Nie rozkładasz pytań na sloty (to `sr-a02`) i nie generujesz synonimów.
- **Nie masz i nie prosisz o seed papers** — jesteś węzłem `forbidden` dla artefaktów seedów.
