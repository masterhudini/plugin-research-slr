"""sr-a05: context for question analysis. finalize is generic (question_analysis@1)."""
from __future__ import annotations

from search.common import io


def prepare(args):
    return {"context": {"framed_question": io.hydrate(args["framed_question_ref"])}}
