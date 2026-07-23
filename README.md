# slr-search-agents

Agent-stack plugin for **Claude Code** and **Codex** that automates the **search** stage of a
systematic literature review (SLR): from approved research questions to reproducible
per-database queries plus a PRISMA-S trace. It never executes the search — OpenAlex is used only
to enrich synonyms and estimate hit counts.

## Layout

```
plugin.manifest.json     # source of truth for metadata, components, host packaging
agents/                  # flat: one .md per agent, auto-discovered (e.g. sr-a01-select-framework.md)
skills/sr-orchestrate-search/  # neutral skill plus adapters/claude* and adapters/codex.md
commands/search.md       # slash-command entry point (/search)
shared/
  contracts/             # versioned JSON-Schema handoff artifacts (envelope@1, type@major)
  graphs/search.graph.json  # SINGLE SOURCE OF TRUTH for the graph (nodes, contracts, isolation, route_back)
  config/frameworks.json # PICO / PICo / SPIDER / SPICE definitions
  scripts/
    core/                # reusable, stdlib-only runtime engine
    search/nodes/<node>/ # per-node mechanics (one dir per graph node, role-named functions)
    search/common/       # cross-node helpers (OpenAlex client, PRISMA/audit trace, quoting)
    mcp/search_server.py # thin stdlib MCP server, dispatch built from the graph
    runners/             # codex/stub execution adapters
scripts/build-plugin.py  # composes dist/claude and dist/codex installable bundles
scripts/install_plugin.py # shared cross-platform installer implementation
scripts/graph-check.py   # validates graph.json against the source tree and both dist bundles
install.sh / install.ps1 # POSIX and native Windows installer entry points
mocks/search/            # hand-authored boundary contexts for testing the graph (dev-only)
tests/                   # pytest (dev-only, not shipped)
scripts/dev-setup.sh     # creates .venv for tests
spec-implementacja-wyszukiwanie.md   # what to build, by phase (F0-F9), with Definition of Done
projekt-techniczny-wyszukiwanie.md   # why/how: contract shapes, data flow, node descriptions
procedura-slr.md         # SLR methodology background
```

> Component dirs (`agents/`, `commands/`, `skills/`) hold **only** source components. The graph is
> organised in `shared/graphs/search.graph.json` and `shared/scripts/search/`; node mechanics live
> under `shared/scripts/search/nodes/<node-name>/` where the directory name matches the node name
> in the graph. To understand node `X`: `agents/X.md` (judgment, if any) + `nodes/X/` (mechanics) +
> the relevant contract in `shared/contracts/`.

## Packaging model

The repo is the **source of truth**, not the production plugin folder. `scripts/build-plugin.py`
generates host-specific bundles:

```
dist/claude/
  .claude-plugin/marketplace.json
  plugins/slr-search-agents/
    .claude-plugin/plugin.json
    .mcp.json
    skills/ agents/ commands/ shared/

dist/codex/
  .agents/plugins/marketplace.json
  plugins/slr-search-agents/
    .codex-plugin/plugin.json
    .mcp.json
    skills/ agents/ shared/
```

`dist/` is git-ignored and can be regenerated at any time:

```bash
python scripts/build-plugin.py --host all
```

This avoids maintaining duplicate manifests by hand and keeps Claude/Codex host-specific files out
of the repo root. Root-level `.mcp.json` is intentionally not used as a source file because Claude
treats it as project MCP config when this repo is the current working directory.

After changing source files, rebuild and re-validate both bundles:

```bash
python scripts/build-plugin.py --host all
python scripts/graph-check.py
```

## Runtime is dependency-free by design

Everything under `shared/scripts/**` is **pure stdlib** — zero third-party dependencies, zero
venv, at runtime. The only exception is vendored code under `shared/scripts/_vendor/` (today just
`pypdf`, used by seed PDF extraction), copied in and added to `sys.path` rather than installed.
Mechanical steps run as deterministic MCP tools; judgment steps run as LLM agents with an
instruction file in `agents/`. The only orchestrating skill is `sr-orchestrate-search`.

Machine artifacts live under `.sragents/` in the current project (override with
`SRAGENTS_HOME`), git-ignored. User-inspectable copies of seed PDFs live under
`knowledge/seeds/<task_id>/`. Every node run is traced via the event log and
`query_audit@1`, which together produce the PRISMA-S log.

**Seed isolation is load-bearing, not incidental.** `seed_intake@1`, `pdf_extract_result@1`,
`seed_terms@1` and `coverage_report@1` never reach nodes listed in the graph's
`isolation.forbidden_nodes` — seed papers must never bias query design. The coverage route-back to
synonym building carries only sanitized, concept-level `coverage_feedback@1`, never seed literals.

## Host-specific skill rendering

The skill is authored once and rendered per host at build time. `SKILL.md` holds shared workflow
instructions; `adapters/claude.md` and `adapters/codex.md` hold host-specific notes.
`scripts/build-plugin.py` injects the matching adapter into the generated `dist/*` bundle and does
not ship the other host's adapter.

## Install (Claude Code)

The installer builds `dist/claude` and registers that generated marketplace via the official
`claude` CLI — no hand-editing of Claude's registries.

```bash
bash install.sh --claude --dry-run   # preview the CLI commands
bash install.sh --claude             # claude plugin marketplace add + install
```

Native Windows PowerShell:

```powershell
.\install.ps1 --claude --dry-run
.\install.ps1 --claude
```

`--dry-run` builds and validates both host bundles in a temporary directory. It does not modify
`dist/`, plugin registries or an existing installation.

Then, in Claude Code:

```
/reload-plugins
/plugin                              # shows slr-search-agents (marketplace: slr-search)
```

Verify the component inventory:

```bash
claude plugin details slr-search-agents
```

After editing source files, rebuild/reinstall with `bash install.sh --claude` and then
`/reload-plugins`.

### Codex (experimental)

```bash
bash install.sh --codex              # builds dist/codex and installs under Local Plugins
```

On Windows use `.\install.ps1 --codex`. Replacement of an existing Codex plugin is staged, and the
previous directory is retained as a timestamped backup after a successful installation.

Then start a new Codex thread. The plugin appears as `slr-search-agents` in the default `Local
Plugins` marketplace. Codex receives the same agents, skills, runtime and MCP tools as Claude; the
Codex runner reads the same agent `.md` definitions and invokes each node through an isolated
`codex exec` — only the host execution adapter differs.

## Run

In Claude Code:

```text
/search Does intervention X improve outcome Y in population Z compared to standard care?
```

or with a path / `artifact://` ref to an already-structured `research_questions_input@1` bundle.

In Codex, start a new thread after install and ask in natural language:

```text
Run the SLR search graph for these research questions: ...
```

The `sr-orchestrate-search` skill drives the full graph: pick one review framework → decompose
questions → analyze questions → *framework gate* → consolidate concepts → *scope gate* → build
synonyms → OpenAlex enrich → boolean plan → per-database queries (Scopus / Web of Science / Google
Scholar / OpenAlex) → *query gate* → *seed gate* (seed isolation boundary) → seed extract/fields →
coverage check → *search gate*. The deliverable is `approved_search_strategy@1` (the queries) plus
a PRISMA-S trace — the search itself is never executed. User gates are presented by the host and
require explicit approval.

## Develop & test

```bash
bash scripts/dev-setup.sh     # one-time: .venv with pytest
.venv/bin/python -m pytest
```

Windows:

```powershell
.\scripts\dev-setup.ps1
.\.venv\Scripts\python.exe -m pytest
```

`scripts/dev-setup.sh` creates a `.venv` for running tests only — it is never used by the plugin
runtime and never shipped. See `requirements-dev.txt` for the (dev-only) pytest dependency.

## Further reading

Read in this order when working on the plugin itself:

1. `spec-implementacja-wyszukiwanie.md` — what to build, phased (F0-F9), with Definition of Done.
2. `shared/graphs/search.graph.json` — source of truth for the graph (16 nodes, contracts,
   operations, isolation, route_back).
3. `projekt-techniczny-wyszukiwanie.md` — why/how: contract shapes (§6.3), data flow (§6.2), node
   descriptions (§4), engine extensions (§8b), the iteration loop (§8c), the minimal subset taken
   from `inspiration/` (§8d).

`procedura-slr.md` is SLR methodology background, rarely needed for code changes. `inspiration/`
is a working reference plugin — read only the files pointed to per phase in `CLAUDE.md`, never
copy it wholesale.
