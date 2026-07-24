# Projekt — Etap Wyszukiwania SLR (plugin dla Claude Code + Codex)

> **Jedyny dokument projektu** dla etapu wyszukiwania. Zastępuje wcześniejsze `wymagania-funkcjonalne-wyszukiwanie.md` i `analiza-wezlow-wyszukiwanie.md` (scalone tutaj).
> Referencja metodyczna: `procedura-slr.md`. Manifest wykonawczy: `shared/graphs/search.graph.json`.
> Status: **v1.5** (§8d — minimalny zestaw z inspiration: bierzemy tylko potrzebny podzbiór core/MCP/runners, resztę zostawiamy; §8b G1; §8c G2; G3–G11 backlog §9). Review §8a; fix `a03`/`s02` depends_on; kontrakty 21/21.
> Konwencja: proza PL; identyfikatory, kontrakty, kod i synonimy w **EN** (synonimy EN-only w v1).

---

## 1. Zakres i decyzje funkcjonalne

Zakres: **wyłącznie etap wyszukiwania** SLR. Wyjście = **kwerendy per baza + log PRISMA-S**, bez wykonywania wyszukiwania (OpenAlex API tylko do wzbogacenia synonimów i — w v2 — walidacji dynamicznej).

Ustalenia (FR):
- **FR-1 Framework:** katalog PICO / PICo / SPIDER / SPICE; **jeden framework dla całego przeglądu**, wybierany z uzasadnieniem; dekompozycja pytań niezależna, potem **konsolidacja w jeden zestaw konceptów** → jedna strategia wyszukiwania (SLR-correct).
- **FR-2 Synonimy:** generowane przez agenta LLM (EN).
- **FR-3 Kontrolowane słownictwo:** przez **OpenAlex Topics/Concepts API** (Scopus/WoS/GScholar nie mają thesaurusa). OpenAlex w v1 pełni podwójną rolę: baza + źródło terminów.
- **FR-4 Kryteria kwalifikowalności:** zbierane od usera (filtry). Rozdzielić `filters_for_query` (do kwerend) od `criteria_for_screening` (na późniejszy screening).
- **FR-5 Bazy:** user wybiera z listy. **v1: Scopus, WoS, Google Scholar (pomocnicza), OpenAlex.**
- **FR-6 Kwerendy:** deterministyczny builder per baza (adapter składni).
- **FR-7 Walidacja:** **seed papers** (znane trafne artykuły) — sprawdzenie, czy kwerenda by je złapała. v1 = **statyczna** (pokrycie terminów); intake seedów z PDF (zvendorowany pypdf); dynamiczna (OpenAlex) = v2. **Seedy zbierane dopiero na końcu (user-seed-gate), po zbudowaniu kwerend, i ściśle izolowane od agentów projektujących kwerendy — patrz §4a.**

**Seed papers — definicja:** kilka (3–5 per pytanie) artykułów, o których badacz już wie, że są trafne. Służą jako „golden set" do testu recall: jeśli zbudowana kwerenda ich nie obejmuje, jest za wąska → iteracja synonimów. Jedyny obiektywny sprawdzian wyczerpania wyszukiwania w v1.

---

## 2. Architektura przejęta z `inspiration` (skrót)

| Warstwa | Decyzja |
|---|---|
| Runtime | Czysty Python **stdlib**, brak venv; MCP zbindowany do interpretera przy instalacji. |
| Zależności 3rd-party | **Vendoring** (`shared/scripts/_vendor/pypdf`) doklejany do `sys.path`. |
| Host | Claude Code + Codex; repo = źródło prawdy; `build-plugin.py` → `dist/claude` + `dist/codex`; różnice hosta w `plugin.manifest.json → hosts`. |
| MCP | Serwer stdio JSON-RPC 2.0 (stdlib); deterministyczne szwy `prepare`/`finalize`/`run`; wynik = `envelope@1`. |
| Adaptery | (a) skille: `SKILL.md` + `adapters/{claude,codex}.md` + `*.frontmatter.yaml`; (b) per-baza buildery = „deterministic adapters"; (c) host-runnery (`codex exec` / Claude Task) za szwem `node_runner`. |
| Graf | `*.graph.json` = jedyne źródło prawdy; węzły z `input/output_contract`, `operations`, `depends_on`; `retry_matrix`, `model_bindings`, `reviewer`. |
| Kontrakty | Wersjonowane `type@major`; `envelope@1`; handoff = freeze→validate→store→typed ref. |
| Gates & reviewer | user-gate = jawna akceptacja hosta; reviewer = jeden agent z per-node `review_profile` + pętla rewizji. |
| Tracing | `event_log` append-only + span per tool-call; surowiec do logu PRISMA-S. Artefakty pod `.sragents/` (git-ignored). |

Zasada nadrzędna: **osąd → agent LLM ze skillem; mechanika → deterministyczny tool MCP.**

---

## 3. Graf `search` — przepływ i gałęzie

```
sr-a01-select-framework            (agent)  — 1 framework + uzasadnienie
      ↓  framework_choice@1
sr-a02-decompose-questions         (agent, FAN-OUT per pytanie, izolowany kontekst)
      ↓  framed_question@1
sr-a05-analyze-questions           (agent)  — atomowość / nakładanie / odpowiadalność + REKOMENDACJE
      ↓  question_analysis@1
user-framework-gate                (gate)   — raport: framework + dekompozycja + analiza pytań
      │   ├─ revise_questions   → edycja pytań → a01 (cała ścieżka)
      │   ├─ revise_framework   → a01 (pytania zostają)
      │   └─ revise_decomposition → a02 (framework+pytania zostają)
      ↓ approve
sr-a06-consolidate-concepts        (agent)  — DOPIERO po akceptacji: scal koncepty w JEDEN zestaw
      ↓  consolidated_concepts@1
user-scope-gate                    (gate)   — filtry + wybór baz  (BEZ seedów)
      ↓
sr-a03-build-synonyms  (agent)  ◄─────────────────┐   ← agenci projektujący kwerendy
sr-s01-openalex-enrich (script)                   │      SĄ ŚLEPI na seedy
sr-s02-build-boolean   (script)  ◄──────────┐     │
sr-s03-build-queries   (script, op per baza)│     │  ⟲ route_back TYLKO coverage_feedback@1
      ↓  database_queries@1                  │     │     (concept-level, bez literałów seedów)
user-query-gate  (gate)  — „oto kwerenda, co z nią?" edycje OR/AND/NOT (strukturalne)
      │   └─ add_terms / remove_terms / add_exclusion(NOT) / toggle_query_block → build-boolean
      ↓  approve
======= GRANICA IZOLACJI SEEDÓW =================  │
user-seed-gate         (gate)   — TU system prosi o seedy dla przeglądu (garść znanych prac)
      ↓  seed_intake@1                             │
sr-s04-seed-extract    (script/pypdf)              │
sr-a04-seed-fields     (agent, isolated_context)   │
      ↓  seed_terms@1                              │
sr-s05-coverage-check  (script)  ──────────────────┘
      ↓  coverage_report@1
user-search-gate       (gate)   → approved_search_strategy@1 + log PRISMA-S
```

Zależności autorytatywne w `depends_on`; `sequence` = poprawny szereg serialny. **Uwaga:** izolacja seedów wymusiła kolejność serialną (seedy zbierane późno), więc wcześniejszy pomysł gałęzi równoległych upada — cena za brak wycieku zbioru walidacyjnego.

---

## 4a. Izolacja seedów (twarda zasada bezpieczeństwa walidacji)

Seedy to **zbiór testowy**. Gdyby którykolwiek agent po stronie projektu kwerend (a01, a02, a05-analyze, **a03-synonyms**) je zobaczył, „naciągnąłby" strategię pod nie i walidacja przestałaby cokolwiek mierzyć (wyciek zbioru testowego → overfitting recall). Dlatego:

- **System prosi o seedy dopiero na `user-seed-gate`**, PO zbudowaniu kwerend. Wcześniej seedy nie istnieją w kontekście.
- Artefakty `seed_intake@1`, `pdf_extract_result@1`, `seed_terms@1`, `coverage_report@1` są widoczne **wyłącznie** dla: `user-seed-gate`, `sr-s04-seed-extract`, `sr-a04-seed-fields`, `sr-s05-coverage-check`, `user-search-gate` (blok `isolation` w manifeście). **Nigdy** dla a01/a02/a03 ani builderów.
- `sr-a04-seed-fields` ma `isolated_context: true` — widzi tylko treść seeda do rozpoznania pól; nie dotyka projektu kwerend.
- **Route_back sanitizowany:** przy brakach `sr-s05-coverage-check` emituje do `sr-a03-build-synonyms` **tylko `coverage_feedback@1`** — informację poziomu konceptu („koncept X słabo pokryty, rozszerz"), **bez** literalnych terminów z seedów. Agent rozszerza koncept na ślepo, nie „uczy się" słownictwa seedów.

Egzekwowanie: silnik przekazuje węzłowi wyłącznie jego `input_contract` + zadeklarowany `upstream`; blok `isolation` jest źródłem prawdy, co komu wolno. ⚠️ Do dołożenia: check w `graph_check`, że żaden `forbidden_node` nie ma restricted-artefaktu w upstream.

## 4. Węzły — szczegół techniczny

Flagi: ✅ zgodne · ⚠️ do uściślenia · ❓ decyzja otwarta

### sr-a01-select-framework — agent (question_framing) ✅
- **Robi:** z wszystkich pytań wybiera **jeden** framework, zapisuje **uzasadnienie**; flaguje, jeśli pytania są heterogeniczne i nie mieszczą się w jednym frameworku. → `framework_choice@1`.
- **Nie robi:** nie rozkłada pytań na sloty (to a02), nie generuje synonimów.
- **Po co:** spójność metodyczna całego przeglądu; decyzja jawna i śledzona.
- **Trace:** `framework_choice@1` niesie wybór + rationale (część logu odtwarzalności).
- **Instrukcja w agencie .md** (rozumowanie selekcji frameworka). **MCP:** `search_framework_select_prepare` (wstrzykuje pytania + rejestr frameworków z kryteriami **do kontekstu**), `search_framework_select_finalize`.

### sr-a02-decompose-questions — agent, fan-out per pytanie (question_framing) ✅
- **Robi:** dla N pytań spawnuje N agentów w **izolowanym kontekście** (każdy widzi tylko swoje pytanie + wybrany framework + jego sloty/kryteria z rejestru); wypełnia sloty → `question_decomposition@1[i]`; agregat → `framed_question@1`.
- **Nie robi:** nie wybiera frameworka, nie miesza konceptów między pytaniami (izolacja).
- **Po co:** niezależna, równoległa dekompozycja; skaluje się 1→N pytań (wzorzec fan-out `a07`).
- **Instrukcja w agencie .md** (rozumowanie dekompozycji). `search_decompose_prepare` wstrzykuje sloty + kryteria **wybranego** frameworka **do kontekstu** izolowanego agenta. **MCP:** `search_decompose_prepare`, `search_decompose_tasks_prepare` (fan-out), `search_decompose_partial_finalize`, `search_decompose_aggregate`.

### sr-a05-analyze-questions — agent (question_analysis) ✅ (nowy, przed bramką)
- **Robi:** analizuje **same pytania** przez pryzmat ich dekompozycji — czy są **atomowe** (nie dwa w jednym), czy się **nie nakładają** (wspólne koncepty między pytaniami), czy są **odpowiadalne**, czy zakres jest sensowny → `question_analysis@1` = raport + **rekomendacje co zmienić** per pytanie.
- **Nie robi:** nie poprawia pytań sam, nie decyduje o powrocie — to robi user na bramce na podstawie raportu.
- **Po co:** dać userowi konkretne „co jest nie tak i jak poprawić" *zanim* zbudujemy kwerendy. Zastępuje wcześniejszego auto-recenzenta (człowiek decyduje, nie maszyna).
- **Izolacja:** widzi pytania/dekompozycję, **nie** seedy (jest na liście `forbidden_nodes`).
- **Instrukcja w agencie .md.** **MCP:** `search_analyze_questions_prepare`, `search_analyze_questions_finalize`.

### sr-a06-consolidate-concepts — agent (question_framing) ✅ (nowy, SLR-correct, **PO bramce**)
- **Kolejność:** uruchamiany **dopiero po akceptacji na `user-framework-gate`** — konsolidujemy na *zatwierdzonej* dekompozycji, nie przed. Dlatego a05 i a06 są osobne (rozdziela je bramka).
- **Robi:** scala per-pytaniowe dekompozycje w **jeden zestaw konceptów całego przeglądu** (wspólne Population/Intervention stają się blokami kwerendy) → `consolidated_concepts@1`. To realizacja standardu SLR: **jedna strategia wyszukiwania na przegląd**, nie osobna per pytanie.
- **Nie robi:** nie buduje synonimów ani kwerend; nie decyduje o filtrach.
- **Po co:** wiele pytań dzieli wspólne koncepty; szuka się po nich raz, a rozróżnienie „które badanie na które podpytanie" idzie na screening.
- **Tryb opcjonalny:** `query_mode: per_question_strands` (dla genuinnie rozłącznych pytań — różne PICO) omija konsolidację i robi osobne kwerendy. Domyślnie `unified`.
- **Izolacja:** ślepy na seedy (`forbidden_nodes`). **Instrukcja w agencie .md.** **MCP:** `search_consolidate_prepare`, `search_consolidate_finalize`.

### user-framework-gate — user-gate ✅ (raport 3-częściowy, powrót 3-drożny)
- **Kolejność:** analiza (a05) PRZED bramką; konsolidacja (a06) DOPIERO po `approve`.
- **Robi:** pokazuje **raport**: `framework_choice@1` (+ rationale) + `framed_question@1` (dekompozycje) + `question_analysis@1` (analiza pytań + rekomendacje). Jedna decyzja `framing_decision`:
  - `revise_questions` → edycja `research_questions_input` → powrót do **a01** (cała ścieżka).
  - `revise_framework` → powrót do **a01** (pytania zostają).
  - `revise_decomposition` → powrót do **a02** (framework + pytania zostają; re-dekompozycja wskazanych pytań).
  - `approve` → dalej.
- **MCP:** `search_framework_gate_prepare` (składa raport 3-częściowy), `search_framework_finalize`, `search_trace`.

### user-scope-gate — user-gate ✅ (wcześnie, BEZ seedów)
- **Robi:** zbiera `set_eligibility_filters`, `select_databases` i jawne **wykluczenia (NOT)** → `search_scope@1`. **Seedów tu NIE zbiera** (izolacja — §4a).
- **`search_scope@1` w dwóch częściach:** `filters_for_query` (daty/języki/typy dokumentów — do kwerendy), `criteria_for_screening` (populacja, kontekst — na screening, NIE do kwerendy). **Wykluczenia NOT tu NIE są** — przeniesione na `user-query-gate` (na gotowej kwerendzie).
- **MCP:** `search_scope_gate_prepare`, `search_scope_finalize`, `search_trace`.

### sr-a03-build-synonyms — agent (synonym_expansion) ✅
- **Robi:** dla **skonsolidowanych** konceptów przeglądu (`consolidated_concepts@1`) generuje synonimy EN, warianty, skróty, frazy, maskowanie → `synonym_table@1`.
- **Po co:** recall v1 zależy głównie od tego (bazy free-text).
- **Instrukcja w agencie .md** (patrz §7). **MCP:** `search_synonyms_prepare/finalize`. **Zależność:** `[user-scope-gate]`. **Izolacja:** ślepy na seedy; przy iteracji dostaje tylko `coverage_feedback@1` (concept-level).

### sr-s01-openalex-enrich — script (deterministic) ✅
- **Robi:** OpenAlex Topics/Concepts API (`urllib`, `mailto`) → dokłada niezależne terminy → `enriched_synonym_table@1`.
- **⚠️** fail-open przy braku sieci/rate-limit (zwróć tabelę + warning). **MCP:** `search_openalex_enrich`.

### sr-s02-build-boolean — script (deterministic) ✅
- **Robi:** provider-neutralna logika w trzech warstwach → `boolean_plan@1`:
  - **OR** wewnątrz konceptu (wszystkie synonimy jednego „wiadra"), z cudzysłowami dla fraz i zachowanym maskowaniem.
  - **AND** między konceptami — **tylko te ze `query_block: true`** (reszta zostaje na screening).
  - **NOT** jako osobna, końcowa warstwa `AND NOT (excl1 OR excl2)` — dodawana **dopiero na `user-query-gate`** przez usera (nie w ciemno na starcie); agent nigdy nie wymyśla wykluczeń; oszczędnie, preferowane filtry bazy.
- **Deterministyczny:** żadnego osądu — decyzje („po czym szukać", „co wykluczyć") są danymi (`query_block` z rejestru, edycje usera z query-gate przez `query_edit@1`). **MCP:** `search_build_boolean`.

### sr-s03-build-queries — script (deterministic) ✅
- **Struktura (SLR-correct, `query_mode: unified`):** **jedna kwerenda dla całego przeglądu**, w wariantach per baza, zbudowana ze skonsolidowanych konceptów. (Tryb `per_question_strands` = osobne kwerendy per pytanie, tylko dla rozłącznych PICO.)
- **Robi:** tłumaczy `boolean_plan@1` na składnię baz: Scopus `TITLE-ABS-KEY`, WoS `TS=`, GScholar (uproszczona ≤256 zn.), OpenAlex (params API) + aggregate → `database_queries@1`.
- **❓** 1 węzeł z 4 operacjami (dziś) vs 4 osobne węzły `script`. **MCP:** `search_query_build_{scopus,wos,gscholar,openalex}`, `search_queries_aggregate`. **Bez skilla** (deterministyczne).

### user-query-gate — user-gate ✅ (nowy, human-in-the-loop na gotowej kwerendzie)
- **Robi:** pokazuje zbudowaną kwerendę + raport (`query_review@1`) i pyta „co z nią zrobić?". User robi **edycje strukturalne** (nie surowy string): `add_terms`, `remove_terms`, `add_exclusion` (NOT), `toggle_query_block`. Każda edycja → `query_edit@1` → powrót do `sr-s02-build-boolean` (regeneracja, spójność między bazami, odtwarzalność). `approve` → dalej.
- **Po co:** to jedyny punkt, gdzie NOT wchodzi świadomie; badacz koryguje kwerendę zanim ją zwalidujemy seedami.
- **Izolacja:** PRZED seedami — user dopracowuje kwerendę „na czysto", potem dopiero test seedami.
- **MCP:** `search_query_gate_prepare` (składa raport), `search_openalex_count` (liczba trafień), `search_query_review_finalize`, `search_query_audit` (audyt), `search_trace`.

**Pełny audyt kwerendy — `query_audit@1` (per baza, osobno dla każdej kwerendy):**
- **Cykl życia** ze stanami: `query-systemCreated` → `query-userEdited` (może wiele razy) → `query-userAccepted`, każdy ze znacznikiem czasu.
- **Surowy request usera** zapisany dosłownie („dodaj to, usuń tamto") — tak jak user powiedział.
- **Parsowana edycja** `query_edit@1` = `{raw_request, ops[]}`, gdzie `ops` to strukturalne działania (`add_term`/`remove_term`/`add_exclusion`/`toggle_query_block` + koncept + wartość).
- **Snapshot/diff** kwerendy przed i po edycji.
- **Cel dwupoziomowej walidacji:** (1) czy `raw_request` → `ops` sparsowano zgodnie z intencją; (2) czy `ops` → regenerowana kwerenda zastosowano poprawnie. Oba porównywalne z logu.
- `query_audit@1` jest częścią końcowego `approved_search_strategy@1` i logu PRISMA-S.

**Zawartość raportu `query_review@1` (propozycja — do ustalenia):**
1. **Kwerendy per baza** — gotowe stringi (Scopus/WoS/GScholar/OpenAlex), kopiowalne.
2. **Rozbicie koncept → terminy** w czytelnej formie, z oznaczeniem `query_block` (co jest w AND, co tylko na screening).
3. **Proweniencja terminów** — które od LLM (a03), które z OpenAlex-enrich (do kuracji/zaufania).
4. **Szacowana liczba trafień** ✅ **(w v1)** — `meta.count` z OpenAlex (`/works?filter=...&per_page=1`, jeden lekki request, bez pobierania rekordów) + count per koncept (który blok zawęża najbardziej). **Proxy tylko dla korpusu OpenAlex** — nie równa się liczbie z Scopus/WoS (inne korpusy, brak darmowego count API); w raporcie oznaczone jako „OpenAlex ~N".
5. **Zastosowane filtry** (daty/język/typ dokumentu) — jawnie.
6. **Ostrzeżenia** — GScholar skrócony do 256 zn. (przybliżenie), nieobsługiwane maskowanie w danej bazie, przypomnienie o ryzyku NOT.
7. **Diff** — jeśli to iteracja: co się zmieniło vs poprzednia wersja.

### user-seed-gate — user-gate ✅ (jedna kwerenda przeglądu, granica izolacji)
- **Workflow (`query_mode: unified`):** agent pokazuje **jedną kwerendę przeglądu**; user wrzuca PDF-y do projektu i podaje ścieżki do garści znanych trafnych prac (rozłożonych po podtematach przeglądu); system deterministycznie **przenosi** je do `knowledge/seeds/<task_id>/`. (Tryb `per_question_strands`: pętla per kwerenda do podkatalogów `q<i>/`.)
- **Wyjście:** `seed_intake@1` = `{query_snapshot, [scaffold_paths]}`. Pierwszy punkt, w którym seedy wchodzą do systemu (izolacja — kwerenda zbudowana „na ślepo").
- **MCP:** `search_seed_gate_prepare`, `search_seed_scaffold`, `search_seed_intake_finalize`, `search_trace`. **Zależność:** `[user-query-gate]`.

### sr-s04-seed-extract — script (deterministic), fan-out per seed ✅ (izolowany)
- **Robi:** pypdf (vendored) parsuje każdy PDF ze scaffoldu → `pdf_extract_result@1` per seed; fail-closed/degraded przy skanach bez OCR (OCR = v2).
- **MCP:** `search_seed_extract`. **`fanout: per_seed_document`.** **Zależność:** `[user-seed-gate]`.

### sr-a04-seed-fields — agent (seed_field_mapping), `isolated_context: true`, fan-out per seed ✅
- **Robi:** z surowego tekstu rozpoznaje per seed tytuł/abstrakt/keywords → `seed_terms@1`. Widzi tylko treść seeda; nie dotyka projektu kwerend.
- **❓** przy dobrych metadanych/DOI można pobrać pola deterministycznie (Crossref/OpenAlex) i pominąć LLM — v2.
- **Instrukcja w agencie .md.** **MCP:** `search_seed_fields_prepare/finalize`. **`fanout: per_seed_document`.**

### sr-s05-coverage-check — script (deterministic) ✅
- **Robi:** sprawdza, czy terminy wszystkich seedów przeglądu są objęte `synonym_table` + `boolean_plan` **jednej** kwerendy → `coverage_report@1` (pokryte/braki per seed + które koncepty zawiodły + sugestie).
- **Po co:** obiektywny test recall całego przeglądu (FR-7, statyczny).
- **Raport walidacji** trafia na `user-search-gate`.
- **route_back:** braki → `sr-a03-build-synonyms` **przez `coverage_feedback@1`** (sanitizowany, bez literałów seedów; limit `retry_matrix.synonym_expansion` = 2). **Bez skilla.** **MCP:** `search_coverage_check`. **Zależność:** `[sr-s03-build-queries, sr-a04-seed-fields]`.

### user-search-gate — user-gate ✅ (wyjście)
- **Robi:** finalne kwerendy + `coverage_report@1`; user akceptuje i decyduje o brakach (`iterate_synonyms` / `accept_gaps` / `abort`). → `approved_search_strategy@1` (kwerendy + log PRISMA-S + metadane odtwarzalności).
- **❓** dokładna zawartość `approved_search_strategy@1` vs referencja do trace. **MCP:** `search_gate_prepare`, `search_strategy_finalize`, `search_trace`.

---

## 5. Rejestr frameworków (`shared/config/frameworks.json`)

Metodyki różnią się **zestawem slotów i kryteriami ich wypełniania** — to **dane, nie kod**. Rejestr trzyma per framework: listę slotów + krótkie kryterium wypełniania każdego slotu + heurystyki wyboru. `search_framework_select_prepare` wstrzykuje definicje wszystkich frameworków (do wyboru); `search_decompose_prepare` wstrzykuje sloty i kryteria **wybranego** frameworka.

Każdy slot ma też flagę **`query_block`** — czy wchodzi do kwerendy (`AND`), czy zostaje tylko na screening. Metodologicznie nie szuka się po wszystkich slotach: zwykle Population/Intervention = tak, Outcome/Comparison = nie (po nich się screeninguje). To **dane**, więc `sr-s02-build-boolean` pozostaje deterministyczny (czyta flagę, nie decyduje). User może nadpisać domyślne `query_block` na scope-/framework-gate.

Szkic:
```json
{
  "pico":   {"slots": {"population": {"query_block": true, "criteria": "who/what is studied"},
                        "intervention": {"query_block": true, "criteria": "the exposure/action"},
                        "comparison": {"query_block": false, "criteria": "the alternative/control"},
                        "outcome": {"query_block": false, "criteria": "measured effect"}},
             "best_for": "quantitative effect / intervention questions"},
  "pico_qual": {"slots": {"population": {"query_block": true}, "interest": {"query_block": true}, "context": {"query_block": false}},
             "best_for": "qualitative questions"},
  "spider": {"slots": {"sample": {"query_block": true}, "phenomenon_of_interest": {"query_block": true},
                        "design": {"query_block": false, "criteria": "interview, survey, case study..."},
                        "evaluation": {"query_block": false}, "research_type": {"query_block": false}},
             "best_for": "qualitative / mixed-methods"},
  "spice":  {"slots": {"setting": {"query_block": false}, "perspective": {"query_block": false},
                        "intervention": {"query_block": true}, "comparison": {"query_block": false}, "evaluation": {"query_block": false}},
             "best_for": "social science / information / service evaluation"}
}
```
`framed_question@1` niesie per koncept wartość `query_block` (z rejestru lub nadpisaną przez usera), żeby `build-boolean` wiedział, co złączyć w `AND`. Dodanie metodyki = wpis w danych; rozumowanie framingu w agentach `.md`.

---

## 6. Kontrakty (JSON-Schema, `@1`)

Nowe: `research_questions_input@1`, `framework_choice@1`, `question_decomposition@1`, `framed_question@1`, **`question_analysis@1`** (raport analizy pytań + rekomendacje), **`consolidated_concepts@1`** (jeden zestaw konceptów przeglądu do wyszukiwania), `search_scope@1`, `seed_intake@1`, `synonym_table@1`, `enriched_synonym_table@1`, `boolean_plan@1`, `database_query@1`, `database_queries@1`, **`query_review@1`** (raport bramki kwerendy), **`query_edit@1`** (`{raw_request, ops[]}` — surowy request + strukturalne działania), **`query_audit@1`** (cykl życia per kwerenda: created→edited→accepted + surowe requesty + diffy), `seed_terms@1`, `coverage_report@1`, **`coverage_feedback@1`** (sanitizowany sygnał route_back, bez literałów seedów), `approved_search_strategy@1`.
Reużyte z inspiration: `envelope@1`, `pdf_extract_result@1`.

### 6.1 Zasada scopingu (co węzeł widzi, a czego NIE)

Silnik przekazuje każdemu węzłowi **tylko** `ctx = { input: <scoped input wg input_contract>, upstream: { producer: artifact_ref } }`. Węzeł **nie dostaje całego stanu grafu** — jedynie swój `input_contract` + jawnie zadeklarowane refy `depends_on`. Dodatkowo **gate-prepare i skrypty deterministyczne mogą jawnie ŁADOWAĆ nazwane artefakty ze store po refie** (np. bramka ładuje `gate_report`, `coverage-check` ładuje `boolean_plan@1`) — zawsze typowane i re-walidowane; te „doczytania" są wypisane w kolumnie *Wejście* mapy 6.2. Reguła `isolation` obowiązuje **niezależnie** od tego mechanizmu — `restricted_artifacts` nie da się doczytać w `forbidden_nodes`. Dane krążą jako **typowane `artifact://` refy** (handoff: freeze → validate → store), walidowane na wejściu i wyjściu każdego węzła. Trzy skutki:
- **Minimalizm:** węzeł widzi to, czego potrzebuje, nic więcej (mniej powierzchni na błędy i wycieki).
- **Izolacja twarda:** blok `isolation` zabrania, by `restricted_artifacts` (seedy) trafiły do `forbidden_nodes` — nawet jako upstream ref.
- **Odtwarzalność:** każdy handoff jest zapisany i re-walidowany; log PRISMA-S składa się z tych przejść.

### 6.2 Mapa I/O per węzeł

| # | Węzeł | Wejście (consumes) | Wyjście (produces) | NIE dostaje |
|---|---|---|---|---|
| 1 | a01-select-framework | `research_questions_input@1` | `framework_choice@1` | — (seedów jeszcze nie ma) |
| 2 | a02-decompose-questions | `framework_choice@1` + pytania | `framed_question@1` | seedy |
| 3 | a05-analyze-questions | `framed_question@1` | `question_analysis@1` | seedy |
| 4 | user-framework-gate | `framework_choice@1`, `framed_question@1`, `question_analysis@1` | `framed_question@1` (approved) | seedy |
| 5 | a06-consolidate-concepts | `framed_question@1` (approved) | `consolidated_concepts@1` | seedy |
| 6 | user-scope-gate | `consolidated_concepts@1` (kontekst) | `search_scope@1` | seedy |
| 7 | a03-build-synonyms | `consolidated_concepts@1` | `synonym_table@1` | seedy, składnia baz, filtry |
| 8 | s01-openalex-enrich | `synonym_table@1` | `enriched_synonym_table@1` | seedy |
| 9 | s02-build-boolean | `enriched_synonym_table@1`, `search_scope@1` | `boolean_plan@1` | seedy |
| 10 | s03-build-queries | `boolean_plan@1` | `database_queries@1` | seedy |
| 11 | user-query-gate | `database_queries@1`, `query_review@1` (+ OpenAlex count) | `database_queries@1` (refined), `query_edit@1`, `query_audit@1` | seedy |
| 12 | **user-seed-gate** | `database_queries@1` (snapshot) | `seed_intake@1` | — (**tu seedy WCHODZĄ**) |
| 13 | s04-seed-extract | `seed_intake@1` | `pdf_extract_result@1` | artefakty projektowania kwerend |
| 14 | a04-seed-fields | `pdf_extract_result@1` | `seed_terms@1` | artefakty kwerend; inne seedy (izolacja per seed) |
| 15 | s05-coverage-check | `seed_terms@1`, `boolean_plan@1` (+ `synonym_table@1`) | `coverage_report@1`, `coverage_feedback@1` | — |
| 16 | user-search-gate | `database_queries@1`, `coverage_report@1`, `query_audit@1` | `approved_search_strategy@1` | — |

**Route-backi (dane, które wracają — kluczowe dla izolacji):**
- `s05-coverage-check → a03-build-synonyms`: **wyłącznie `coverage_feedback@1`** (concept-level). NIE wraca `seed_terms@1` ani `coverage_report@1`.
- `user-framework-gate → a01 / a02`: `research_questions_input@1` (edycja) / `framed_question@1`.
- `user-query-gate → s02-build-boolean`: **`query_edit@1`** (`{raw_request, ops[]}`).

### 6.3 Kształty kontraktów (pola kluczowe)

```
research_questions_input@1  { task_id, questions:[{id, text}], meta? }
framework_choice@1          { task_id, framework:"pico|pico_qual|spider|spice",
                              rationale, per_question_fit:[{question_id, fits:bool, note}],
                              heterogeneity_flag:bool }
question_decomposition@1    { task_id, question_id, framework,
                              slots:{ <slot>:{ value, query_block:bool } }, notes }   // 1 per pytanie
framed_question@1           { task_id, framework, questions:[ question_decomposition@1 ] }  // agregat
question_analysis@1         { task_id, per_question:[{ question_id, atomic:bool,
                              overlaps_with:[question_id], answerable:bool, scope_issue?,
                              recommendations:[text] }], overall_verdict }
consolidated_concepts@1     { task_id, concepts:[{ concept_id, label, query_block:bool,
                              source_slots:[{question_id, slot}] }], notes }
search_scope@1              { task_id, databases:[id],
                              filters_for_query:{ date_from, date_to, languages:[], doc_types:[] },
                              criteria_for_screening:[text] }
synonym_table@1             { task_id, concepts:[{ concept_id,
                              terms:[{ term, kind:"synonym|spelling|acronym|phrase", mask:bool }] }] }
enriched_synonym_table@1    synonym_table@1 + terms[].provenance:"llm|openalex", openalex_topic_ids?
boolean_plan@1              { task_id, blocks:[{ concept_id, or_terms:[str] }],   // tylko query_block:true
                              exclusions:[str], filters:{...}, databases:[id], and_join:true }
                              // databases + filters skopiowane z search_scope@1, by s03 miał komplet z jednego wejścia
database_query@1            { task_id, database, query_string, char_count, warnings:[str] }
database_queries@1          { task_id, query_mode, queries:[ database_query@1 ] }
query_review@1              { task_id, queries:[...], concept_breakdown, term_provenance,
                              hit_counts:{ openalex_total, per_concept:{concept_id:count} },
                              filters, warnings:[str], diff? }
query_edit@1                { task_id, raw_request, ops:[{ action:"add_term|remove_term|
                              add_exclusion|toggle_query_block", concept_id?, term?, value? }] }
query_audit@1               { task_id, per_query:[{ database, events:[{ state:"systemCreated|
                              userEdited|userAccepted", ts, raw_request?, applied_edit_ref?,
                              snapshot|diff }] }] }
seed_intake@1               { task_id, query_snapshot, scaffold_dir,
                              seeds:[{ original_path, scaffold_path }] }
pdf_extract_result@1        { task_id, source_pdf_ref, filename, extraction_status,
                              page_count, pages:[...], degraded:bool, warnings:[str] }   // reuse
seed_terms@1                { task_id, seeds:[{ seed_id, title, abstract, keywords:[str] }] }
coverage_report@1           { task_id, per_seed:[{ seed_id, covered:bool,
                              uncovered_concepts:[concept_id], matched_terms:[str] }],
                              summary:{ covered, total } }
coverage_feedback@1         { task_id, under_covered_concepts:[{ concept_id, hint }] }  // BEZ literałów seedów
approved_search_strategy@1  { task_id, framework, final_queries:database_queries@1,
                              filters, exclusions, coverage_report, query_audit, prisma_s_log, approved_at }
                             // consolidated_concepts@1 NIE jest tu inline'owany — dostępny osobno przez secondary_exits
envelope@1                  { schema_version, status, produced:[], summary, issues:[], metrics:{} }  // reuse
```

---

## 7. Skille vs instrukcje agentów (rewizja)

**Zasada:** skill zasługuje na istnienie tylko, gdy jest **realnie współdzielony** między wieloma agentami/hostami albo to duża, reużywalna procedura. Instrukcja pojedynczego węzła należy do jego pliku **agenta `.md`** — który i tak jest przenośny między Claude a Codex (Codex-runner czyta te same `.md`). Definicje/kryteria slotów i tak dostarcza deterministyczny `prepare` (rejestr frameworków), więc reszta rozumowania jest cienka i węzłowa.

**Decyzja:** **rezygnujemy ze skilli per-węzeł.** Rozumowanie a01/a02 (framing), a03 (synonimy), a04 (seed-fields) ląduje w ich plikach agentów `.md`. To upraszcza plugin i unika sztucznego „współdzielenia".

- **Skille (1):** `sr-orchestrate-search` — orchestrator (sekwencja, bramki, izolacja, prezentacja gate'ów). Jedyny naprawdę cross-cutting.
- **Agenci z instrukcją w `.md` (5):** `sr-a01-select-framework`, `sr-a02-decompose-questions`, `sr-a05-analyze-questions`, `sr-a03-build-synonyms`, `sr-a04-seed-fields`.
- **Bez skilla i bez agenta (czyste toole):** wszystkie węzły `script`.
- **Usunięte z planu:** `sr-frame-question`, `sr-expand-synonyms`, `sr-map-seed-fields`, `sr-build-database-query`, `sr-validate-coverage`. ⚠️

> Do rewizji, gdyby framing okazał się na tyle rozbudowany, że warto go współdzielić — wtedy wraca jako jeden skill. Na teraz: instrukcja w agencie.

**Serwer MCP `sr-search` — toole:** `search_framework_select_prepare/finalize`, `search_decompose_prepare/tasks_prepare/partial_finalize/aggregate`, `search_framework_gate_prepare/finalize`, `search_scope_gate_prepare/finalize`, `search_synonyms_prepare/finalize`, `search_openalex_enrich`, `search_build_boolean`, `search_query_build_{scopus,wos,gscholar,openalex}`, `search_queries_aggregate`, `search_seed_extract`, `search_seed_fields_prepare/finalize`, `search_coverage_check`, `search_gate_prepare/finalize`, `search_trace`.

---

## 8. Struktura katalogów, build, tracing, sieć

Mirror `inspiration`: `plugin.manifest.json`; `agents/` (sr-a01…, sr-a02…, sr-a03…, sr-a04…, sr-a05…); `commands/search.md` (+ adapters, tylko Claude); `skills/sr-orchestrate-search`; `shared/{contracts,graphs,config,scripts/{core,search,mcp,runners,_vendor}}`; `scripts/build-plugin.py`; `dist/` (generowany). **Build:** `build-plugin.py --host all`. **Tracing:** `event_log` + `query_audit@1` → log PRISMA-S. **Sieć:** `search_openalex_enrich` i `search_openalex_count` (`api.openalex.org`, allowlista); reszta offline. **Sekrety:** OpenAlex bez klucza (`mailto`).

**Scaffold seedów (user-inspectable):** wskazane przez usera PDF-y są przenoszone do `knowledge/seeds/<task_id>/q<i>/` (per kwerenda) — czytelny dla usera układ, na wzór `knowledge/g02/...` z inspiration. Artefakty maszynowe (extract, terms, coverage) pod `.sragents/`. Katalogi seedów należą do strefy izolowanej (restricted).

---

## 8a. Review koncepcji — zidentyfikowane luki (v1.2)

Przegląd całości pod kątem dziur. Klasyfikacja: 🔴 krytyczne (przed budową), 🟡 metodologiczne (kompletność SLR), 🟢 trade-off/mniejsze.

**🔴 G1 — Luka zdolności silnika.** Manifest deklaruje funkcje, których silnik z `inspiration` **nie ma**: egzekwowanie `isolation`, `fanout` (`per_research_question`, `per_seed_document`), `route_back` z `via_contract` + regeneracja downstream, ładowanie `gate_report`, tryb `query_mode`, operacja `estimate`, `edit_boundary`. To różnica między „specyfikacją" a „uruchamialnym". Trzeba oddzielnie rozpisać rozszerzenia `core`.

**🔴 G2 — Semantyka pętli iteracji (coverage → synonimy).** Niedoprecyzowane: przy powrocie z `s05` do `a03` re-run gałęzi kwerend musi **pominąć seed-gate** (seedy zcache'owane) i przejść ponownie przez `user-query-gate`? Brak zdefiniowanego wariantu „seedy już są". Do rozpisania.

**🔴 G2b — (naprawione) `depends_on` ≠ producent input_contract.** `s02` (brakowało `user-scope-gate`) i `a03` (miało `user-scope-gate` zamiast `a06`) — oba poprawione. Warto dodać check w `graph_check`: producent `input_contract` musi być w `depends_on` (lub jawnie „loaded").

**🟡 G3 — Brak wyszukiwania uzupełniającego.** Cochrane/PRISMA wymagają rozważenia snowballingu (cytowania wstecz/wprzód), literatury szarej, hand-searchingu. Graf produkuje tylko kwerendy do baz. OpenAlex/Crossref/S2 tanio dają graf cytowań — brakuje węzła. **Największa luka metodologiczna.** → **odłożone jako TODO, patrz §9.** Rozwiązania G1 i G2 poniżej (§8b, §8c).

**🟡 G4 — Brak PRESS.** Recenzujemy *pytania* (`a05`) i user ogląda kwerendę (query-gate), ale nie ma strukturalnej recenzji *samej strategii* (PRESS — Peer Review of Electronic Search Strategies): kompletność bloków, poprawność operatorów, redundancje.

**🟡 G5 — Niewalidowane tłumaczenie składni.** Scopus/WoS/GScholar mogą dostać zniekształconą kwerendę i nikt tego nie wychwyci (bez wykonania, bez parsera). Tylko OpenAlex dostaje `count`. Ryzyko cichej awarii.

**🟡 G6 — Synonimy EN-only.** Pomija literaturę nieanglojęzyczną (istotne w naukach społecznych). Recall dla non-EN spada.

**🟡 G7 — Wyjście „ready-to-run", nie wykonane.** PRISMA-S „liczba rekordów per baza" nie da się wypełnić w v1 (nie wykonujemy). Musi być jawnie zaznaczone w `approved_search_strategy@1`.

**🟢 G8 — Konsolidacja bez jawnej akceptacji.** Po przeniesieniu `a06` za bramkę, `consolidated_concepts@1` nie jest w żadnym `gate_report` aż do query-gate (późno). Zła konsolidacja = zmarnowana praca downstream. Rozważyć lekkie potwierdzenie.

**🟢 G9 — Brak ścieżki „pomiń walidację seedami".** User bez seedów utyka na seed-gate. Dodać opcję skip (z ostrzeżeniem: strategia niezwalidowana).

**🟢 G10 — Sanityzowany feedback osłabia iterację.** `coverage_feedback@1` bez literałów = „ślepe" rozszerzanie konceptu może nie trafić w brakujący termin. Nieodłączny trade-off izolacji — udokumentować jako ograniczenie.

**🟢 G11 — Taksonomia błędów.** Fail-open (enrich/count), degraded (PDF) są, ale brak spójnej obsługi: brak sieci, rate-limit, 0 wyników, pusty seed PDF, brak baz. Do zdefiniowania.

**Werdykt:** koncepcja jest spójna i mocna (determinizm + osąd LLM + bramki + izolacja + audyt). Rdzeń wyszukiwania (framing → konsolidacja → jedna kwerenda → walidacja) jest SLR-correct. Główne dziury to **G1 (silnik)** i **G3 (snowballing/grey-lit)** — pierwsza blokuje uruchomienie, druga blokuje pełną zgodność z metodyką.

---

## 8b. G1 — Rozszerzenia silnika (co dobudować ponad `inspiration`)

Silnik `inspiration/core` daje: manifest-driven serial run, pętlę reviewer/revision, user-gates (auto/terminal/pause-resume), checkpointing, freeze+handoff, `EngineSpec` (punkty wstrzyknięcia: `scoped_input`, `stub_exit_bundle`, `gate_prepare/finalize`, `context_resolver`, `deterministic_node`), prymitywy `artifacts/handoff/state/gate/revision/graphs/event_log`.

**Kluczowy wniosek:** większość naszych „nowych" funkcji to **flow specyficzny dla grafu** (`shared/scripts/search/search_flow.py`, analogicznie do `g02_flow.py`), reużywający prymitywów core. **Rdzeń zmienia się mało.**

| Zdolność (z manifestu) | Gdzie żyje | Reuse / Nowe | Notatka |
|---|---|---|---|
| `isolation` (twarda) | **core** (`graph_check` + guard w `ctx.upstream`) | Nowe, małe | filtr: restricted-artefakt nie trafia do forbidden-node; + check statyczny |
| `fanout` (per_question / per_seed) | **search-flow** | Reuse wzorca `a07`/scout | `prepare_tasks → partial_finalize → aggregate`; serial w v1 |
| `route_back` + `via_contract` + regeneracja downstream | **search-flow** (+ `revision.AttemptCounter`) | Częściowo nowe | kontrolowany „goto" do targetu, wstrzyknięcie feedbacku, licznik iteracji |
| `gate_report` (ładowanie artefaktów) | **search-flow** (`gate_prepare` hook) | Reuse (`EngineSpec.gate_prepare`) | konwencja: prepare doczytuje wypisane artefakty ze store |
| `query_mode` (unified / strands) | **search-flow** | Nowe, małe | włącz/pomiń `a06` + ewentualny fanout gałęzi kwerend |
| `estimate` (OpenAlex count) | **MCP tool** (`search_openalex_count`) | Nowe (tool) | zero zmian w core |
| `edit_boundary` (revise_questions) | **search-flow** (`context_resolver`/`front_door`) | Reuse+ | re-open wejścia `research_questions_input` + re-run od a01 |
| Reguły `graph_check` | **core** (`graph_check.py`) | Nowe, małe | (a) producent `input_contract` ∈ `depends_on`/loaded; (b) izolacja; (c) targety `route_back` istnieją; (d) `sequence` topologiczny |

**Zmiany w core (małe, ograniczone):** guard izolacji w składaniu `ctx.upstream` + 4 reguły w `graph_check.py`. **Reszta = `search_flow.py`** (jak `g02_flow.py`): definiuje `EngineSpec` dla grafu search, orkiestruje fanout, route_backi i gate_prepare. Wniosek: G1 jest **realne i ograniczone** — nie przepisujemy silnika, dopisujemy jeden flow + dwa drobne rozszerzenia core.

## 8c. G2 — Semantyka pętli iteracji (coverage → synonimy)

**Wyzwalacz:** na `user-search-gate` user wybiera `coverage_gap_handling: iterate_synonyms` (widząc `coverage_report@1`). Pętla jest **user-driven**, nie automatyczna.

**Wstrzyknięcie:** `route_back` do `sr-a03-build-synonyms` z **`coverage_feedback@1`** (concept-level, bez literałów seedów — izolacja utrzymana także w pętli).

**Ścieżka re-run:** `a03 → s01 → s02 → s03 → user-query-gate` (user ponownie widzi/akceptuje ZMIENIONĄ kwerendę).

**Skip przez cache (seedy niezmienione):** `user-seed-gate`, `s04-seed-extract`, `a04-seed-fields` są **pomijane** — `seed_intake@1`/`seed_terms@1` już istnieją w store i nie zależą od synonimów. Mechanizm: węzeł z istniejącym artefaktem wyjściowym, którego wejścia się nie zmieniły, reużywa cache.

**Re-run join:** `s05-coverage-check` **zawsze** przelicza (nowy `boolean_plan@1` + zcache'owane `seed_terms@1`) → nowy `coverage_report@1` → z powrotem `user-search-gate`.

**Terminacja:** user decyduje ile razy iterować; opcjonalny twardy cap (np. 5) chroni przed pętlą bez końca. Po rezygnacji: `accept_gaps` (świadoma akceptacja) lub `abort`.

**Uwaga porządkowa:** po usunięciu recenzenta `retry_matrix` nie ma obecnie konsumenta (był dla auto-revision). Pętla coverage jest user-driven, więc `retry_matrix` zostaje „na zapas" — do usunięcia albo podpięcia, gdy wróci auto-revision. (dopisane do §9)

## 8d. Minimalny zestaw z `inspiration` (bierzemy TYLKO to, co potrzebne)

Nie kopiujemy całego silnika ani wszystkich skilli/tooli — tylko konieczny podzbiór. `✅` bierzemy, `◑` bierzemy okrojone, `✗` nie bierzemy.

**Rdzeń (`shared/scripts/core/`):**

| Moduł | | Po co / czemu nie |
|---|---|---|
| `contracts.py` | ✅ | walidacja kontraktów `@1` |
| `artifacts.py` | ✅ | store `artifact://` + hydracja = flow danych |
| `paths.py` | ✅ | katalogi runtime (`.sragents/`) |
| `graphs.py` | ✅ | loader `search.graph.json` |
| `event_log.py` | ✅ | tracing → log PRISMA-S |
| `gate.py` | ✅ | user-gates + freeze |
| `graph_check.py` | ✅ + nasze reguły | checki statyczne + izolacja |
| `state.py` | ◑ minimalnie | task, decyzje bramek, checkpoint pause/resume |
| `handoff.py` | ◑ lekko | tylko emit exit-bundle (`approved_search_strategy@1`) dla przyszłego grafu screeningu |
| `locators.py` | ◑ | adresowanie agentów po nazwie (jeśli orchestrator użyje) |
| `engine.py` | ◑ własny flow | **NIE** bierzemy generycznego `run()` z pętlą reviewer; piszemy `search_flow.py` na prymitywach |
| `revision.py` | ✗ (ewent. sam `AttemptCounter`) | brak auto-recenzenta; pętle są user-driven |
| `validate_state.py` | ✗ | ciężkie; bramki walidują lokalnie |

**MCP / runners / vendor:**

| | | |
|---|---|---|
| `mcp/server_core.py` | ✅ | plumbing JSON-RPC |
| `mcp/research_server / intake_server / solution_server` | ✗ | piszemy własny `search_server.py` |
| `runners/codex.py` | ✅ | host Codex |
| `runners/stub.py` | ✅ (dev) | testy bez LLM |
| `_vendor/pypdf` | ✅ | `s04-seed-extract` |

**Nie bierzemy w ogóle:** wszystkie skille/agenty/commands `g01/g02/g03`, wszystkie skrypty `g01/g02/g03`, wszystkie kontrakty `inspiration` (poza wzorcem `envelope@1` i `pdf_extract_result@1`), `mocks/`, `tests/` inspiration.

**Nasz komplet (minimalny):**
- **Skille: 1** — `sr-orchestrate-search`.
- **Agenci: 6** — `a01, a02, a05, a06, a03, a04` (każdy = jeden węzeł, instrukcja w `.md`).
- **Toole MCP:** tylko zestaw `search_*` (każdy odpowiada operacji węzła — nic ponadto).
- **Kontrakty:** 21 własnych `@1` + reużyte `envelope@1`, `pdf_extract_result@1`.

Zasada: **każdy skill/tool/moduł musi mieć węzeł, który go wywołuje** — jeśli nie ma konsumenta, nie wchodzi.

---

## 9. Otwarte decyzje + roadmapa

**Rozstrzygnięte w tej iteracji:**
- ✅ **Izolacja seedów:** zbierane późno (`user-seed-gate`), ślepe dla a01/a02/a03 i builderów; route_back przez sanitizowany `coverage_feedback@1`; `sr-a04-seed-fields` z `isolated_context`. (Cena: kolejność serialna, brak gałęzi równoległych.)
- ✅ **Skille:** rezygnacja ze skilli per-węzeł; rozumowanie w agentach `.md`; jedyny skill = orchestrator.
- ✅ **Walidacja pytań:** auto-recenzent zastąpiony węzłem `sr-a05-analyze-questions` (raport + rekomendacje do bramki); powrót z bramki **3-drożny** (`revise_questions`→a01+edycja, `revise_framework`→a01, `revise_decomposition`→a02).
- ✅ **Logika kwerendy:** OR w koncepcie / AND między konceptami ze `query_block: true` / NOT dodawany świadomie przez usera na `user-query-gate` (nie w ciemno). Flaga `query_block` w rejestrze + `framed_question@1`. `search_scope@1` w dwóch częściach (filters_for_query / criteria_for_screening). `build-boolean` deterministyczny; edycje usera strukturalne (`query_edit@1`) → regeneracja.
- ✅ **Human-in-the-loop na kwerendzie:** nowa `user-query-gate` po zbudowaniu kwerendy — raport `query_review@1` + edycje OR/AND/NOT; przed seedami.
- ✅ **Audyt kwerendy:** `query_audit@1` per baza (created→edited→accepted, znaczniki czasu, **surowy request usera** + parsowany `query_edit@1` + diff) → dwupoziomowa walidacja, część PRISMA-S.
- ✅ **Liczba trafień w v1:** OpenAlex `meta.count` (pełna kwerenda + per koncept), oznaczona jako proxy korpusu OpenAlex.
- ✅ **Model SLR-correct (jedna kwerenda):** nowy węzeł `sr-a06-consolidate-concepts` scala koncepty pytań w jeden zestaw przeglądu; gałąź synonimy→boolean→queries produkuje **jedną** kwerendę per baza; seed-gate zbiera garść seedów dla przeglądu; coverage waliduje jedną kwerendę. Tryb `per_question_strands` = opcja dla rozłącznych PICO (`query_mode`).
- ✅ **Scaffold seedów:** `knowledge/seeds/<task_id>/` (unified) lub `q<i>/` (strands); extract/fields fan-out per seed; raport walidacji na `user-search-gate`.

**Otwarte:**
1. ✅ `seed_intake@1` — user wrzuca PDF do projektu i podaje **ścieżki** per kwerenda; system przenosi je do `knowledge/seeds/<task_id>/q<i>/`. (rozstrzygnięte)
2. Czy user może nadpisać domyślne `query_block` (i gdzie: scope- czy framework-gate). ❓
3. `sr-s03-build-queries`: 1 węzeł z 4 op vs 4 węzły. ❓
4. Zawartość `approved_search_strategy@1` vs trace. ❓
5. Fail-open OpenAlex; degraded/OCR seedów. ⚠️
6. Zawartość `question_analysis@1` — jaki dokładnie zestaw checków (atomowość, nakładanie, odpowiadalność, zakres) i format rekomendacji. ❓
7. **Egzekwowanie izolacji w kodzie:** check w `graph_check`, że żaden `forbidden_node` nie ma restricted-artefaktu w upstream. ⚠️
8. „Konstrukcja pytań" — w tym grafie pytania to wejście; `revise_questions` = edycja `research_questions_input` i restart od a01. W pełnym SLR to będzie osobny graf planowania. ❓
9. **Zawartość `query_review@1`** — count z OpenAlex ✅ w v1; do potwierdzenia pozostałe elementy (proweniencja terminów, diff, zakres ostrzeżeń). ❓
10. **`retry_matrix` bez konsumenta** — po usunięciu recenzenta nic go nie używa; usunąć albo podpiąć przy powrocie auto-revision. ⚠️

**TODO / backlog (z review §8a):**
- **G3 (priorytet metodologiczny) — węzeł(y) wyszukiwania uzupełniającego:** snowballing wstecz/wprzód (cytowania z OpenAlex/Crossref/Semantic Scholar), literatura szara, hand-searching; udokumentowane wg PRISMA-S. Tani do dodania (API grafu cytowań już w zasięgu).
- G4 — PRESS: strukturalna recenzja samej strategii wyszukiwania.
- G5 — walidacja składni per baza (parser/lint Scopus/WoS/GScholar).
- G6 — synonimy wielojęzyczne (non-EN recall).
- G7 — jawne oznaczenie „ready-to-run, nie wykonane" w `approved_search_strategy@1`.
- G8 — lekkie potwierdzenie `consolidated_concepts@1` przed budową kwerend.
- G9 — ścieżka „pomiń walidację seedami" (dla braku seedów).
- G10 — udokumentować ograniczenie: sanityzowany feedback = ślepe rozszerzanie.
- G11 — taksonomia błędów (brak sieci / rate-limit / 0 wyników / pusty PDF / brak baz).

**v1:** graf `search` (17 węzłów, w tym `sr-x0-external-feedback-intake` — zewnętrzny route-back poza zasięgiem zwykłego przebiegu): framing → konsolidacja → jedna kwerenda → walidacja statyczna seedami; wyjście = kwerendy + PRISMA-S. Bazy: Scopus, WoS, GScholar, OpenAlex.
**v2:** G3–G11 wg priorytetu; walidacja dynamiczna (OpenAlex recall), wykonywanie kwerend w bazach otwartych, deskryptory z API (MeSH/ERIC), OCR seedów, pola seedów z metadanych/DOI.
