import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'

export const Me = createContext(null)
const RANK = { viewer: 1, technician: 2, admin: 3 }
export const useCan = role => RANK[useContext(Me)?.role] >= RANK[role]

// ---- API -------------------------------------------------------------------
const cookie = name => document.cookie.split('; ').find(c => c.startsWith(name + '='))?.split('=')[1]

function explain(body, status) {
  if (status >= 500) return 'The server had a problem. Please try again.'
  if (Array.isArray(body)) return body.join(' ')
  if (body?.detail) return body.detail
  if (body && typeof body === 'object')
    return Object.entries(body).map(([k, v]) => (k === 'non_field_errors' ? '' : `${label(k)}: `) + [v].flat().join(' ')).join(' ')
  return `Something went wrong (${status}).`
}

export async function api(path, method = 'GET', body) {
  let reply
  try {
    reply = await fetch('/api/' + path, {
      method,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') || '' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.")
  }
  if (reply.status === 401) window.dispatchEvent(new Event('signed-out'))
  const data = await reply.json().catch(() => null)
  if (!reply.ok) throw new Error(explain(data, reply.status))
  return data
}

/** Load data for a path. Ignores replies that arrive after the path has changed. */
export function useApi(path) {
  const [state, set] = useState({ path, data: null, error: null })
  const latest = useRef(0)
  const reload = useCallback(async () => {
    const mine = ++latest.current
    try {
      const data = await api(path)
      if (mine === latest.current) set({ path, data, error: null })
    } catch (e) {
      if (mine === latest.current) set(old => ({ path, data: old.path === path ? old.data : null, error: e.message }))
    }
  }, [path])
  useEffect(() => { reload(); return () => { latest.current++ } }, [reload])
  return { ...state, stale: state.path !== path, reload }
}

/** Run a change once at a time, keeping its error to show. */
export function useTask() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const run = async work => {
    if (busy) return
    setBusy(true); setError(null)
    try { await work() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return { busy, error, run }
}

// ---- Routing: #/path?query -------------------------------------------------
const read = () => {
  const [path, query] = (window.location.hash.slice(1) || '/').split('?')
  return { path, query: new URLSearchParams(query) }
}
export const go = to => { window.location.hash = to }
export function useRoute() {
  const [route, set] = useState(read)
  useEffect(() => {
    const onChange = () => { set(read()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}

// ---- Words -----------------------------------------------------------------
const WORDS = {
  in_stock: 'In stock', in_repair: 'In repair', virtual_machine: 'Virtual machine', cloud_resource: 'Cloud resource',
  network: 'Network device', mobile: 'Phone', noncompliant: 'Not compliant', po_number: 'PO number', people: 'Entra users',
  inGracePeriod: 'In grace period', configManager: 'Config Manager', reboot: 'Restart', pending: 'Waiting for approval',
  sent: 'Sent to Intune', unknown: 'Unknown',
}
export const label = key => WORDS[key] ?? (key ? (key[0].toUpperCase() + key.slice(1)).replaceAll('_', ' ') : '')
export const when = iso => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : 'Never')
export const day = iso => (iso ? new Date(iso + 'T00:00').toLocaleDateString([], { dateStyle: 'medium' }) : null)
export const STATUSES = ['ordered', 'in_stock', 'assigned', 'active', 'in_repair', 'lost', 'retired', 'disposed']
export const KINDS = ['laptop', 'desktop', 'mobile', 'tablet', 'server', 'network', 'peripheral', 'virtual_machine', 'cloud_resource', 'other']

// ---- Small pieces ----------------------------------------------------------
const TONE = {
  assigned: 'good', active: 'good', compliant: 'good', succeeded: 'good', sent: 'good',
  in_repair: 'warn', partial: 'warn', pending: 'warn', inGracePeriod: 'warn', unknown: 'warn',
  lost: 'bad', noncompliant: 'bad', failed: 'bad',
}
export const Pill = ({ value }) => <span className={'pill ' + (TONE[value] || '')}>{label(value)}</span>
export const Problem = ({ children }) => children ? <p className="problem" role="alert">{children}</p> : null
export const Loading = ({ error, retry }) =>
  error ? <div><Problem>{error}</Problem><button onClick={retry}>Try again</button></div> : <p className="quiet" role="status">Loading…</p>

export function Dialog({ title, onClose, children }) {
  const ref = useRef(null)
  useEffect(() => { const d = ref.current; d.showModal(); return () => d.close() }, [])
  return (
    <dialog ref={ref} aria-label={title} onCancel={e => { e.preventDefault(); onClose() }}>
      <header><h2>{title}</h2><button className="plain" onClick={onClose} aria-label="Close">✕</button></header>
      {children}
    </dialog>
  )
}

export function Pager({ data, page, onPage, size = 50 }) {
  const pages = Math.ceil(data.count / size)
  if (pages < 2) return null
  return (
    <nav className="pager" aria-label="Pages">
      <button disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </nav>
  )
}
