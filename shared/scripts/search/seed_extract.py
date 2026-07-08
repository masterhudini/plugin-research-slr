"""Seed intake mechanics: deterministic scaffold MOVE + per-seed PDF text extraction.

``scaffold`` moves user-provided PDFs into the user-inspectable, ISOLATED zone
``knowledge/seeds/<task_id>/`` (restricted). ``extract`` parses one scaffolded PDF into a
``pdf_extract_result@1`` payload using the vendored ``pypdf`` (wired in F7). When pypdf is absent
(or a scan has no text layer) it FAILS DEGRADED — status ``dependency_missing`` / ``degraded`` with
warnings, never a crash. A ``text_override`` lets tests exercise the shape without a real PDF.
Pure stdlib (+ vendored pypdf at runtime, F7).
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from core import paths

_VENDOR = Path(__file__).resolve().parents[1] / "_vendor"


def _load_pypdf():
    """Import the vendored pypdf, or return ``None`` if it is not vendored yet (F7)."""
    if str(_VENDOR) not in sys.path:
        sys.path.insert(0, str(_VENDOR))
    try:
        import pypdf  # noqa: WPS433
        return pypdf
    except Exception:  # noqa: BLE001 — absence is a degraded state, not an error
        return None


def scaffold(seed_paths: list[str], *, task_id: str) -> dict:
    """MOVE each seed PDF into ``knowledge/seeds/<task_id>/`` and return the mapping."""
    dest_dir = paths.knowledge_seeds_dir(task_id)
    moved = []
    for original in seed_paths:
        src = Path(original)
        target = dest_dir / src.name
        if src.resolve() != target.resolve():
            shutil.move(str(src), str(target))
        moved.append({"original": str(original), "scaffold": str(target)})
    return {"scaffold_dir": str(dest_dir), "moved": moved}


def extract(seed: dict, *, task_id: str, text_override: str | None = None) -> dict:
    """Extract one scaffolded seed PDF into a ``pdf_extract_result@1`` payload (fail-degraded)."""
    scaffold_path = seed.get("scaffold_path") or seed.get("scaffold")
    filename = Path(scaffold_path).name if scaffold_path else "unknown.pdf"
    source_ref = seed.get("source_pdf_ref") or (scaffold_path or "")

    if text_override is not None:
        return _result(task_id, source_ref, filename, "ok",
                       [_page(1, text_override)], degraded=False, warnings=[], engine="override")

    pypdf = _load_pypdf()
    if pypdf is None:
        return _result(task_id, source_ref, filename, "dependency_missing", [], degraded=True,
                       warnings=["pypdf not vendored yet (F7); extraction skipped"], engine="none")
    try:
        reader = pypdf.PdfReader(scaffold_path)
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            pages.append(_page(i, text))
        any_text = any(p["char_count"] > 0 for p in pages)
        status = "ok" if any_text else "degraded"
        warnings = [] if any_text else ["no extractable text (likely a scan; OCR is v2)"]
        return _result(task_id, source_ref, filename, status, pages, degraded=not any_text,
                       warnings=warnings, engine="pypdf")
    except Exception as exc:  # noqa: BLE001 — degrade, never crash the run
        return _result(task_id, source_ref, filename, "failed", [], degraded=True,
                       warnings=[f"extraction error: {type(exc).__name__}"], engine="pypdf")


def _page(number: int, text: str) -> dict:
    text = text or ""
    return {"page_number": number, "text": text, "char_count": len(text),
            "needs_ocr": len(text) == 0, "warning": None}


def _result(task_id, source_ref, filename, status, pages, *, degraded, warnings, engine) -> dict:
    return {
        "task_id": task_id,
        "source_pdf_ref": source_ref,
        "filename": filename,
        "extraction_engine": engine,
        "extraction_status": status,
        "page_count": len(pages),
        "pages": pages,
        "degraded": degraded,
        "warnings": warnings,
    }
