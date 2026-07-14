"""Default no-op NodeRunner — wiring/trace harness, no LLM.

Returns an empty result and records the context it was handed (proving the flow threads the scoped
input + upstream refs to every node). It produces NO artifact, so it only exercises wiring up to the
first agent finalize; a full-graph run needs an artifact-producing runner (see the mock runner in
the tests, or the codex runner for the real Codex worker path).
"""
from __future__ import annotations


def empty_result(node_name: str) -> dict:
    return {"status": "ok", "artifact": None, "produced": [],
            "summary": f"{node_name}: stub no-op", "issues": []}


def stub_node_runner(node: dict, ctx: dict, log) -> dict:
    name = node["name"]
    log.append(name, "run", detail={
        "kind": node.get("kind"),
        "received_task_id": (ctx.get("input") or {}).get("task_id"),
        "upstream": sorted((ctx.get("upstream") or {})),
        "stub": True,
    })
    return empty_result(name)
