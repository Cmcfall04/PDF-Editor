"""PDF ↔ DOCX conversion for Word-like editing round-trip."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from pdf2docx import Converter


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _pdf2docx_convert_kwargs() -> dict:
    """
    pdf2docx defaults often produce extra vertical space in Word vs the PDF. We use more
    aggressive line-joining, slightly smaller top/bottom margins (more body area), tighter
    paragraph-split heuristics, and optional hyphen cleanup. All tunable via env vars.
    """
    return {
        # Higher = merge more lines into one paragraph (fewer paragraph gaps).
        "max_line_spacing_ratio": float(os.environ.get("PDF2DOCX_MAX_LINE_SPACING_RATIO", "3.2")),
        # Between library default 0.5 and 1.0: frees vertical space without collapsing margins.
        "page_margin_factor_top": float(os.environ.get("PDF2DOCX_PAGE_MARGIN_FACTOR_TOP", "0.76")),
        "page_margin_factor_bottom": float(os.environ.get("PDF2DOCX_PAGE_MARGIN_FACTOR_BOTTOM", "0.76")),
        # Lower = fewer automatic paragraph splits.
        "new_paragraph_free_space_ratio": float(
            os.environ.get("PDF2DOCX_NEW_PARAGRAPH_FREE_SPACE_RATIO", "0.58")
        ),
        # Slightly tighter intra-block line-break detection.
        "line_break_free_space_ratio": float(
            os.environ.get("PDF2DOCX_LINE_BREAK_FREE_SPACE_RATIO", "0.06")
        ),
        # Smaller sections = fewer forced breaks on dense pages.
        "min_section_height": float(os.environ.get("PDF2DOCX_MIN_SECTION_HEIGHT", "14.0")),
        # Join hyphenated line ends so Word can reflow more compactly.
        "delete_end_line_hyphen": _env_bool("PDF2DOCX_DELETE_END_LINE_HYPHEN", True),
    }


def _iter_docx_paragraphs(document: object) -> object:
    """Body paragraphs plus paragraphs inside tables (including nested tables)."""

    def walk_cell(cell: object) -> object:
        for p in cell.paragraphs:
            yield p
        for nt in cell.tables:
            for row in nt.rows:
                for c in row.cells:
                    yield from walk_cell(c)

    for p in document.paragraphs:
        yield p
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from walk_cell(cell)


def _tighten_docx_paragraph_spacing(docx_bytes: bytes) -> bytes:
    """
    Scale down paragraph before/after spacing in the generated file. pdf2docx often emits
    spacing that Word lays out taller than the PDF, causing an extra page.
    """
    from docx import Document
    from docx.shared import Pt

    scale = float(os.environ.get("PDF2DOCX_PARA_GAP_SCALE", "0.55"))
    max_pt = float(os.environ.get("PDF2DOCX_MAX_PARA_GAP_PT", "4.5"))
    floor_pt = float(os.environ.get("PDF2DOCX_MIN_PARA_GAP_PT", "0"))

    doc = Document(io.BytesIO(docx_bytes))
    for p in _iter_docx_paragraphs(doc):
        pf = p.paragraph_format
        for attr in ("space_after", "space_before"):
            val = getattr(pf, attr)
            if val is None:
                continue
            try:
                pt = float(val.pt)
            except (AttributeError, TypeError, ValueError):
                continue
            if pt <= 0:
                continue
            new_pt = min(max_pt, max(floor_pt, pt * scale))
            setattr(pf, attr, Pt(new_pt))

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def pdf_filename_to_docx_name(pdf_name: str) -> str:
    base = Path(pdf_name).stem or "document"
    return f"{base}.docx"


def pdf_bytes_to_docx_bytes(pdf_bytes: bytes) -> bytes:
    """Convert PDF bytes to DOCX bytes using pdf2docx."""
    if not pdf_bytes:
        raise ValueError("PDF is empty.")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf_bytes)
        pdf_path = f.name

    docx_out = tempfile.NamedTemporaryFile(suffix=".docx", delete=False)
    docx_path = docx_out.name
    docx_out.close()
    try:
        cv = Converter(pdf_path)
        cv.convert(docx_path, **_pdf2docx_convert_kwargs())
        cv.close()
        raw_docx = Path(docx_path).read_bytes()
        if _env_bool("PDF2DOCX_TIGHTEN_VERTICAL", True):
            return _tighten_docx_paragraph_spacing(raw_docx)
        return raw_docx
    finally:
        try:
            os.unlink(pdf_path)
        except OSError:
            pass
        try:
            if os.path.isfile(docx_path):
                os.unlink(docx_path)
        except OSError:
            pass


def _find_soffice() -> str | None:
    for name in ("soffice", "soffice.exe"):
        p = shutil.which(name)
        if p:
            return p
    for candidate in (
        os.environ.get("LIBREOFFICE_PATH"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _libreoffice_docx_to_pdf(docx_path: str, out_dir: str) -> bytes:
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError(
            "DOCX→PDF failed: Microsoft Word is not available and LibreOffice was not found. "
            "Install Word, or install LibreOffice, or set LIBREOFFICE_PATH to soffice.exe."
        )
    proc = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, docx_path],
        capture_output=True,
        timeout=120,
        text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"LibreOffice conversion failed (exit {proc.returncode}): {err}")

    stem = Path(docx_path).stem
    pdf_path = Path(out_dir) / f"{stem}.pdf"
    if not pdf_path.is_file():
        raise RuntimeError("LibreOffice did not produce a PDF file.")
    return pdf_path.read_bytes()


def docx_bytes_to_pdf_bytes(docx_bytes: bytes) -> bytes:
    """Convert DOCX bytes to PDF using Word (docx2pdf) when possible, else LibreOffice."""
    if not docx_bytes:
        raise ValueError("DOCX is empty.")

    if not docx_bytes.startswith(b"PK"):
        raise ValueError("File does not look like a .docx (ZIP) document.")

    with tempfile.TemporaryDirectory() as tmp:
        docx_path = os.path.join(tmp, "upload.docx")
        pdf_path = os.path.join(tmp, "upload.pdf")
        Path(docx_path).write_bytes(docx_bytes)

        try:
            from docx2pdf import convert

            convert(docx_path, pdf_path)
        except Exception:
            pass

        if os.path.isfile(pdf_path) and os.path.getsize(pdf_path) > 0:
            return Path(pdf_path).read_bytes()

        try:
            return _libreoffice_docx_to_pdf(docx_path, tmp)
        except Exception as e:
            raise RuntimeError(
                "Could not convert DOCX to PDF. Install Microsoft Word, or install LibreOffice "
                f"and ensure soffice is on PATH (or set LIBREOFFICE_PATH). Details: {e}"
            ) from e
