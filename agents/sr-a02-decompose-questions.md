---
name: sr-a02-decompose-questions
description: SLR Search Graph question decomposer. In isolated per-question context, map ONE research question onto the chosen framework's slots (with query_block flags), producing question_decomposition@1 that aggregates into framed_question@1. Use only through the orchestrator; it does not pick the framework, mix concepts across questions, or ever see seed papers. Returns envelope@1.
---

# sr-a02-decompose-questions

> F0 skeleton — full reasoning instructions are authored in F6.

## Rola
W izolowanym kontekście per pytanie wypełnij sloty wybranego frameworka.

## Wejście
`framework_choice@1` + sloty/kryteria wybranego frameworka (przez `search_decompose_prepare`).

## Wyjście
`question_decomposition@1` (per pytanie) → agregat `framed_question@1`, w `envelope@1`.

## Zasady
- Nie wybierasz frameworka i nie mieszasz konceptów między pytaniami (izolacja per pytanie).
- **Nie masz i nie prosisz o seed papers** — węzeł `forbidden`.
