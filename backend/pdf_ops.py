"""PyMuPDF text find/replace helpers."""

from __future__ import annotations

import fitz


def _clip_for_lookup(rect: fitz.Rect) -> fitz.Rect:
    """Slightly expand the match rect so get_text(dict) reliably includes spans."""
    return rect + (-2, -2, 2, 2)


def _span_font_to_redact_font(span_font: str, flags: int) -> str:
    """
    Map PDF span font + flags to a font name supported by Page.add_redact_annot replacement text.

    PyMuPDF only accepts a subset of Base-14 names for redaction text (helv; times-*; cour — not helv-bold).
    """
    lower = span_font.lower()
    bold = bool(flags & fitz.TEXT_FONT_BOLD) or "bold" in lower
    italic = bool(flags & fitz.TEXT_FONT_ITALIC) or "italic" in lower or "oblique" in lower
    mono = bool(flags & fitz.TEXT_FONT_MONOSPACED) or "courier" in lower or "mono" in lower
    serif = bool(flags & fitz.TEXT_FONT_SERIFED) or any(
        x in lower for x in ("times", "georgia", "serif", "garamond", "bookman", "palatino", "century")
    )

    if mono:
        return "cour"
    if serif:
        if bold and italic:
            return "times-bolditalic"
        if bold:
            return "times-bold"
        if italic:
            return "times-italic"
        return "times-roman"
    # Sans (Helvetica, Arial, Calibri, etc.) — redaction only supports plain helv
    return "helv"


def _font_and_size_for_rect(page: fitz.Page, rect: fitz.Rect) -> tuple[str, float]:
    """Best-effort font + size from text spans overlapping the search hit."""
    clip = _clip_for_lookup(rect)
    d = page.get_text("dict", clip=clip)
    default = ("helv", 11.0)
    best: tuple[str, float, float] | None = None  # (fontname, size, overlap_area)

    for block in d.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text") or ""
                if not t.strip():
                    continue
                try:
                    sb = fitz.Rect(span["bbox"])
                except (KeyError, TypeError, ValueError):
                    continue
                inter = sb & rect
                if inter.is_empty:
                    continue
                area = inter.get_area()
                fn = span.get("font") or "helv"
                fs = float(span.get("size") or 11)
                flags = int(span.get("flags") or 0)
                mapped = _span_font_to_redact_font(fn, flags)
                if best is None or area > best[2]:
                    best = (mapped, fs, area)

    if best:
        return best[0], best[1]

    # Whole-page fallback: any span intersecting expanded rect
    d2 = page.get_text("dict")
    for block in d2.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text") or ""
                if not t.strip():
                    continue
                try:
                    sb = fitz.Rect(span["bbox"])
                except (KeyError, TypeError, ValueError):
                    continue
                if sb.intersects(clip):
                    fn = span.get("font") or "helv"
                    fs = float(span.get("size") or 11)
                    flags = int(span.get("flags") or 0)
                    return _span_font_to_redact_font(fn, flags), fs

    return default


def _baseline_point(rect: fitz.Rect, fontsize: float) -> tuple[float, float]:
    """Approximate baseline (left) for insert_text from a search hit bbox."""
    y = rect.y1 - max(2.0, min(6.0, fontsize * 0.18))
    return (rect.x0, y)


def replace_text(
    doc: fitz.Document,
    find: str,
    replace: str,
    *,
    replace_all: bool = True,
) -> tuple[int, str | None]:
    """
    Replace occurrences of `find` with `replace` by redacting the hit boxes and drawing new text.

    Font family and size are inferred from the underlying PDF spans. Redaction replacement text
    alone does not preserve point size reliably, so we white out and use insert_text.

    Returns (match_count, error_message). error_message is None on success.
    """
    find = find.strip() if find else ""
    if not find:
        return 0, "Find text cannot be empty."

    total = 0

    if replace_all:
        for page_num in range(len(doc)):
            page = doc[page_num]
            rects = page.search_for(find)
            if not rects:
                continue
            meta: list[tuple[fitz.Rect, str, float]] = []
            for rect in rects:
                fontname, fontsize = _font_and_size_for_rect(page, rect)
                meta.append((rect, fontname, fontsize))
                page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            if replace:
                for rect, fontname, fontsize in meta:
                    page.insert_text(
                        _baseline_point(rect, fontsize),
                        replace,
                        fontname=fontname,
                        fontsize=fontsize,
                    )
            total += len(meta)
    else:
        for page_num in range(len(doc)):
            page = doc[page_num]
            rects = page.search_for(find)
            if not rects:
                continue
            rect = rects[0]
            fontname, fontsize = _font_and_size_for_rect(page, rect)
            page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            if replace:
                page.insert_text(
                    _baseline_point(rect, fontsize),
                    replace,
                    fontname=fontname,
                    fontsize=fontsize,
                )
            total = 1
            break

    if total == 0:
        return 0, f"No matches found for {find!r}."

    return total, None


def document_to_bytes(doc: fitz.Document) -> bytes:
    return doc.tobytes(deflate=True, garbage=4, clean=True)
