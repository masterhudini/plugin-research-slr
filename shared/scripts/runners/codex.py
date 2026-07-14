"""Codex-as-worker NodeRunner — run one agent node via ``codex exec`` (subscription, no API key).

Treats Codex as an isolated worker: builds a prompt from the node's agent ``.md`` + its scoped
input (+ upstream refs), runs ``codex exec`` non-interactively, and reads the agent's FINAL message
(constrained to a small worker-output schema: ``{status, artifact, summary, issues}``) via
``--output-last-message``. The flow then finalizes ``result["artifact"]`` through the node's MCP
finalize tool — the worker itself writes no files.

Local/dev only: relies on the Codex ChatGPT login (cached tokens — treat as a password). Pure
stdlib. Model comes from the graph ``model_bindings`` (codex) for the node's complexity_class.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import pathlib as _pl

sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))  # -> shared/scripts

from core import graphs, paths  # noqa: E402

ROOT = _pl.Path(__file__).resolve().parents[3]
AGENTS_DIR = ROOT / "agents"
DEFAULT_GRAPH_ID = "search"


def _codex_model(node: dict, graph_id: str) -> str | None:
    try:
        bindings = graphs.load(graph_id).get("model_bindings", {})
    except FileNotFoundError:
        return None
    host_value = bindings.get(node.get("complexity_class"), {}).get("codex")
    if isinstance(host_value, str):
        return host_value
    if isinstance(host_value, dict) and isinstance(host_value.get("model"), str):
        return host_value["model"]
    return None


def _agent_prompt(node_name: str) -> str:
    path = AGENTS_DIR / f"{node_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"no agent prompt for node {node_name!r}: {path}")
    return path.read_text(encoding="utf-8")


def _json_block(label: str, value) -> str:
    if not value:
        return ""
    return f"\n{label}:\n```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```\n"


def _worker_output_schema() -> dict:
    return {
        "title": "Codex worker output",
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "artifact", "summary"],
        "properties": {
            "status": {"type": "string", "enum": ["ok", "needs_input", "degraded", "error"]},
            "artifact": {"type": "object"},
            "summary": {"type": "string"},
            "issues": {"type": "array", "items": {"type": "object"}},
        },
    }


def _build_prompt(node_name: str, ctx: dict, output_contract: str | None) -> str:
    agent_text = _agent_prompt(node_name)
    scoped = ctx.get("input") or {}
    upstream = ctx.get("upstream") or {}
    return (
        f"{agent_text}\n\n"
        "----- RUN CONTEXT -----\n"
        "You are an ISOLATED producer worker for the node above. Perform its task for the INPUT "
        "below. Do not ask the user anything.\n\n"
        "Your FINAL message must be ONLY a JSON object {status, artifact, summary, issues} where "
        f"`artifact` is exactly one {output_contract or 'output'} object. Do not wrap it in Markdown.\n"
        f"{_json_block('UPSTREAM ARTIFACT REFS (hydrate only what you need)', upstream)}"
        f"{_json_block('INPUT (scoped node input)', scoped)}"
    )


def _fail(name: str, message: str) -> dict:
    return {"status": "error", "artifact": None, "summary": f"{name}: codex worker failed",
            "issues": [{"severity": "blocker", "type": "codex_worker", "message": message}]}


def codex_node_runner(node: dict, ctx: dict, log, *, graph_id: str = DEFAULT_GRAPH_ID,
                      codex_bin: str = "codex", timeout: int = 600, sandbox: str = "read-only",
                      process_runner=subprocess.run) -> dict:
    """Run one agent node as an isolated Codex worker; return ``{status, artifact, summary, issues}``."""
    name = node["name"]
    prompt = _build_prompt(name, ctx, node.get("output_contract"))
    log.append(name, "codex_exec", detail={"sandbox": sandbox, "upstream": sorted(ctx.get("upstream") or {})})
    with tempfile.TemporaryDirectory() as tmp:
        last = _pl.Path(tmp) / "last.txt"
        schema_path = _pl.Path(tmp) / "worker.schema.json"
        schema_path.write_text(json.dumps(_worker_output_schema(), indent=2), encoding="utf-8")
        cmd = [codex_bin, "exec", "--skip-git-repo-check", "--ephemeral",
               "-s", sandbox, "--cd", str(ROOT)]
        model = _codex_model(node, graph_id)
        if model:
            cmd += ["-m", model]
        cmd += ["--output-schema", str(schema_path), "--output-last-message", str(last), "-"]
        t0 = time.perf_counter()
        environment = os.environ.copy()
        if isinstance(ctx.get("run_id"), str):
            environment["SRAGENTS_RUN_ID"] = ctx["run_id"]
        environment["SRAGENTS_NODE_ID"] = name
        environment["SRAGENTS_HOME"] = str(paths.home().resolve())
        try:
            proc = process_runner(cmd, input=prompt, capture_output=True, text=True,
                                  timeout=timeout, env=environment)
        except subprocess.TimeoutExpired:
            log.span(name, name, kind="agent", status="failed",
                     duration_ms=(time.perf_counter() - t0) * 1000.0, detail={"reason": "timeout"})
            return _fail(name, f"codex exec timed out after {timeout}s")
        log.span(name, name, kind="agent", status=("ok" if proc.returncode == 0 else "failed"),
                 duration_ms=(time.perf_counter() - t0) * 1000.0)
        if proc.returncode != 0:
            return _fail(name, f"codex exec rc={proc.returncode}; stderr: {(proc.stderr or '')[-400:]}")
        if not last.exists() or not last.read_text(encoding="utf-8").strip():
            return _fail(name, f"no final message (rc={proc.returncode})")
        raw = last.read_text(encoding="utf-8").strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        return _fail(name, f"final message JSON invalid: {exc}")


def make_codex_runner(graph_id: str = DEFAULT_GRAPH_ID, **options):
    """Bind a Codex NodeRunner to one graph (for the model_bindings lookup)."""
    def runner(node: dict, ctx: dict, log) -> dict:
        return codex_node_runner(node, ctx, log, graph_id=graph_id, **options)
    return runner
