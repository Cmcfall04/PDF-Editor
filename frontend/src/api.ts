export const API_BASE = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

export type HealthInfo = {
  status?: string
  docx_roundtrip?: boolean
}

export async function fetchHealth(): Promise<HealthInfo | null> {
  try {
    const res = await fetch(`${API_BASE}/health`)
    if (!res.ok) return null
    return (await res.json()) as HealthInfo
  } catch {
    return null
  }
}

export async function errorMessageFromResponse(res: Response): Promise<string> {
  try {
    const data: unknown = await res.json()
    if (data && typeof data === 'object' && 'detail' in data) {
      const detail = (data as { detail: unknown }).detail
      if (typeof detail === 'string') {
        if (res.status === 404 && detail === 'Not Found') {
          return (
            'That endpoint was not found. Stop and restart the backend (uvicorn main:app) so the latest routes load, ' +
            'including Word export. If the preview works but this fails, the API process is usually outdated.'
          )
        }
        return detail
      }
      if (Array.isArray(detail)) {
        return detail
          .map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
          .join(', ')
      }
    }
  } catch {
    /* ignore */
  }
  if (res.status === 404) {
    return (
      'Not found. Restart the backend with the latest code, or re-upload the PDF if the session expired ' +
      `(API: ${API_BASE}).`
    )
  }
  return res.statusText || 'Request failed'
}
