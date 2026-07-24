# Spec implementacyjny — plugin SLR „search" (do Claude Code / Codex)

> **Przeznaczenie:** dokument wykonawczy do zaimplementowania pluginu. Buduj **fazami, po kolei**; każda faza ma *Definition of Done*. Projekt koncepcyjny i uzasadnienia: `projekt-techniczny-wyszukiwanie.md` (kształty kontraktów §6.3, flow §6.2, minimalny zestaw §8d, silnik §8b, pętla §8c). Manifest wykonawczy: `shared/graphs/search.graph.json`.
> **Zasady twarde:** czysty **Python stdlib**, brak venv w zainstalowanym pluginie, zależności 3rd-party tylko **vendorowane**; hosty Claude Code + Codex; MCP przez stdio JSON-RPC 2.0; identyfikatory/kod EN, prompt PL/EN. Bierzemy z `inspiration` tylko podzbiór z §8d — **nic ponadto**.

---

## 0. Kolejność budowy (fazy)

1. **F0** Szkielet repo + `plugin.manifest.json` + build/install.
2. **F1** Rdzeń `shared/scripts/core/` (podzbiór z §8d).
3. **F2** Kontrakty `shared/contracts/*.schema.json` (21 + 2 wzorce).
4. **F3** Rejestr `shared/config/frameworks.json`.
5. **F4** MCP: `mcp/server_core.py` + `mcp/search_server.py` (toole `search_*`).
6. **F5** Flow: `shared/scripts/search/search_flow.py` + moduły węzłów.
7. **F6** Agenci `agents/*.md` (6) + skill `skills/sr-orchestrate-search`.
8. **F7** Vendoring `_vendor/pypdf` + `seed_extract`.
9. **F8** Packaging host (`build-plugin.py` → `dist/claude`, `dist/codex`).
10. **F9** Testy (kontrakty, `graph_check`, flow na mockach, izolacja).

Każda faza jest samodzielnie testowalna. F1–F4 są bez LLM (deterministyczne).

---

## 1. Struktura katalogów (docelowa)

```
plugin.manifest.json            # źródło prawdy: metadata, components, hosts, mcpServers
install.sh / install.ps1
requirements-dev.txt            # tylko dev (pytest); NIE runtime
scripts/
  build-plugin.py               # composes dist/claude, dist/codex
  install_plugin.py
  dev-setup.sh / dev-setup.ps1
agents/                         # 6 plików, jeden per węzeł-agent
  sr-a01-select-framework.md  sr-a02-decompose-questions.md
  sr-a03-build-synonyms.md    sr-a04-seed-fields.md
  sr-a05-analyze-questions.md sr-a06-consolidate-concepts.md
commands/
  search.md                     # slash-command (tylko host Claude)
  adapters/search.claude.md  adapters/search.codex.md
skills/
  sr-orchestrate-search/
    SKILL.md
    adapters/claude.md  adapters/codex.md
    adapters/claude.frontmatter.yaml  adapters/codex.frontmatter.yaml
shared/
  config/frameworks.json
  contracts/*.schema.json       # patrz F2
  graphs/search.graph.json      # JUŻ ISTNIEJE — single source of truth
  scripts/
    core/    __init__.py contracts.py artifacts.py paths.py graphs.py
             event_log.py gate.py graph_check.py state.py handoff.py locators.py
    search/  __init__.py search_flow.py framing.py analyze.py consolidate.py
             scope.py synonyms.py openalex.py boolean.py query_builders.py
             seed_extract.py seed_fields.py coverage.py trace.py
    mcp/     server_core.py  search_server.py
    runners/ __init__.py codex.py stub.py
    _vendor/ pypdf/  pypdf.LICENSE
mocks/search/                   # fixtures dev (boundary inputs, provider responses)
tests/                          # pytest, dev-only
dist/                           # generowany, git-ignored
```

---

## 2. F0 — Szkielet + manifest

**`plugin.manifest.json`** (wzór z inspiration): pola `name`, `version`, `marketplace`, `interface`, `components` (skills=[`skills/sr-orchestrate-search`], agents=[6 plików], commands=[`commands/search.md`], shared=[`shared`]), `mcpServers` = `{ "sr-search": { "command": "{python}", "entrypoint": "shared/scripts/mcp/search_server.py" } }`, `hosts` = `{ claude:{includeCommands:true, includeAgents:true, manifestDir:".claude-plugin"}, codex:{includeCommands:false, includeAgents:true, manifestDir:".codex-plugin"} }`.

**`build-plugin.py` / `install_plugin.py` / `install.sh|ps1`** — port 1:1 z inspiration (patrz `inspiration/scripts/`), z podmienioną nazwą pluginu i jednym serwerem MCP.

**DoD F0:** `python scripts/build-plugin.py --host all` tworzy `dist/claude` i `dist/codex` z pustymi (ale obecnymi) komponentami; `install.sh --claude --dry-run` przechodzi.

---

## 3. F1 — Rdzeń `core/` (podzbiór z §8d)

Wszystko **stdlib**, offline, deterministyczne. Sygnatury (minimalne API):

```python
# contracts.py — rejestr + walidator (podzbiór JSON-Schema: type/required/properties/items/enum)
def register(ref: str, schema: dict) -> None
def load_contracts(dir="shared/contracts") -> None          # auto-rejestr z plików *.schema.json
def validate(payload: dict, ref: str) -> dict               # -> {"ok": bool, "errors": [str]}
def validate_envelope(payload: dict) -> dict

# artifacts.py — store artifact://path#/pointer + hydracja
SCHEME = "artifact://"
def store(rel_path: str, payload: dict, *, base=None) -> str # -> ref
def hydrate(ref: str, *, base=None) -> dict
def ref_for(rel_path: str, *, base=None) -> str

# paths.py — katalogi runtime pod .sragents/ (override: SRAGENTS_HOME)
def home() -> Path
def drafts_dir() -> Path;  def logs_dir() -> Path;  def artifacts_dir() -> Path
def knowledge_seeds_dir(task_id: str) -> Path                # knowledge/seeds/<task_id>/

# graphs.py — loader manifestu
def load(graph_id="search") -> dict
def nodes(m) -> list[dict];  def node(m, name) -> dict
def op(m, node_name, op_name) -> str                         # nazwa toola MCP
def route_back(m, node_name) -> dict | None
def isolation(m) -> dict

# event_log.py — append-only trace {ts, run_id, node, action, status, detail}
def open_log(ns: str) -> "Log"
class Log:
    def append(self, node, action, *, status="ok", detail=None) -> None
    def span(self, node, action, *, kind="op", duration_ms=0.0, status="ok", detail=None) -> None

# state.py — MINIMALNY: task_id, mapa {artifact_name: ref}, faza, resume_token, checkpoint
class State:
    task_id: str
    refs: dict[str, str]            # np. {"framed_question@1": "artifact://..."}
    phase: str
    resume_token: str | None
    def put(self, name: str, ref: str) -> None
    def get(self, name: str) -> str | None
    def save_checkpoint(self) -> None;  @classmethod def load_checkpoint(cls, token) -> "State"

# gate.py — user-gate: prepare(report) -> pause; finalize(decisions) -> freeze | route_back
def present(gate_node: dict, report: dict) -> dict           # payload dla hosta (pause)
def resolve(gate_node: dict, decisions: dict) -> dict        # -> {"action": ..., "route_back": ...|None}

# graph_check.py — checki statyczne (rozszerzone o nasze reguły)
def check(m: dict) -> list[str]                              # patrz §9 reguły

# handoff.py (◑) — TYLKO emit exit-bundle
def emit_handoff(bundle: dict, contract_ref: str, name: str, *, base=None) -> dict

# locators.py (◑) — adresowanie po nazwie
def agent_path(name: str) -> Path
```

**Nie portujemy:** `engine.py` (generyczny run z reviewer), `revision.py` (ewent. sam `AttemptCounter`), `validate_state.py`.

**DoD F1:** `pytest tests/test_core.py` — round-trip `store/hydrate`, `validate` na przykładach OK/FAIL, `graphs.load("search")` zwraca 16 węzłów, `paths` respektuje `SRAGENTS_HOME` (tmp).

---

## 4. F2 — Kontrakty (`shared/contracts/*.schema.json`)

21 własnych + `envelope@1`, `pdf_extract_result@1` (wzorce z inspiration). Pola: patrz `projekt-techniczny-wyszukiwanie.md §6.3`. Każdy plik: `{"$id":"<name>@1", "type":"object", "required":[...], "properties":{...}}` (podzbiór JSON-Schema wspierany przez `contracts.py`). Lista plików:

```
research_questions_input.schema.json   framework_choice.schema.json
question_decomposition.schema.json     framed_question.schema.json
question_analysis.schema.json          consolidated_concepts.schema.json
search_scope.schema.json               synonym_table.schema.json
enriched_synonym_table.schema.json     boolean_plan.schema.json
database_query.schema.json             database_queries.schema.json
query_review.schema.json               query_edit.schema.json
query_audit.schema.json                seed_intake.schema.json
seed_terms.schema.json                 coverage_report.schema.json
coverage_feedback.schema.json          approved_search_strategy.schema.json
envelope.schema.json                   pdf_extract_result.schema.json
```
(`research_questions_input@1` = boundary; `pdf_extract_result@1` port z inspiration.)

**DoD F2:** `contracts.load_contracts()` rejestruje wszystkie bez błędu; `graph_check` potwierdza, że każdy `input_contract`/`output_contract`/`produces` z manifestu ma zarejestrowany schemat.

---

## 5. F3 — Rejestr frameworków (`shared/config/frameworks.json`)

Struktura wg `projekt-techniczny §5`: per framework `{ slots: { <slot>: { query_block: bool, criteria: str } }, best_for: str }`. Cztery wpisy: `pico, pico_qual, spider, spice`. Używany przez `search_framework_select_prepare` (wszystkie) i `search_decompose_prepare` (wybrany).

**DoD F3:** plik waliduje się jako JSON; `framing.load_frameworks()` zwraca 4 frameworki z niepustymi slotami i flagami `query_block`.

---

## 6. F4 — MCP (`server_core.py` + `search_server.py`)

**`server_core.py`** — port 1:1 z inspiration: `make_handle(server_info, tools, dispatch, prompts=(), prompt_handler=None)` + pętla stdio; owija każdy `tools/call` w audyt `event_log`.

**`search_server.py`** — rejestr `tools` (schematy wejścia) + `dispatch` (nazwa → funkcja). Każda funkcja zwraca JSON-serializowalny wynik; deleguje do modułów `search/`. Serwer bootstrapuje `sys.path` na `shared/scripts` (jak inspiration).

**Pełny zestaw toolów `search_*`** (grupami; `*_ref` = `artifact://`):

*Framing / analiza / konsolidacja (agentowe: prepare składa kontekst, finalize waliduje+zapisuje):*
- `search_framework_select_prepare(input_ref)` → `{context:{questions, frameworks}}`
- `search_framework_select_finalize(envelope)` → `{ref: framework_choice@1}`
- `search_decompose_prepare(framework_choice_ref)` → `{context}`
- `search_decompose_tasks_prepare(framework_choice_ref)` → `{tasks:[{question_id, context}]}`   *(fanout)*
- `search_decompose_partial_finalize(question_id, envelope)` → `{ref: question_decomposition@1}`
- `search_decompose_aggregate(refs[])` → `{ref: framed_question@1}`
- `search_analyze_questions_prepare(framed_question_ref)` → `{context}`
- `search_analyze_questions_finalize(envelope)` → `{ref: question_analysis@1}`
- `search_consolidate_prepare(framed_question_ref)` → `{context}`
- `search_consolidate_finalize(envelope)` → `{ref: consolidated_concepts@1}`

*Bramki (prepare → report; finalize → freeze|route_back):*
- `search_framework_gate_prepare()` → `{report:{framework_choice, framed_question, question_analysis}}`
- `search_framework_finalize(decisions)` → `{approved_ref | route_back}`
- `search_scope_gate_prepare()` → `{context}`;  `search_scope_finalize(decisions)` → `{ref: search_scope@1}`
- `search_query_gate_prepare()` → `{ref: query_review@1}`   *(ładuje database_queries, breakdown, provenance, warnings)*
- `search_openalex_count(database_queries_ref)` → `{hit_counts:{openalex_total, per_concept}}`
- `search_query_review_finalize(decisions)` → `{approved_ref | query_edit@1(route_back→s02)}`
- `search_query_audit(event)` → `{ref: query_audit@1}`   *(append lifecycle)*
- `search_seed_gate_prepare()` → `{query_snapshot, prompt}`
- `search_seed_scaffold(paths[])` → `{moved:[{original, scaffold}]}`   *(MOVE do knowledge/seeds/)*
- `search_seed_intake_finalize(mapping)` → `{ref: seed_intake@1}`
- `search_gate_prepare()` → `{report:{database_queries, coverage_report, query_audit}}`
- `search_strategy_finalize(decisions)` → `{ref: approved_search_strategy@1 | route_back(iterate)}`
- `search_trace(entry)` → `{ok}`   *(dopisuje wpis PRISMA-S)*

*Deterministyczne (skrypty):*
- `search_synonyms_prepare(consolidated_ref)`/`search_synonyms_finalize(envelope)` → `synonym_table@1`
- `search_openalex_enrich(synonym_table_ref)` → `enriched_synonym_table@1`   *(OpenAlex Topics API; fail-open)*
- `search_build_boolean(enriched_ref, scope_ref, [query_edit_ref])` → `boolean_plan@1`
- `search_query_build_scopus|wos|gscholar|openalex(boolean_ref)` → `database_query@1`
- `search_queries_aggregate(query_refs[])` → `database_queries@1`
- `search_seed_extract(seed_intake_ref)` → `pdf_extract_result@1[]`   *(vendored pypdf, per seed, fanout)*
- `search_seed_fields_prepare(pdf_extract_ref)`/`search_seed_fields_finalize(envelope)` → `seed_terms@1`
- `search_coverage_check(seed_terms_ref, boolean_ref)` → `{coverage_report@1, coverage_feedback@1}`

Każdy `*_finalize`/deterministyczny tool **waliduje wynik kontraktem** przed `store` i zwraca ref (wzorzec `produced[]` z inspiration — worker nie pisze plików).

**DoD F4:** `tools/list` zwraca komplet; wywołanie deterministycznych toolów na mockach (`mocks/search/`) daje artefakty zgodne z kontraktami; `search_openalex_enrich`/`search_openalex_count` mają tryb offline (mock) do testów.

---

## 7. F5 — Flow (`search/search_flow.py` + moduły węzłów)

`search_flow.py` orkiestruje graf używając prymitywów core (bez generycznego `engine.py`). Nie duplikuje logiki węzłów — te są w modułach `search/*.py`, wołanych przez toole MCP.

**EngineSpec (dla grafu search):**
```python
@dataclass
class SearchSpec:
    graph_id = "search"
    input_contract = "research_questions_input@1"
    output_contract = "approved_search_strategy@1"
    def scoped_input(self, node, state) -> dict     # buduje ctx.input z input_contract + upstream
    def isolation_filter(self, node, upstream) -> dict  # usuwa restricted refy dla forbidden nodes
```

**Pętla `run(spec, input_ref, *, node_runner, gate_handler, resume_token=None, decisions=None)`:**
1. Wejście: waliduj `research_questions_input@1`, zapisz do store, init `State`.
2. Iteruj `sequence` respektując `depends_on`; dla każdego węzła zbuduj `ctx={input, upstream}` z **filtrem izolacji** (§ isolation).
3. Dyspozycja per `kind`:
   - `agent` → `node_runner(node, ctx, log)` (Claude Task / `codex exec` / stub); wynik `envelope@1`; `*_finalize` waliduje+zapisuje.
   - `agent` z `fanout` → `*_tasks_prepare` → N× `node_runner` (serial v1) → `*_aggregate`.
   - `script` → wywołaj `run`/multi-op tool(e) MCP.
   - `user-gate` → `*_gate_prepare` → **pauza** (checkpoint + `resume_token`); po wznowieniu `*_finalize(decisions)`.
4. **route_back:** jeśli finalize gate/coverage zwróci route_back → skocz do `target`, wstrzyknij `via_contract` (np. `coverage_feedback@1`/`query_edit@1`), re-run downstream; **cache skip** dla węzłów o niezmienionych wejściach (patrz §8c projektu — seedy). Licznik iteracji (opcjonalny cap).
5. Wyjście: `search_strategy_finalize` → `emit_handoff(approved_search_strategy@1)`.

**Moduły węzłów `search/`** (czysta logika, wołana przez toole):
`framing.py` (select+decompose), `analyze.py`, `consolidate.py`, `scope.py`, `synonyms.py`, `openalex.py` (klient Topics+count), `boolean.py`, `query_builders.py` (4 adaptery składni), `seed_extract.py` (pypdf), `seed_fields.py`, `coverage.py`, `trace.py` (PRISMA-S + query_audit).

**DoD F5:** `search_flow.run(..., node_runner=stub)` przechodzi cały graf na mockach do pierwszej bramki, pauzuje, wznawia z `decisions`, dochodzi do `approved_search_strategy@1`; route_back coverage→synonimy pomija seed-gate (cache) i przelicza coverage.

---

## 8. F6 — Agenci (`agents/*.md`) + skill

Każdy agent `.md` (czytany identycznie przez Claude i Codex): sekcje `# <name>`, `## Rola`, `## Wejście` (kontrakt), `## Wyjście` (kontrakt + `envelope@1`), `## Zasady` (w tym izolacja: „nie masz i nie prosisz o seedy"), `## Required Skills` (jeśli). Frontmatter modelu: z `model_bindings` manifestu.

| Plik | Rola | Wej → Wyj |
|---|---|---|
| `sr-a01-select-framework.md` | wybór 1 frameworka + uzasadnienie | `research_questions_input@1` → `framework_choice@1` |
| `sr-a02-decompose-questions.md` | dekompozycja per pytanie (izolowany kontekst) | `framework_choice@1` → `question_decomposition@1` |
| `sr-a05-analyze-questions.md` | atomowość/nakładanie/odpowiadalność + rekomendacje | `framed_question@1` → `question_analysis@1` |
| `sr-a06-consolidate-concepts.md` | scalenie w 1 zestaw konceptów | `framed_question@1` → `consolidated_concepts@1` |
| `sr-a03-build-synonyms.md` | synonimy EN per koncept | `consolidated_concepts@1` → `synonym_table@1` |
| `sr-a04-seed-fields.md` | pola seeda (izolowany, per seed) | `pdf_extract_result@1` → `seed_terms@1` |

**Skill `sr-orchestrate-search`** — `SKILL.md` (neutralny: sekwencja, bramki, izolacja, prezentacja raportów) + `adapters/{claude,codex}.md` (host-specific: jak wołać node_runner/gate) + `*.frontmatter.yaml`.

**DoD F6:** `graph_check` potwierdza, że każdy węzeł-agent z manifestu ma plik `.md`; skill renderuje się per host w buildzie.

---

## 9. `graph_check` — reguły (rozszerzenie)

```
1. Każdy node.name z sequence istnieje w nodes; sequence topologiczny wg depends_on.
2. Każdy input_contract/output_contract/produces jest zarejestrowanym kontraktem.
3. Producent input_contract danego węzła ∈ jego depends_on  (lub jawnie w gate_report/„loaded").
4. Każdy node kind:"agent" ma plik agents/<name>.md.
5. Izolacja: żaden forbidden_node nie ma restricted_artifact w depends_on ani gate_report.
6. route_back: każdy target istnieje; via_contract (jeśli jest) jest zarejestrowany.
7. Każda operacja węzła mapuje się na tool zarejestrowany w search_server.
```
(Reguła 3 wychwyciłaby błędy `s02`/`a03` z review — dodaj jako test regresji.)

---

## 10. F7–F9 — Vendoring / packaging / testy

- **F7 Vendoring:** skopiuj `pypdf` do `_vendor/`; `seed_extract.py` dokleja `_vendor` do `sys.path` (wzorzec `inspiration/g01/pdf_extract.py`), fail-closed/degraded przy skanach.
- **F8 Packaging:** `build-plugin.py --host all` → `dist/claude` (z commands) + `dist/codex` (bez commands), wstrzyknięcie adapterów skilla, `.mcp.json` z `{python}`. Weryfikacja `graph_check` na obu bundlach.
- **F9 Testy:** `test_core`, `test_contracts` (OK/FAIL per kontrakt), `test_graph_check` (w tym reguła 3 + izolacja), `test_flow_stub` (cały graf na stubie + pauzy/wznowienia + route_back z cache), `test_query_builders` (składnia Scopus/WoS/GScholar/OpenAlex), `test_openalex` (mock Topics/count), `test_isolation` (forbidden node nie dostaje seed refów).

---

## 11. Główne klasy / kontrakty API (skrót)

```python
NodeRunner = Callable[[dict, dict, "Log"], dict]     # (node, ctx, log) -> envelope@1
GateHandler = Callable[[dict], dict]                  # (gate_payload) -> decisions

# envelope@1 (uniwersalny wynik węzła)
{ "schema_version":"envelope@1", "status":"ok|error", "produced":[{type, ref, schema_version}],
  "summary":str, "issues":[...], "metrics":{...} }

# ctx przekazywany agentowi
{ "input": <scoped input>, "upstream": { producer_node: ref }, "review": None }
```
Runnery: `runners/codex.py` (`codex exec --output-last-message`, envelope-constrained), `runners/stub.py` (no-op ok-envelope). Host Claude: node_runner = Task tool (w orchestratorze).

---

## 12. Definition of Done (całość)

- `python scripts/build-plugin.py --host all` zielone; `graph_check` na źródle i obu bundlach bez błędów.
- Cały graf przechodzi na stubie z mockami: 3 bramki pauzują/wznawiają, route_back coverage działa z cache seedów, wyjście `approved_search_strategy@1` waliduje się kontraktem.
- Deterministyczne toole (boolean, 4 buildery, coverage, openalex enrich/count) mają testy na mockach.
- Izolacja: test dowodzi, że węzły `forbidden_nodes` nigdy nie otrzymują seed-artefaktów.
- Zero zależności 3rd-party w runtime (poza vendored `pypdf`); `pip`/venv niepotrzebne do uruchomienia.

**Zakres świadomie POZA v1 (backlog §9 projektu):** snowballing/grey-lit (G3), PRESS (G4), walidacja składni per baza (G5), synonimy wielojęzyczne (G6), wykonywanie kwerend, deskryptory dziedzinowe, OCR.
