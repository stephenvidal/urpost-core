import { ApiError, api, type Media } from './api'

export type UploadLimits = { upload_limit_mb: number; default_mb: number; custom: boolean; max_mb: number; free_mb: number; reserve_mb: number; chunk_bytes: number }
export type Progress = { sent: number; total: number; rate: number; retrying?: boolean } // rate in bytes per second

type UploadRow = { id: number; size: number; received: number; chunk_bytes: number }

const wait = (ms: number) => new Promise((r) => window.setTimeout(r, ms))

/** One piece by XHR, which (unlike fetch) reports bytes as they leave the browser. */
function put(path: string, body: Blob, onSent: (n: number) => void, signal: AbortSignal): Promise<UploadRow> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest()
    x.open('PUT', path)
    x.withCredentials = true
    x.setRequestHeader('Content-Type', 'application/octet-stream')
    x.upload.onprogress = (e) => onSent(e.loaded)
    x.onload = () => {
      let j: { detail?: unknown } & Partial<UploadRow> = {}
      try { j = JSON.parse(x.responseText) } catch { /* not JSON: a proxy's page */ }
      if (x.status >= 200 && x.status < 300) return resolve(j as UploadRow)
      const d = j.detail as { message?: string; received?: number } | string | undefined
      const err = new ApiError(x.status, typeof d === 'string' ? d : d?.message ?? x.statusText ?? 'Upload failed')
      ;(err as ApiError & { received?: number }).received = typeof d === 'object' ? d?.received : undefined
      reject(err)
    }
    x.onerror = () => reject(new ApiError(0, 'The connection dropped'))
    x.onabort = () => reject(new DOMException('Cancelled', 'AbortError'))
    signal.addEventListener('abort', () => x.abort(), { once: true })
    x.send(body)
  })
}

/** After a failure, waits a growing time and asks the server how much of the file it has. While the server can't
 *  be reached (the connection is still down) it keeps asking, up to 5 tries in all. */
async function whereItStopped(id: number, nextTry: () => number, signal: AbortSignal): Promise<number> {
  for (;;) {
    const n = nextTry()
    if (n > 5) throw new ApiError(0, 'The connection kept dropping, so the upload stopped. Check the connection and try again.')
    await wait(2 ** n * 1000)
    if (signal.aborted) throw new DOMException('Cancelled', 'AbortError')
    try {
      return (await api.uploadStatus(id)).received
    } catch (e) {
      if (e instanceof ApiError && e.status && e.status < 500) throw e
    }
  }
}

/** Sends a file in pieces. A piece that fails is never resent blind: the server is asked how much it has and the
 *  upload carries on from there, up to 5 tries in a row with a growing wait. Cancelling removes the partial file. */
export async function sendFile(file: File, kind: string, onProgress: (p: Progress) => void, signal: AbortSignal): Promise<Media> {
  const start = await api.startUpload({ filename: file.name, size: file.size, title: file.name, kind, content_type: file.type })
  const path = `/api/library/uploads/${start.id}`
  let received = start.received
  const t0 = performance.now()
  const base = received
  const report = (sent: number) => {
    const s = (performance.now() - t0) / 1000
    onProgress({ sent, total: file.size, rate: s > 0.5 ? (sent - base) / s : 0 })
  }
  try {
    let tries = 0
    while (received < file.size) {
      if (signal.aborted) throw new DOMException('Cancelled', 'AbortError')
      const end = Math.min(file.size, received + start.chunk_bytes)
      try {
        const at = received
        const row = await put(`${path}?offset=${at}`, file.slice(at, end), (n) => report(at + n), signal)
        received = row.received
        tries = 0
      } catch (e) {
        if (signal.aborted) throw e
        const status = e instanceof ApiError ? e.status : 0
        const known = (e as { received?: number }).received
        if (status === 409 && typeof known === 'number') { received = known; continue }
        if (status !== 0 && status < 500) throw e  // refused for a reason a retry won't change
        onProgress({ sent: received, total: file.size, rate: 0, retrying: true })
        received = await whereItStopped(start.id, () => ++tries, signal)
      }
      report(received)
    }
    if (signal.aborted) throw new DOMException('Cancelled', 'AbortError')
    return await api.finishUpload(start.id)
  } catch (e) {
    void api.cancelUpload(start.id).catch(() => undefined)
    throw e
  }
}

export const gb = (mb: number) => {
  const g = mb / 1024
  return g >= 1 ? `${Number.isInteger(g) ? g : g.toFixed(1)} GB` : `${mb} MB`
}

export function eta(p: Progress): string {
  if (!p.rate) return ''
  const s = Math.round((p.total - p.sent) / p.rate)
  if (s < 5) return 'almost done'
  if (s < 60) return `about ${s} s left`
  const m = Math.round(s / 60)
  return m < 60 ? `about ${m} min left` : `about ${Math.floor(m / 60)} h ${m % 60} min left`
}
