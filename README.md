# PDF-Editor

Local-only web app to **upload a PDF**, **find and replace text** inside it (via PyMuPDF), optionally **export to Word (.docx)** for full word-processor editing and **import** the result back as PDF, **preview** changes, and **download** the result. Nothing is deployed; the API listens on your machine only.

## Requirements

- **Python 3.10+** with `pip`
- **Node.js 18+** with `npm`
- **Word round-trip (DOCX→PDF):** on Windows, **Microsoft Word** is used when available (via `docx2pdf`). If Word is not installed, install **LibreOffice** and ensure `soffice` is on your `PATH`, or set **`LIBREOFFICE_PATH`** to `soffice.exe` (for example `C:\Program Files\LibreOffice\program\soffice.exe`).

## Setup

### Backend (FastAPI + PyMuPDF)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Frontend (Vite + React)

```powershell
cd frontend
npm install
```

## Run (two terminals)

**Terminal 1 — API** (binds to loopback only):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — UI:**

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173**, upload a `.pdf`, use **Find & replace** and/or **Edit in Word** (download `.docx`, edit in Word, upload), then **Download PDF**.

After updating the backend code, **restart `uvicorn`** so new routes (for example `GET /session/{session_id}/docx`) and the extended `/health` response load. If you see **Not Found** on Word download, the API process is usually still running an older version.

Optional: copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_URL` if the API runs on another origin.

## Backend tests

```powershell
cd backend
python -m unittest discover -s tests -p "test_*.py" -v
```

## Limitations

- **Scanned PDFs** (page images only): there is no editable text until you add OCR; find/replace will not find anything, and PDF→Word conversion may produce empty or unusable text.
- **Complex PDFs**: multi-column layouts, unusual fonts, or split text runs may fail to match or look wrong after replacement.
- **Layout**: find/replace swaps text in place (redaction + replacement). It does **not** reflow paragraphs or drag blocks like a word processor.
- **PDF ↔ Word conversion** is **lossy**; layout, fonts, and spacing may change. Tables and columns are especially fragile. Use the Word path when you need true letter-by-letter editing in Word; expect the re-imported PDF to differ from the original visually.
- **Page count in Word** can differ from the PDF: Word lays out text with its own engine. The backend uses aggressive `pdf2docx` settings plus a **post-pass** that scales down paragraph `space_before` / `space_after` in the `.docx` (including inside tables), which usually fixes “one PDF page becomes two in Word.” Disable the post-pass with `PDF2DOCX_TIGHTEN_VERTICAL=0` if spacing looks too tight. Other tunables (before `uvicorn`): `PDF2DOCX_MAX_LINE_SPACING_RATIO` (default `3.2`), `PDF2DOCX_PAGE_MARGIN_FACTOR_TOP` / `_BOTTOM` (default `0.76`), `PDF2DOCX_NEW_PARAGRAPH_FREE_SPACE_RATIO` (default `0.58`), `PDF2DOCX_PARA_GAP_SCALE` (default `0.55`, applied in the post-pass), `PDF2DOCX_MAX_PARA_GAP_PT` (default `4.5`).
- **DOCX→PDF** requires Microsoft Word and/or LibreOffice as described above; the API returns a clear error if neither can convert the file.
- **Password-protected PDFs** are rejected by the API.

## Privacy

The FastAPI app should be run with `--host 127.0.0.1` so it is not exposed on your LAN. Uploaded PDFs are kept **in memory** for the editing session (with a TTL), not written to disk for storage in the MVP.
