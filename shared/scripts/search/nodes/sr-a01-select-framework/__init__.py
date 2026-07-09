"""sr-a01: inject the questions + full framework catalog for the agent. finalize is generic."""
from __future__ import annotations

from search.common import framing, io


def prepare(args):
    return {"context": framing.select_context(io.hydrate(args["input_ref"]))}
