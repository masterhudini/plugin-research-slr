## Host Adapter: Codex

Codex loads the `sr-orchestrate-search` skill directly (this command is not shipped to Codex).
Start the graph by pointing the orchestrator at your `research_questions_input` reference; it
drives the graph node-by-node, pausing at each user-gate and enforcing seed isolation.

> F0 skeleton — the concrete run loop is authored in F6.
