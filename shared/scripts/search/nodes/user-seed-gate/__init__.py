"""user-seed-gate: the seed isolation boundary — seeds enter the system here.

``prepare`` shows the built query and asks for seeds; ``scaffold`` deterministically MOVEs the
user's PDFs into the isolated, user-inspectable ``knowledge/seeds/<task_id>/``; ``finalize`` stores
``seed_intake@1``. trace is generic.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from core import paths
from search.common import io, reports


def prepare(args):
    dq = io.hydrate(args["database_queries_ref"])
    prompt = ("Provide paths to a handful (3-5) of known-relevant PDFs spanning the review's "
              "sub-topics; they will be moved into knowledge/seeds/<task_id>/ and kept isolated.")
    return {
        "query_snapshot": dq,
        "prompt": prompt,
        "report_markdown": reports.seed_gate(dq, prompt),
    }


def scaffold(args):
    """MOVE each seed PDF into ``knowledge/seeds/<task_id>/`` and return the mapping."""
    dest_dir = paths.knowledge_seeds_dir(args["task_id"])
    moved = []
    for original in args["paths"]:
        src = Path(original)
        target = dest_dir / src.name
        if src.resolve() != target.resolve():
            shutil.move(str(src), str(target))
        moved.append({"original": str(original), "scaffold": str(target)})
    return {"scaffold_dir": str(dest_dir), "moved": moved}


def finalize(args):
    mapping = args.get("mapping", {})
    seeds = [{"original_path": m.get("original"), "scaffold_path": m.get("scaffold")}
             for m in mapping.get("moved", args.get("moved", []))]
    payload = {
        "task_id": args.get("task_id"),
        "query_snapshot": args.get("query_snapshot"),
        "scaffold_dir": mapping.get("scaffold_dir", args.get("scaffold_dir", "")),
        "seeds": seeds,
    }
    return io.produce("seed_intake", payload, "seed_intake@1")
