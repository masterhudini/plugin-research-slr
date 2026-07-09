# CLAUDE.md — plugin SLR „search"

Plugin agentowy dla **Claude Code + Codex** automatyzujący etap **wyszukiwania** w systematic literature review (SLR): od pytań badawczych do gotowych kwerend per baza + logu PRISMA-S. Bez wykonywania wyszukiwania (OpenAlex API tylko do wzbogacenia synonimów i szacowania liczby trafień).

## Dokumenty (czytaj w tej kolejności)

1. `spec-implementacja-wyszukiwanie.md` — **co budować**, fazami (F0–F9), z Definition of Done. To główna instrukcja.
2. `shared/graphs/search.graph.json` — **źródło prawdy** grafu (16 węzłów, kontrakty, operacje, izolacja, route_back).
3. `projekt-techniczny-wyszukiwanie.md` — **dlaczego/jak**: kształty kontraktów (§6.3), flow danych (§6.2), opis węzłów (§4), rozszerzenia silnika (§8b), pętla iteracji (§8c), minimalny zestaw z inspiration (§8d).

`procedura-slr.md` = tło metodyczne (rzadko potrzebne do kodu). `inspiration/` = działający plugin-wzorzec — **czytaj wskazane pliki**, nie kopiuj całości.

## Zasady twarde (NIE łamać)

- **Runtime = czysty Python stdlib.** Zero zależności 3rd-party w działającym pluginie. Zero venv.
- **Zależności 3rd-party tylko vendorowane** (`shared/scripts/_vendor/`), doklejane do `sys.path`. Dziś tylko `pypdf` (seed-extract).
- **Bierzemy z `inspiration` TYLKO podzbiór z §8d.** Nie portuj `engine.py` (generyczny run z reviewer), `revision.py`, `validate_state.py`, ani żadnych `g01/g02/g03` skilli/agentów/skryptów/kontraktów.
- **Każdy skill / tool / moduł musi mieć węzeł, który go wywołuje.** Brak konsumenta = nie wchodzi.
- **Determinizm vs osąd:** mechanika = deterministyczny tool MCP (bez skilla); osąd = agent LLM z instrukcją w `.md`. Jedyny skill = `sr-orchestrate-search`.
- **Izolacja seedów (krytyczna):** artefakty `seed_intake@1`, `pdf_extract_result@1`, `seed_terms@1`, `coverage_report@1` NIGDY nie trafiają do węzłów z `isolation.forbidden_nodes`. Route_back coverage→synonimy niesie tylko `coverage_feedback@1` (concept-level, bez literałów seedów).
- **Hosty:** repo = źródło prawdy; `build-plugin.py` generuje `dist/claude` i `dist/codex`. Nie edytuj `dist/` ręcznie. Skille renderowane per host (adaptery). MCP przez stdio JSON-RPC 2.0.
- **Kontrakty wersjonowane `type@major`.** Każdy artefakt walidowany kontraktem na wejściu i wyjściu węzła. Dane krążą jako `artifact://` refy.

## Kolejność budowy

F0 szkielet+manifest → F1 core → F2 kontrakty → F3 frameworks.json → F4 MCP → F5 flow → F6 agenci+skill → F7 vendoring → F8 packaging → F9 testy. F1–F4 są bez LLM i samodzielnie testowalne — zacznij od nich.

## Pliki z `inspiration/` do przeczytania per faza

- **F0:** `plugin.manifest.json`, `scripts/build-plugin.py`, `install.sh`/`install.ps1`
- **F1:** `shared/scripts/core/{contracts,artifacts,paths,graphs,event_log,gate,graph_check,state,handoff,locators}.py`
- **F4:** `shared/scripts/mcp/server_core.py`, `research_server.py` (wzór dispatchu)
- **F5:** `shared/scripts/g02/g02_flow.py`, `shared/scripts/runners/{codex,stub}.py`
- **F7:** `shared/scripts/g01/pdf_extract.py`, `_vendor/pypdf/`

## graph_check — reguły (test regresji)

1. `sequence` topologiczny wg `depends_on`; każdy węzeł istnieje.
2. Każdy `input_contract`/`output_contract`/`produces` = zarejestrowany kontrakt.
3. **Producent `input_contract` węzła ∈ jego `depends_on`** (lub jawnie w `gate_report`/loaded). ← wychwytuje realne błędy, dodaj test.
4. Każdy `kind:"agent"` ma plik `agents/<name>.md`.
5. Żaden `forbidden_node` nie ma restricted-artefaktu w `depends_on`/`gate_report`.
6. Każdy `route_back.target` istnieje; `via_contract` zarejestrowany.
7. Każda operacja węzła mapuje się na tool w `search_server`.

## Konwencja węzłów (ustalona w F4.5 — NIE mieszać)

Mechanika każdego węzła w **jednym** miejscu: `shared/scripts/search/nodes/<nazwa-węzła>/` (nazwa katalogu = nazwa węzła z grafu, z myślnikami). W środku funkcje o nazwach = **role operacji** z `graph.json` (`prepare`, `run`, `prepare_tasks`, `partial_finalize`, `aggregate`, gate `finalize`, …). Węzeł może rozbić operacje na kilka plików i re-eksportować w `__init__.py`.

- **`search_server.py` = cienki, buduje dispatch z grafu.** Dla `{rola: tool}` podpina funkcję z `nodes/<węzeł>/` albo **generyczny default**: `finalize` (agenci) = walidacja `node.output_contract` + `store`; `trace`/`estimate`/`audit_*` = wspólne helpery. Dzięki temu reguła 7 `graph_check` trzyma z definicji (nazwy toolów pochodzą z grafu).
- **Cross-węzłowe (użyte przez >1 węzeł) → `shared/scripts/search/common/`** (klient OpenAlex, rejestr frameworków, trace PRISMA/audit, quoting, seam `io.produce`/`hydrate`). NIE kopiować do węzłów.
- **Kontrakty zostają płasko w `shared/contracts/`** (referowane po nazwie typu z wielu miejsc; `envelope@1`/`pdf_extract_result@1` nie mają jednego producenta). `agent.md` zostaje w `agents/` (host odkrywa agentów tylko tam).
- Żeby zrozumieć węzeł `X`: `agents/X.md` (osąd) + `nodes/X/` (mechanika) + kontrakt w `shared/contracts/`.

## Runtime / ścieżki

Artefakty maszynowe pod `.sragents/` (override `SRAGENTS_HOME`), git-ignored. Kopie PDF seedów (user-inspectable) pod `knowledge/seeds/<task_id>/`. Tracing: `event_log` + `query_audit@1` → log PRISMA-S.

## Dev

`bash scripts/dev-setup.sh` (venv tylko do pytest, NIE do runtime) → `python -m pytest`. Build: `python scripts/build-plugin.py --host all`. Po zmianach źródeł: rebuild + `graph_check` na źródle i obu bundlach.
