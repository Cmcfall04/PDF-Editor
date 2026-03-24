"""Local PDF editor API — upload, replace text, Word round-trip (DOCX), download. Binds to 127.0.0.1 only."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import fitz
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from docx_convert import docx_bytes_to_pdf_bytes, pdf_bytes_to_docx_bytes, pdf_filename_to_docx_name
from pdf_ops import document_to_bytes, replace_text

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
SESSION_TTL_SEC = 3600

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app = FastAPI(title="PDF Editor (local)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@dataclass
class Session:
    doc: fitz.Document
    filename: str
    updated_at: float = field(default_factory=time.time)


_sessions: dict[str, Session] = {}
_lock = threading.Lock()


def _prune_stale_sessions() -> None:
    now = time.time()
    dead = [sid for sid, s in _sessions.items() if now - s.updated_at > SESSION_TTL_SEC]
    for sid in dead:
        _sessions.pop(sid, None).doc.close()


def _touch(sid: str) -> None:
    if sid in _sessions:
        _sessions[sid].updated_at = time.time()


class ReplaceBody(BaseModel):
    find: str
    replace: str = ""
    replace_all: bool = Field(default=True, description="If false, only first match in document.")


@app.get("/health")
def health() -> dict[str, str | bool]:
    """Include `docx_roundtrip` so the UI can detect an outdated API process."""
    return {"status": "ok", "docx_roundtrip": True}


@app.post("/session/upload")
async def upload_session(file: UploadFile = File(...)) -> dict[str, str]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a .pdf file.")

    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
    if len(data) == 0:
        raise HTTPException(400, "Empty file.")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        raise HTTPException(400, f"Could not open PDF: {e}") from e

    if doc.needs_pass:
        doc.close()
        raise HTTPException(400, "Password-protected PDFs are not supported.")

    sid = str(uuid.uuid4())
    with _lock:
        _prune_stale_sessions()
        _sessions[sid] = Session(doc=doc, filename=file.filename or "document.pdf")

    return {"session_id": sid, "filename": file.filename or "document.pdf"}


def _get_session(session_id: str) -> Session:
    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        return s


@app.post("/session/{session_id}/replace")
def do_replace(session_id: str, body: ReplaceBody) -> dict[str, int | str]:
    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        doc = s.doc

    count, err = replace_text(
        doc,
        body.find,
        body.replace,
        replace_all=body.replace_all,
    )
    if err:
        raise HTTPException(400, err)

    with _lock:
        _touch(session_id)

    return {"replaced": count}


@app.get("/session/{session_id}/pdf")
def get_pdf(session_id: str) -> Response:
    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        pdf_bytes = document_to_bytes(s.doc)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/session/{session_id}/docx")
def export_docx(session_id: str) -> Response:
    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        pdf_bytes = document_to_bytes(s.doc)
        name = s.filename

    try:
        docx_bytes = pdf_bytes_to_docx_bytes(pdf_bytes)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(400, f"Could not convert PDF to Word: {e}") from e

    attach = pdf_filename_to_docx_name(name)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{attach}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/session/{session_id}/import-docx")
async def import_docx(session_id: str, file: UploadFile = File(...)) -> dict[str, str]:
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(400, "Please upload a .docx file.")

    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
    if len(data) == 0:
        raise HTTPException(400, "Empty file.")

    try:
        pdf_bytes = docx_bytes_to_pdf_bytes(data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e

    try:
        new_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        raise HTTPException(400, f"Could not open converted PDF: {e}") from e

    if new_doc.needs_pass:
        new_doc.close()
        raise HTTPException(400, "Converted PDF is password-protected.")

    new_name = f"{Path(file.filename).stem}.pdf"

    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            new_doc.close()
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        old = s.doc
        s.doc = new_doc
        s.filename = new_name
        old.close()

    return {"filename": new_name}


@app.get("/session/{session_id}/download")
def download(session_id: str) -> Response:
    with _lock:
        _prune_stale_sessions()
        s = _sessions.get(session_id)
        if not s:
            raise HTTPException(404, "Session not found or expired. Upload again.")
        _touch(session_id)
        name = s.filename
        pdf_bytes = document_to_bytes(s.doc)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@app.delete("/session/{session_id}")
def delete_session(session_id: str) -> dict[str, str]:
    """Remove session and close document (idempotent if already gone)."""
    with _lock:
        _prune_stale_sessions()
        s = _sessions.pop(session_id, None)
        if s:
            s.doc.close()
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
