"""F7: vendored pypdf drives sr-s04-seed-extract on real PDFs (ok / degraded / failed)."""
from __future__ import annotations

import importlib


def _minimal_text_pdf(text: str) -> bytes:
    """A hand-written single-page PDF with a real text layer (no writer dependency)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objs) + 1).encode() + b"\n0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (b"trailer\n<< /Size " + str(len(objs) + 1).encode() + b" /Root 1 0 R >>\n"
            b"startxref\n" + str(xref).encode() + b"\n%%EOF\n")
    return bytes(out)


def _node():
    return importlib.import_module("search.nodes.sr-s04-seed-extract")


def test_vendored_pypdf_is_present():
    assert _node()._load_pypdf() is not None, "pypdf must be vendored under shared/scripts/_vendor"


def test_extract_real_text_pdf(tmp_path):
    pdf = tmp_path / "seed.pdf"
    pdf.write_bytes(_minimal_text_pdf("Mindfulness training reduces anxiety in adolescents"))
    res = _node().extract({"scaffold_path": str(pdf)}, task_id="t-f7")
    assert res["extraction_status"] == "ok"
    assert res["extraction_engine"] == "pypdf"
    assert res["degraded"] is False
    assert "reduces anxiety" in res["pages"][0]["text"]


def test_extract_degrades_on_pdf_without_text_layer(tmp_path):
    import sys
    from pathlib import Path
    vendor = Path("shared/scripts/_vendor").resolve()
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    from pypdf import PdfWriter
    pdf = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf.open("wb") as fh:
        writer.write(fh)
    res = _node().extract({"scaffold_path": str(pdf)}, task_id="t-f7")
    assert res["extraction_status"] == "degraded"
    assert res["degraded"] is True
    assert res["warnings"]


def test_extract_fails_closed_on_missing_file(tmp_path):
    res = _node().extract({"scaffold_path": str(tmp_path / "missing.pdf")}, task_id="t-f7")
    assert res["extraction_status"] == "failed"
    assert res["degraded"] is True


def test_run_tool_over_real_pdf(sragents_tmp):
    from core import artifacts
    pdf = sragents_tmp / "seed1.pdf"
    pdf.write_bytes(_minimal_text_pdf("Adolescent mindfulness and anxiety outcomes"))
    intake_ref = artifacts.store("produced/seed_intake.json", {
        "task_id": "t-f7", "seeds": [{"original_path": "/x/seed1.pdf", "scaffold_path": str(pdf)}],
    })
    out = _node().run({"seed_intake_ref": intake_ref})
    assert len(out["produced"]) == 1
    payload = artifacts.hydrate(out["produced"][0]["ref"])
    assert payload["extraction_status"] == "ok"
    assert "mindfulness" in payload["pages"][0]["text"].lower()
