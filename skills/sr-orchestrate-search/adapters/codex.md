## Host Adapter: Codex

Drive the run programmatically through `search_flow` — the flow enforces sequencing, isolation
filtering, route_back and the seed cache for you. Node runner = `codex exec` workers
(`shared/scripts/runners/codex.py`), reading the same `agents/<name>.md` instructions.

Start (from the plugin root, plain `python3`, no venv):

```python
import sys; sys.path.insert(0, "shared/scripts")
from search import search_flow
from runners.codex import make_codex_runner

ref = search_flow.front_door("<path-to-research_questions_input.json>")["ref"]
result = search_flow.run(ref, node_runner=make_codex_runner(), pause_on_gate=True)
```

The loop on `result`:

- `{"status": "awaiting_user", "node", "report", "resume_token"}` — a gate. Present the report per
  the Gates section, collect the decision, then resume:
  `search_flow.run(resume_token=token, node_runner=make_codex_runner(), pause_on_gate=True, decisions={"<node>": {...}})`.
  The checkpoint under `.sragents/drafts/` survives process restarts — reuse the same token across
  turns.
- For **user-seed-gate**, before resuming call the `search_seed_scaffold` MCP tool (or
  `search.nodes` handler) with the user's PDF paths and pass the returned mapping as the
  gate decision (`{"moved": [...]}`).
- `{"status": "completed", "output_ref", "handoff"}` — done; report per the Completion section.
- `{"status": "aborted"}` — the user aborted at a gate; say so and stop.

`codex exec` runs with the ChatGPT login cache (no API key), sandbox `read-only`, model bound per
node from the graph's `model_bindings.codex`.
