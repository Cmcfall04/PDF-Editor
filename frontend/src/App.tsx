import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Document, Page } from 'react-pdf'
import { API_BASE, errorMessageFromResponse, fetchHealth } from './api'
import './App.css'

function docxDownloadName(pdfFilename: string): string {
  const base = pdfFilename.replace(/\.pdf$/i, '').trim() || 'document'
  return `${base}.docx`
}

function App() {
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [filename, setFilename] = useState('document.pdf')
  const [find, setFind] = useState('')
  const [replace, setReplace] = useState('')
  const [replaceAll, setReplaceAll] = useState(true)
  const [pdfKey, setPdfKey] = useState(0)
  const [numPages, setNumPages] = useState(0)
  const [pageNumber, setPageNumber] = useState(1)
  const [selectionUi, setSelectionUi] = useState<{ top: number; left: number } | null>(null)
  const [status, setStatus] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: '',
  })
  const [busy, setBusy] = useState(false)
  /** `true` when /health reports docx_roundtrip; `null` if health could not be read. */
  const [docxSupported, setDocxSupported] = useState<boolean | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const docxInputRef = useRef<HTMLInputElement>(null)
  const pageWrapRef = useRef<HTMLDivElement>(null)
  const selectionReplaceInputRef = useRef<HTMLInputElement>(null)
  const selectionPopoverRef = useRef<HTMLDivElement>(null)

  const pdfFile = useMemo(() => {
    if (!sessionId) return null
    return `${API_BASE}/session/${sessionId}/pdf?v=${pdfKey}`
  }, [sessionId, pdfKey])

  const setErr = (text: string) => setStatus({ kind: 'err', text })
  const setOk = (text: string) => setStatus({ kind: 'ok', text })

  const onPickFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setBusy(true)
    setStatus({ kind: 'idle', text: '' })
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await fetch(`${API_BASE}/session/upload`, { method: 'POST', body: fd })
      if (!res.ok) throw new Error(await errorMessageFromResponse(res))
      const data = (await res.json()) as { session_id: string; filename: string }
      setSessionId(data.session_id)
      setFilename(data.filename)
      setPdfKey((k) => k + 1)
      setPageNumber(1)
      setOk('PDF loaded. Use find & replace below, then download when done.')
    } catch (err) {
      setErr(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setBusy(false)
    }
  }

  const onRemovePdf = async () => {
    if (!sessionId) return
    const sid = sessionId
    setBusy(true)
    try {
      await fetch(`${API_BASE}/session/${sid}`, { method: 'DELETE' })
    } finally {
      setBusy(false)
    }
    setSessionId(null)
    setFilename('document.pdf')
    setFind('')
    setReplace('')
    setReplaceAll(true)
    setPdfKey((k) => k + 1)
    setNumPages(0)
    setPageNumber(1)
    setSelectionUi(null)
    setStatus({ kind: 'idle', text: '' })
    if (fileInputRef.current) fileInputRef.current.value = ''
    if (docxInputRef.current) docxInputRef.current.value = ''
  }

  const onDownloadWord = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setStatus({ kind: 'idle', text: '' })
    try {
      const res = await fetch(`${API_BASE}/session/${sessionId}/docx`)
      if (!res.ok) throw new Error(await errorMessageFromResponse(res))
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      let name = docxDownloadName(filename)
      const cd = res.headers.get('Content-Disposition')
      if (cd) {
        const m = /filename="?([^";\n]+)"?/i.exec(cd)
        if (m?.[1]) name = m[1].trim()
      }
      a.download = name
      a.click()
      URL.revokeObjectURL(url)
      setOk('Word document downloaded. Edit it in Word, then upload it below.')
    } catch (err) {
      setErr(err instanceof Error ? err.message : 'Download failed')
    } finally {
      setBusy(false)
    }
  }, [sessionId, filename])

  const onImportDocx = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file || !sessionId) return
    setBusy(true)
    setStatus({ kind: 'idle', text: '' })
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await fetch(`${API_BASE}/session/${sessionId}/import-docx`, { method: 'POST', body: fd })
      if (!res.ok) throw new Error(await errorMessageFromResponse(res))
      const data = (await res.json()) as { filename: string }
      setFilename(data.filename)
      setPdfKey((k) => k + 1)
      setPageNumber(1)
      setSelectionUi(null)
      setOk('Word document imported as PDF. Preview updated below.')
    } catch (err) {
      setErr(err instanceof Error ? err.message : 'Import failed')
    } finally {
      setBusy(false)
    }
  }

  const onReplace = async () => {
    if (!sessionId) return
    setBusy(true)
    setStatus({ kind: 'idle', text: '' })
    try {
      const res = await fetch(`${API_BASE}/session/${sessionId}/replace`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          find,
          replace,
          replace_all: replaceAll,
        }),
      })
      if (!res.ok) throw new Error(await errorMessageFromResponse(res))
      const data = (await res.json()) as { replaced: number }
      setPdfKey((k) => k + 1)
      setSelectionUi(null)
      window.getSelection()?.removeAllRanges()
      setOk(`Replaced ${data.replaced} occurrence(s). Preview updates below.`)
    } catch (err) {
      setErr(err instanceof Error ? err.message : 'Replace failed')
    } finally {
      setBusy(false)
    }
  }

  const onDownload = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    try {
      const res = await fetch(`${API_BASE}/session/${sessionId}/download`)
      if (!res.ok) throw new Error(await errorMessageFromResponse(res))
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename.endsWith('.pdf') ? filename : `${filename}.pdf`
      a.click()
      URL.revokeObjectURL(url)
      setOk('Download started.')
    } catch (err) {
      setErr(err instanceof Error ? err.message : 'Download failed')
    } finally {
      setBusy(false)
    }
  }, [sessionId, filename])

  const pageWidth = typeof window !== 'undefined' ? Math.min(720, window.innerWidth - 48) : 720

  const handlePreviewMouseUp = useCallback(() => {
    if (!sessionId) return
    const sel = window.getSelection()
    if (!sel || sel.rangeCount === 0) return
    const anchor = sel.anchorNode
    if (!anchor || !pageWrapRef.current?.contains(anchor)) return
    const raw = sel.toString().replace(/\r?\n/g, ' ')
    const text = raw.trim()
    if (!text) return
    setFind(text)
    const range = sel.getRangeAt(0)
    const rect = range.getBoundingClientRect()
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - 300))
    setSelectionUi({ top: rect.bottom + 6, left })
    requestAnimationFrame(() => selectionReplaceInputRef.current?.focus())
  }, [sessionId])

  useEffect(() => {
    setSelectionUi(null)
  }, [pageNumber, pdfKey])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      const h = await fetchHealth()
      if (cancelled) return
      if (!h) {
        setDocxSupported(null)
        return
      }
      setDocxSupported(h.docx_roundtrip === true)
    })()
    return () => {
      cancelled = true
    }
  }, [sessionId])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectionUi(null)
    }
    const onDocMouseDown = (e: MouseEvent) => {
      const t = e.target as Node
      if (selectionPopoverRef.current?.contains(t)) return
      if (pageWrapRef.current?.contains(t)) return
      setSelectionUi(null)
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onDocMouseDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onDocMouseDown)
    }
  }, [])

  return (
    <div className="app">
      <header className="header">
        <h1>Local PDF editor</h1>
        <p className="tagline">
          Upload a PDF, find &amp; replace text, or round-trip through Word — runs only on your machine.
        </p>
      </header>

      <section className="panel">
        <label className="file-label">
          <span className="btn secondary">{busy ? 'Working…' : 'Choose PDF'}</span>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            disabled={busy}
            onChange={onPickFile}
          />
        </label>
        {sessionId && (
          <>
            <span className="file-meta" title={filename}>
              {filename}
            </span>
            <button type="button" className="btn danger" disabled={busy} onClick={onRemovePdf}>
              Remove PDF
            </button>
          </>
        )}
      </section>

      {sessionId && (
        <section className="panel replace-panel">
          <h2>Find &amp; replace</h2>
          <p className="replace-hint muted">
            Drag to select text in the preview below — it fills the Find field. You can also type here or use the
            on-page box after selecting.
          </p>
          <div className="grid">
            <label>
              Find
              <input
                type="text"
                value={find}
                onChange={(e) => setFind(e.target.value)}
                placeholder="Text to find"
                autoComplete="off"
              />
            </label>
            <label>
              Replace with
              <input
                type="text"
                value={replace}
                onChange={(e) => setReplace(e.target.value)}
                placeholder="Replacement (can be empty)"
                autoComplete="off"
              />
            </label>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={replaceAll}
              onChange={(e) => setReplaceAll(e.target.checked)}
            />
            Replace all occurrences
          </label>
          <div className="actions">
            <button type="button" className="btn primary" disabled={busy} onClick={onReplace}>
              Apply replacement
            </button>
            <button type="button" className="btn" disabled={busy} onClick={onDownload}>
              Download PDF
            </button>
          </div>
        </section>
      )}

      {sessionId && (
        <section className="panel replace-panel">
          <h2>Edit in Word</h2>
          <p className="replace-hint muted">
            Download a .docx to edit with full word-processor controls (including letter-by-letter), then upload your
            saved file to refresh the PDF preview. Conversion can change layout; scanned PDFs may not convert well.
            Word may show an extra page versus the PDF—page size is preserved, but line spacing and fonts differ.
          </p>
          {docxSupported === false && (
            <p className="replace-hint banner banner-err" role="status">
              Word export is not available from the running API (health has no <code>docx_roundtrip</code>). Stop the old{' '}
              <code>uvicorn</code> process and start it again from the <code>backend</code> folder. Open{' '}
              <code>{API_BASE}/docs</code> and confirm <code>GET /session/.../docx</code> is listed.
            </p>
          )}
          <div className="actions">
            <button
              type="button"
              className="btn secondary"
              disabled={busy || docxSupported === false}
              title={
                docxSupported === false
                  ? 'Restart the backend with the latest code to enable Word export.'
                  : undefined
              }
              onClick={() => void onDownloadWord()}
            >
              Download as Word
            </button>
            <label className="file-label">
              <span className="btn secondary">{busy ? 'Working…' : 'Upload edited Word'}</span>
              <input
                ref={docxInputRef}
                type="file"
                accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                className="sr-only"
                disabled={busy || docxSupported === false}
                onChange={onImportDocx}
              />
            </label>
          </div>
        </section>
      )}

      {status.text && (
        <p className={`banner ${status.kind === 'err' ? 'banner-err' : 'banner-ok'}`} role="status">
          {status.text}
        </p>
      )}

      {pdfFile && (
        <section className="preview">
          <h2>Preview</h2>
          <Document
            file={pdfFile}
            key={pdfKey}
            loading={<p className="muted">Loading preview…</p>}
            onLoadSuccess={({ numPages: n }) => {
              setNumPages(n)
              setPageNumber((p) => Math.min(p, n))
            }}
            onLoadError={() => setErr('Could not load PDF preview. Is the API running on ' + API_BASE + '?')}
          >
            <div
              className="page-wrap"
              ref={pageWrapRef}
              onMouseUp={handlePreviewMouseUp}
              role="presentation"
            >
              <Page pageNumber={pageNumber} width={pageWidth} renderTextLayer />
            </div>
          </Document>
          {numPages > 1 && (
            <div className="pager">
              <button
                type="button"
                className="btn secondary"
                disabled={pageNumber <= 1}
                onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <span>
                Page {pageNumber} / {numPages}
              </span>
              <button
                type="button"
                className="btn secondary"
                disabled={pageNumber >= numPages}
                onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
              >
                Next
              </button>
            </div>
          )}
        </section>
      )}

      {sessionId && selectionUi && (
        <div
          ref={selectionPopoverRef}
          className="selection-popover"
          style={{ top: selectionUi.top, left: selectionUi.left }}
          role="dialog"
          aria-label="Replace selected text"
        >
          <span className="selection-popover-label">Replace</span>
          <input
            ref={selectionReplaceInputRef}
            type="text"
            className="selection-popover-input"
            value={replace}
            onChange={(e) => setReplace(e.target.value)}
            placeholder="New text"
            autoComplete="off"
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                void onReplace()
              }
            }}
          />
          <button type="button" className="btn primary btn-compact" disabled={busy} onClick={() => void onReplace()}>
            Apply
          </button>
        </div>
      )}

      {!sessionId && (
        <p className="muted hint">
          Start the API:{' '}
          <code>cd backend; uvicorn main:app --host 127.0.0.1 --port 8000</code>
        </p>
      )}
    </div>
  )
}

export default App
