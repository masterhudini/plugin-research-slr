## Host Adapter: Codex

Node runner = `codex exec` via `shared/scripts/runners/codex.py`, reading the same
`agents/<name>.md` instructions. Gates pause the thread and resume after the user decides.

> F0 skeleton — the concrete run loop (prepare → run agent → finalize → resume; gate
> presentation; route_back handling) is authored in F6. Do not add loop behaviour here yet.
