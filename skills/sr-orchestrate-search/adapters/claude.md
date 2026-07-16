## Host Adapter: Claude Code

**MCP tools** are exposed as `mcp__sr-search__<tool>` (e.g. `mcp__sr-search__search_front_door`).
Call them exactly as named in the Sequence table.

**Node runner = the Task tool.** For each agent node:

1. Call the node's prepare tool; it returns the scoped context (`context`, or `tasks[*].context`
   for fan-outs).
2. Spawn the plugin agent named after the node (its instructions live in `agents/<node>.md`).
   Give it ONLY the scoped context from prepare — never extra artifacts, never seed material for
   forbidden nodes, never the conversation history. Fan-out tasks may run as parallel Task calls.
3. The agent's final message is `{status, artifact, summary, issues}`. On `status: "error"` or a
   missing `artifact`, retry once with the same context; then stop and report. Otherwise pass
   `artifact` to the node's finalize tool and keep the returned `ref`.

**Gates** happen in this conversation, in two strictly ordered steps:

1. **Write the report into the conversation** as normal message text (markdown tables/code blocks)
   — the full content listed for that gate in the Gates section. This step is not optional and
   cannot be merged into step 2: option labels and descriptions of a structured question are far
   too small to carry decompositions, query strings or coverage tables, and the user must be able
   to read the report before any prompt appears.
2. Only then ask for the ONE decision (a structured question with the allowed options is fine
   here; free-text for query edits), and call the gate's finalize tool.

There is no checkpoint on this host — the conversation is the state, so keep a small running
table of `{artifact name → ref}` as you go and re-state it after each gate.

**Seed PDFs**: ask the user for absolute paths, then call `search_seed_scaffold` — do not read,
copy or open the PDFs yourself; extraction is `search_seed_extract`'s job.
