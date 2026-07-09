"""sr-a06: context for concept consolidation. finalize is generic (consolidated_concepts@1)."""
from __future__ import annotations

from search.common import io


def prepare(args):
    return {"context": {"framed_question": io.hydrate(args["framed_question_ref"])}}
