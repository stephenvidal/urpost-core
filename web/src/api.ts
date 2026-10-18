export type Me = {
  email: string
  name: string
  role: string
  org: { id: number; slug: string; name: string; timezone: string }
  permissions: string[]
}
export type Revision = {
  rev: number
  body: string
  data: Record<string, unknown>
  author_kind: string
  created_at: string
  approved: boolean
  approved_by: number | null
  approved_at: string | null
}
export type Content = {
  id: number
  kind: 'post' | 'broadcast'
  title: string
  media_id: number | null
  created_at: string
  latest_rev: number
  latest_approved_rev: number | null
  revisions: Revision[]
}
export type Media = {
  id: number
  kind: string
  title: string
  filename: string
  content_type: string
  size: number
  sha256: string
  created_at: string
}
export type Entry = {
  id: number
  content_id: number
  rev: number | null
  scheduled_at: string
  destinations: string[]
  status: 'scheduled' | 'held' | 'done' | 'cancelled'
}
export type Person = { user_id: number; email: string; name: string; role: string }

export const ROLES = ['owner', 'admin', 'producer', 'reviewer', 'contributor', 'viewer']

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j)
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, msg)
  }
  return (await res.json()) as T
}

export const api = {
  health: () => call<{ ok: boolean }>('GET', '/api/health'),
  me: () => call<Me>('GET', '/api/auth/me'),
  setupStatus: () => call<{ needs_setup: boolean }>('GET', '/api/setup/status'),
  setup: (b: Record<string, string>) => call('POST', '/api/setup', b),
  login: (email: string, password: string) => call('POST', '/api/auth/login', { email, password }),
  logout: () => call('POST', '/api/auth/logout'),
  content: () => call<Content[]>('GET', '/api/content'),
  createContent: (b: { kind: string; title: string; body: string; media_id?: number | null }) =>
    call<Content>('POST', '/api/content', b),
  edit: (id: number, body: string) => call<Content>('POST', `/api/content/${id}/revisions`, { body }),
  approve: (id: number, rev: number) => call<Content>('POST', `/api/content/${id}/revisions/${rev}/approve`),
  library: () => call<Media[]>('GET', '/api/library'),
  upload: (file: File, title: string, kind: string) => {
    const f = new FormData()
    f.append('file', file)
    f.append('title', title)
    f.append('kind', kind)
    return call<Media>('POST', '/api/library', f)
  },
  deleteMedia: (id: number) => call('DELETE', `/api/library/${id}`),
  calendar: () => call<Entry[]>('GET', '/api/calendar'),
  schedule: (b: { content_id: number; rev: number; scheduled_at: string; destinations: string[] }) =>
    call<Entry>('POST', '/api/calendar', b),
  changeEntry: (id: number, b: Record<string, unknown>) => call<Entry>('PATCH', `/api/calendar/${id}`, b),
  people: () => call<Person[]>('GET', '/api/people'),
  addPerson: (b: { email: string; name: string; password: string; role: string }) =>
    call<Person>('POST', '/api/people', b),
  setRole: (id: number, role: string) => call<Person>('PATCH', `/api/people/${id}`, { role }),
}

export const can = (me: Me, p: string) => me.permissions.includes(p)
