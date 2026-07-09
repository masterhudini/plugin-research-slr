"""sr-a04: isolated per-seed text context. finalize is generic (seed_terms@1)."""
from __future__ import annotations

from search.common import io


def prepare(args):
    extract_payload = io.hydrate(args["pdf_extract_ref"])
    text = " ".join(p.get("text", "") for p in extract_payload.get("pages", []))
    return {"context": {"filename": extract_payload.get("filename"), "text": text}}
