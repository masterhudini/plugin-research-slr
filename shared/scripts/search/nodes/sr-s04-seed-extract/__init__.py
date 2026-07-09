"""sr-s04: per-seed PDF text extraction (vendored pypdf, fail-degraded).

Fanout per seed. When pypdf is absent (F7) or a scan has no text layer it degrades (status
``dependency_missing`` / ``degraded``) instead of crashing. ``text_overrides`` (by filename) lets
tests exercise the shape without a real PDF.
"""
from __future__ import annotations

import sys
from pathlib import Path

from core import artifacts, contracts

_VENDOR = Path(__file__).resolve().parents[3] / "_vendor"


def _load_pypdf():
    if str(_VENDOR) not in sys.path:
        sys.path.insert(0, str(_VENDOR))
    try:
        import pypdf  # noqa: WPS433
        return pypdf
    except Exception:  # noqa: BLE001 — absence is a degraded state, not an error
        return None


def _page(number, text):
    text = text or ""
    return {"page_number": number, "text": text, "char_count": len(text),
            "needs_ocr": len(text) == 0, "warning": None}


def _result(task_id, source_ref, filename, status, pages, *, degraded, warnings, engine):
    return {"task_id": task_id, "source_pdf_ref": source_ref, "filename": filename,
            "extraction_engine": engine, "extraction_status": status,
            "page_count": len(pages), "pages": pages, "degraded": degraded, "warnings": warnings}


def extract(seed, *, task_id, text_override=None):
    """Extract one scaffolded seed PDF into a ``pdf_extract_result@1`` payload (fail-degraded)."""
    scaffold_path = seed.get("scaffold_path") or seed.get("scaffold")
    filename = Path(scaffold_path).name if scaffold_path else "unknown.pdf"
    source_ref = seed.get("source_pdf_ref") or (scaffold_path or "")

    if text_override is not None:
        return _result(task_id, source_ref, filename, "ok", [_page(1, text_override)],
                       degraded=False, warnings=[], engine="override")

    pypdf = _load_pypdf()
    if pypdf is None:
        return _result(task_id, source_ref, filename, "dependency_missing", [], degraded=True,
                       warnings=["pypdf not vendored yet (F7); extraction skipped"], engine="none")
    try:
        reader = pypdf.PdfReader(scaffold_path)
        pages = [_page(i, (page.extract_text() or ""))
                 for i, page in enumerate(reader.pages, start=1)]
        any_text = any(p["char_count"] > 0 for p in pages)
        status = "ok" if any_text else "degraded"
        warnings = [] if any_text else ["no extractable text (likely a scan; OCR is v2)"]
        return _result(task_id, source_ref, filename, status, pages, degraded=not any_text,
                       warnings=warnings, engine="pypdf")
    except Exception as exc:  # noqa: BLE001 — degrade, never crash the run
        return _result(task_id, source_ref, filename, "failed", [], degraded=True,
                       warnings=[f"extraction error: {type(exc).__name__}"], engine="pypdf")


def run(args):
    from search.common import io
    intake = io.hydrate(args["seed_intake_ref"])
    task_id = intake.get("task_id")
    overrides = args.get("text_overrides", {})
    seeds = intake.get("seeds", [])
    if args.get("seed_index") is not None:
        seeds = [seeds[args["seed_index"]]]
    produced = []
    for i, seed in enumerate(seeds):
        filename = Path(seed.get("scaffold_path", "")).name
        payload = extract(seed, task_id=task_id, text_override=overrides.get(filename))
        res = contracts.validate(payload, "pdf_extract_result@1")
        if not res["ok"]:
            raise ValueError("pdf_extract_result@1 invalid: " + "; ".join(res["errors"]))
        ref = artifacts.store(f"produced/pdf_extract_result.{i}.json", payload)
        produced.append({"ref": ref, "schema_version": "pdf_extract_result@1",
                         "status": payload["extraction_status"]})
    return {"produced": produced}
