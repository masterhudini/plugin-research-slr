"""Framework registry access for the framing sub-stage.

The framework catalog (``shared/config/frameworks.json``) is DATA, not code: each framework lists
its slots with a ``query_block`` flag (does the slot enter the AND-joined query, or is it only for
screening?) and a fill ``criteria`` string. ``search_framework_select_prepare`` injects all
frameworks so the agent can choose one; ``search_decompose_prepare`` injects the slots/criteria of
the CHOSEN framework. This module only reads and shapes that data — the framing judgment stays in
the agent ``.md`` files. Pure stdlib.
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "frameworks.json"

VALID_FRAMEWORKS = ("pico", "pico_qual", "spider", "spice")


def load_frameworks(path: str | Path | None = None) -> dict:
    """Load the framework registry as ``{framework: {slots, best_for, ...}}``."""
    return json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))


def framework_names(path: str | Path | None = None) -> list[str]:
    return sorted(load_frameworks(path).keys())


def framework(name: str, path: str | Path | None = None) -> dict:
    """Return one framework definition. Raises ``KeyError`` if unknown."""
    frameworks = load_frameworks(path)
    if name not in frameworks:
        raise KeyError(f"unknown framework {name!r}; known: {sorted(frameworks)}")
    return frameworks[name]


def framework_slots(name: str, path: str | Path | None = None) -> dict:
    """The slot map ``{slot: {query_block, criteria}}`` of a chosen framework."""
    return framework(name, path).get("slots", {})


def query_block_slots(name: str, path: str | Path | None = None) -> list[str]:
    """Slots flagged ``query_block: true`` (the ones that become AND-joined query blocks)."""
    return [slot for slot, spec in framework_slots(name, path).items()
            if spec.get("query_block") is True]


# ---- framing seams (context assembly + aggregation) ----------------------

def select_context(rq_input: dict, *, path: str | Path | None = None) -> dict:
    """Context for sr-a01: the questions + the full framework catalog to choose from."""
    return {"task_id": rq_input.get("task_id"), "questions": rq_input.get("questions", []),
            "frameworks": load_frameworks(path)}


def decompose_context(framework_choice: dict, rq_input: dict,
                      *, path: str | Path | None = None) -> dict:
    """Context for the non-fanout decompose prepare: chosen framework's slots + all questions."""
    name = framework_choice.get("framework")
    return {"task_id": rq_input.get("task_id"), "framework": name,
            "slots": framework_slots(name, path), "questions": rq_input.get("questions", [])}


def decompose_tasks(framework_choice: dict, rq_input: dict,
                    *, path: str | Path | None = None) -> dict:
    """Fanout: one isolated task per research question (its text + chosen framework + slots)."""
    name = framework_choice.get("framework")
    slots = framework_slots(name, path)
    tid = rq_input.get("task_id")
    tasks = []
    for q in rq_input.get("questions", []):
        tasks.append({
            "question_id": q.get("id"),
            "context": {"task_id": tid, "question": q, "framework": name, "slots": slots},
        })
    return {"tasks": tasks}


def aggregate_decompositions(decompositions: list[dict], *, framework: str,
                             task_id: str | None = None) -> dict:
    """Aggregate per-question ``question_decomposition@1`` payloads into ``framed_question@1``."""
    tid = task_id or (decompositions[0].get("task_id") if decompositions else None)
    fw = framework or (decompositions[0].get("framework") if decompositions else None)
    return {"task_id": tid, "framework": fw, "questions": list(decompositions)}


def framework_gate_report(framework_choice: dict, framed_question: dict,
                          question_analysis: dict) -> dict:
    """Assemble the three-part framework-gate report."""
    return {
        "framework_choice": framework_choice,
        "framed_question": framed_question,
        "question_analysis": question_analysis,
    }
