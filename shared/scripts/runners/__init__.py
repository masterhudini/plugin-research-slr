"""Host-specific NodeRunner implementations for the search graph.

A NodeRunner has the signature ``(node, ctx, log) -> result`` where ``ctx`` carries
``{"input": <scoped node input>, "upstream": {producer: artifact_ref, ...}}`` and the result is an
envelope-shaped dict whose produced ARTIFACT payload the flow reads (``result["artifact"]`` or
``result["produced"][0]["payload"]``) and then finalizes via the node's MCP finalize tool. The flow
stays host-agnostic; the runner is the per-host execution strategy (stub for wiring/tests, codex
for the Codex worker path; the Claude host uses the Task tool inside the orchestrator).
"""
